"""분석: fixtures/spans.jsonl(장애 5종 요청 하나씩)을 지연 분해·반복 호출로 읽는지."""

import shutil
import sys
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from analysis.breakdown import analyze, summarize
from analysis.traces import IncompleteTraceFile, parse_jaeger, read_files
from contracts.models import ExecuteToolAttrs
from scripts import report

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def fixture_spans(tmp_path):
    shutil.copy(FIXTURE / "spans.jsonl", tmp_path / "fixture.spans.jsonl")
    return read_files(tmp_path)


def test_read_files(fixture_spans):
    assert len(fixture_spans) == 74
    assert {s.service for s in fixture_spans} == {"agentscope-agent", "agentscope-tools"}


def test_breakdown_per_fault(fixture_spans):
    reports = {r.fault: r for r in analyze(fixture_spans)}
    assert set(reports) == {"none", "tool_latency", "tool_error", "tool_flaky", "tool_loop"}
    assert reports["tool_error"].n_tool_errors == 4
    assert reports["tool_error"].bottleneck[0] == "tool_retry"
    assert reports["tool_flaky"].tool_retries == 2
    assert reports["tool_flaky"].bottleneck[0] == "tool_retry"
    assert reports["tool_latency"].bottleneck[0] == "tool"
    assert reports["tool_loop"].looped and not reports["none"].looped
    assert all(r.ok for r in reports.values())
    for r in reports.values():
        assert sum(r.parts.values()) == pytest.approx(r.total_ms, rel=1e-6)


def test_summarize(fixture_spans):
    s = summarize(analyze(fixture_spans))
    assert s["all"]["requests"] == 5
    assert s["all"]["looped"] == 2  # tool_error도 실패 후 다시 검색해 반복 호출이 된다
    assert s["by_fault"]["tool_error"]["tool_errors"] == 4


def test_parse_jaeger():
    payload = {
        "data": [
            {
                "traceID": "t1",
                "processes": {"p1": {"serviceName": "agentscope-agent", "tags": []}},
                "spans": [
                    {
                        "traceID": "t1",
                        "spanID": "a",
                        "operationName": "invoke_agent agentscope",
                        "references": [],
                        "startTime": 1000,
                        "duration": 5000,
                        "processID": "p1",
                        "tags": [{"key": "gen_ai.operation.name", "value": "invoke_agent"}],
                    },
                    {
                        "traceID": "t1",
                        "spanID": "b",
                        "operationName": "execute_tool search",
                        "references": [{"refType": "CHILD_OF", "traceID": "t1", "spanID": "a"}],
                        "startTime": 2000,
                        "duration": 1000,
                        "processID": "p1",
                        "tags": [
                            {"key": "gen_ai.operation.name", "value": "execute_tool"},
                            {"key": "agentscope.retrieved_titles", "value": '["A", "B"]'},
                            {"key": "span.kind", "value": "internal"},
                        ],
                    },
                ],
            }
        ]
    }
    root, tool = parse_jaeger(payload)
    assert (root.type, root.duration_ms, root.service) == ("invoke_agent", 5.0, "agentscope-agent")
    assert (tool.parent_id, tool.attrs["agentscope.retrieved_titles"]) == ("a", ["A", "B"])


def test_counts_duplicate_tool_timeout_once_and_keeps_answer(fixture_spans):
    target = next(span for span in fixture_spans if span.type == "execute_tool")
    error_key = ExecuteToolAttrs.model_fields["error_type"].alias
    changed = replace(target, attrs={**target.attrs, error_key: "timeout"})
    spans = [changed if span is target else span for span in fixture_spans]
    summary = summarize(analyze([*spans, changed]))["all"]
    assert summary["tool_timeouts"] == 1
    assert summary["timeout_traces"] == 1
    assert summary["answered_timeout_traces"] == 1
    with pytest.raises(ValueError, match="같은 span_id"):
        analyze([*spans, target])


def test_partial_trace_file_requires_a_complete_record(tmp_path):
    path = tmp_path / "fixture.spans.jsonl"
    first = (FIXTURE / "spans.jsonl").read_bytes().splitlines()[0]
    path.write_bytes(first[:40])
    with pytest.raises(IncompleteTraceFile):
        read_files(tmp_path)
    path.write_bytes(first[:40] + b"\n")
    with pytest.raises(ValueError, match="손상된"):
        read_files(tmp_path)
    path.write_bytes(first + b"\n")
    assert len(read_files(tmp_path)) == 1


def test_jaeger_response_errors_do_not_become_an_empty_report():
    assert parse_jaeger({"data": [], "errors": []}) == []
    with pytest.raises(ValueError, match="Jaeger 조회 결과에 오류"):
        parse_jaeger({"data": [], "errors": [{"msg": "backend failure"}]})


def test_report_exits_with_machine_readable_status_when_jaeger_is_unavailable(monkeypatch, capsys):
    def unavailable(*_args):
        raise httpx.ConnectError("internal connection detail")

    monkeypatch.setattr(report, "load_spans", unavailable)
    monkeypatch.setattr(sys, "argv", ["report", "20261118_mock_100000", "--source", "jaeger"])
    with pytest.raises(SystemExit) as exc:
        report.main()
    out = capsys.readouterr()
    assert exc.value.code == 1
    assert not out.out and "Jaeger를 조회할 수 없다" in out.err
    assert "internal connection detail" not in out.err
