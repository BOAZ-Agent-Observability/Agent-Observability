"""공통 픽스처: 서버 없이(file 백엔드) 에이전트·도구 서버를 띄운다."""

import pytest

from agent import llm as llm_mod
from agent import tools as tools_mod
from agent.tools import SearchClient
from contracts.models import SERVICE_AGENT, SERVICE_TOOLS, ResourceAttrs
from data.hotpotqa import load_fixture
from telemetry import otel
from tool_api.server import ToolServer

RUN_ID = "20261118_mock_100000"
ITEMS = load_fixture()


@pytest.fixture
def runs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTSCOPE_BACKEND", "file")
    monkeypatch.setattr(otel, "RUNS_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def stack(runs_dir, monkeypatch):
    """(SearchClient, 끄기 함수). 장애 지연·재시도 대기는 짧게."""
    monkeypatch.setenv("TOOL_FAULT_LATENCY_S", "0.2")
    monkeypatch.setattr(tools_mod, "BACKOFF_S", 0.01)
    monkeypatch.setattr(llm_mod, "MOCK_LATENCY_S", 0.0)
    tel = otel.setup(SERVICE_AGENT, ResourceAttrs(run_id=RUN_ID))
    tools_tel = otel.setup(SERVICE_TOOLS, run_id=RUN_ID, make_active=False)
    server = ToolServer(ITEMS, tools_tel).start()
    client = SearchClient(server.url)

    closed = []

    def close():
        if closed:
            return
        closed.append(True)
        client.close()
        server.stop()
        tools_tel.shutdown()
        tel.shutdown()

    yield client, close
    close()
