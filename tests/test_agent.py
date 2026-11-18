"""에이전트 + 도구 서버: 장애마다 trace 모양이 계약대로 나오는지 (서버 없이, MockLLM)."""

import httpx
import pytest

from agent.llm import MockLLM
from agent.loop import run_question
from analysis.traces import read_files
from contracts.models import ATTEMPT_HEADER, FAULT_HEADER, Fault
from telemetry import otel
from tests.conftest import ITEMS, RUN_ID
from tool_api.server import rank


def test_rank_prefers_title_overlap():
    hits = rank("Scott Derrickson", ITEMS[0], k=1)
    assert hits[0][0] == "Scott Derrickson"


@pytest.mark.skip(reason="TODO(역할1): ToolServer.handle_search 장애 주입 구현 후 skip을 지운다")
@pytest.mark.parametrize(
    ("fault", "attempt", "status", "n_hits"),
    [
        (Fault.NONE, 0, 200, 2),
        (Fault.TOOL_ERROR, 0, 500, None),
        (Fault.TOOL_FLAKY, 0, 503, None),
        (Fault.TOOL_FLAKY, 2, 200, 2),
        (Fault.TOOL_LOOP, 0, 200, 0),
    ],
)
def test_tool_server_faults(stack, fault, attempt, status, n_hits):
    client, _ = stack
    r = httpx.post(
        f"{client.base_url}/search",
        json={"question_id": ITEMS[0]["id"], "query": "Ed Wood"},
        headers={FAULT_HEADER: fault.value, ATTEMPT_HEADER: str(attempt)},
        trust_env=False,
    )
    assert r.status_code == status
    if n_hits is not None:
        assert len(r.json()["hits"]) == n_hits


@pytest.mark.skip(
    reason="TODO(역할1): SearchClient.search, agent.loop._solve·_search 구현 후 skip을 지운다"
)
@pytest.mark.parametrize(
    ("fault", "n_tool", "tool_errors", "tool_retries"),
    [
        (Fault.NONE, 1, 0, 0),
        (Fault.TOOL_LATENCY, 1, 0, 0),
        (Fault.TOOL_ERROR, 4, 4, 8),  # MockLLM은 실패하면 최대 4번 다시 검색, 검색마다 재시도 2번
        (Fault.TOOL_FLAKY, 1, 0, 2),
        (Fault.TOOL_LOOP, 4, 0, 0),
    ],
)
def test_agent_trace_per_fault(stack, fault, n_tool, tool_errors, tool_retries):
    client, close = stack
    answer = run_question(ITEMS[0], MockLLM(), client, RUN_ID, fault)
    close()
    assert answer == "yes"
    spans = read_files(otel.run_dir(RUN_ID))
    tools = [s for s in spans if s.type == "execute_tool"]
    assert len(tools) == n_tool
    assert sum("error.type" in s.attrs for s in tools) == tool_errors
    assert sum(s.attrs["http.request.resend_count"] for s in tools) == tool_retries
    # 도구 서버 Span이 에이전트 trace에 이어 붙는다 (traceparent)
    ids = {s.span_id for s in spans}
    servers = [s for s in spans if s.type == "http_server"]
    assert servers and all(s.parent_id in ids for s in servers)
    assert len({s.trace_id for s in spans}) == 1
