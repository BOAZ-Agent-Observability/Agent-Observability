"""계측 SDK: file 백엔드로 Span·메트릭이 파일에 남는지, 오류가 Span 상태로 보이는지."""

import json

import pytest

from contracts.models import SERVICE_AGENT, ChatAttrs, Fault, ResourceAttrs
from telemetry import otel
from telemetry.spans import agent_span, chat_span

RUN_ID = "20261118_mock_090000"


def _setup():
    return otel.setup(SERVICE_AGENT, ResourceAttrs(run_id=RUN_ID))


def _lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]


def test_file_backend_writes_spans(runs_dir):
    tel = _setup()
    with agent_span("q1", "mock", RUN_ID, Fault.NONE), chat_span("mock", "mock") as step:
        step.set(ChatAttrs(request_model="mock", provider_name="mock", input_tokens=10))
    tel.shutdown()
    spans = _lines(otel.run_dir(RUN_ID) / f"{SERVICE_AGENT}.spans.jsonl")
    assert {s["name"] for s in spans} == {"invoke_agent agentscope", "chat mock"}
    assert spans[0]["resource"]["attributes"]["agentscope.run_id"] == RUN_ID


def test_exception_sets_error_type_and_status(runs_dir):
    tel = _setup()
    with pytest.raises(TimeoutError), agent_span("q1", "mock", RUN_ID, Fault.NONE):
        raise TimeoutError("secret prompt text")  # 메시지는 남지 않아야 한다
    tel.shutdown()
    (span,) = _lines(otel.run_dir(RUN_ID) / f"{SERVICE_AGENT}.spans.jsonl")
    assert span["attributes"]["error.type"] == "timeout"
    assert span["status"]["status_code"] == "ERROR"
    assert "secret" not in json.dumps(span)


@pytest.mark.skip(reason="TODO(역할2): telemetry.spans._record_metrics 구현 후 skip을 지운다")
def test_span_end_records_metrics(runs_dir):
    tel = _setup()
    with agent_span("q1", "mock", RUN_ID, Fault.TOOL_FLAKY), chat_span("mock", "mock") as step:
        step.set(
            ChatAttrs(
                request_model="mock",
                provider_name="mock",
                input_tokens=100,
                output_tokens=5,
                cost_usd=0.001,
                retry_count=2,
            )
        )
    tel.shutdown()
    names = set()
    for batch in _lines(otel.run_dir(RUN_ID) / f"{SERVICE_AGENT}.metrics.jsonl"):
        for rm in batch["resource_metrics"]:
            for sm in rm["scope_metrics"]:
                for metric in sm["metrics"]:
                    names.add(metric["name"])
                    for p in metric["data"]["data_points"]:
                        assert p["attributes"]["agentscope.fault"] == "tool_flaky"
    assert names == {
        "gen_ai.client.operation.duration",
        "gen_ai.client.token.usage",
        "agentscope.usage.cost_usd",
        "agentscope.retries",
    }
