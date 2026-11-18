"""분석: fixtures/spans.jsonl(장애 5종 요청 하나씩)을 지연 분해·반복 호출로 읽는지."""

import shutil
from pathlib import Path

import pytest

from analysis.breakdown import analyze, summarize
from analysis.traces import parse_jaeger, read_files

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def fixture_spans(tmp_path):
    shutil.copy(FIXTURE / "spans.jsonl", tmp_path / "fixture.spans.jsonl")
    return read_files(tmp_path)


def test_read_files(fixture_spans):
    assert len(fixture_spans) == 74
    assert {s.service for s in fixture_spans} == {"agentscope-agent", "agentscope-tools"}


@pytest.mark.skip(reason="TODO(역할3): analysis.breakdown.analyze_trace 구현 후 skip을 지운다")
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


@pytest.mark.skip(reason="TODO(역할3): analysis.breakdown.summarize 구현 후 skip을 지운다")
def test_summarize(fixture_spans):
    s = summarize(analyze(fixture_spans))
    assert s["all"]["requests"] == 5
    assert s["all"]["looped"] == 2  # tool_error도 실패 후 다시 검색해 반복 호출이 된다
    assert s["by_fault"]["tool_error"]["tool_errors"] == 4


@pytest.mark.skip(reason="TODO(역할3): analysis.traces.parse_jaeger 구현 후 skip을 지운다")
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
