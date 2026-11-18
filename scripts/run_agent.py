"""에이전트 실행: 문항마다 run_question → Trace·Metric. 끝나면 run_id를 출력한다.

예:
  uv run python scripts/run_agent.py --mock --fixtures            # 네트워크 없이 4문항
  uv run python scripts/run_agent.py --limit 5                     # 실제 LLM, 정상 5문항
  uv run python scripts/run_agent.py --fault tool_latency --limit 5
  uv run python scripts/run_agent.py --plan                        # MVP 실험 100건 (장애 섞음)

도구 서버는 TOOL_API_URL이 있으면 그곳을 쓰고, 없으면 이 프로세스 안에 띄운다.
보낼 곳은 AGENTSCOPE_BACKEND (otlp: Collector, file: runs/<run_id>/).
"""

import argparse
import itertools
import os
from pathlib import Path

from dotenv import load_dotenv

from agent.llm import MockLLM, OpenRouterClient, Pricing
from agent.loop import run_question
from agent.tools import SearchClient
from contracts.models import (
    EXPERIMENT_PLAN,
    SERVICE_AGENT,
    SERVICE_TOOLS,
    Fault,
    ResourceAttrs,
    make_run_id,
)
from data.hotpotqa import load_fixture, load_sample
from telemetry.otel import setup
from tool_api.server import ToolServer


def schedule(items: list[dict], fault: Fault, plan: bool, limit: int | None) -> list[tuple]:
    """(문항, 장애) 목록. --plan이면 EXPERIMENT_PLAN 순서대로 나눠 준다.

    문항이 모자라면 처음부터 돌려 쓴다.
    """
    if plan:
        faults = [f for f, n in EXPERIMENT_PLAN.items() for _ in range(n)]
        pairs = list(zip(itertools.cycle(items), faults))
    else:
        pairs = [(item, fault) for item in items]
    return pairs[:limit]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--limit", type=int, help="앞에서 N건만")
    parser.add_argument("--mock", action="store_true", help="네트워크 없이 MockLLM")
    parser.add_argument("--fixtures", action="store_true", help="HotpotQA 대신 fixtures 4문항")
    parser.add_argument("--fault", type=Fault, default=Fault.NONE, choices=list(Fault))
    parser.add_argument("--plan", action="store_true", help="실험 계획(100건)대로 장애를 섞는다")
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

    items = load_fixture() if args.fixtures else load_sample()
    run_id = make_run_id("mock" if args.mock else os.environ["LLM_MODEL_ALIAS"])
    llm = MockLLM(pricing=Pricing.from_env()) if args.mock else OpenRouterClient.from_env()

    tel = setup(SERVICE_AGENT, ResourceAttrs(run_id=run_id))
    server = None
    tools_url = os.environ.get("TOOL_API_URL")
    if not tools_url:
        tools_tel = setup(SERVICE_TOOLS, run_id=run_id, make_active=False)
        server = ToolServer(items, tools_tel).start()
        tools_url = server.url
    tools = SearchClient(tools_url)
    print(f"run_id {run_id}  도구 서버 {tools_url}", flush=True)
    try:
        for i, (item, fault) in enumerate(schedule(items, args.fault, args.plan, args.limit), 1):
            answer = run_question(item, llm, tools, run_id, fault)
            print(
                f"{i:>3} {fault.value:<13} {item['id']}  {'실패' if answer is None else 'ok'}",
                flush=True,
            )
    finally:
        tools.close()
        if server:
            server.stop()
            tools_tel.shutdown()
        tel.shutdown()
    print(run_id)


if __name__ == "__main__":
    main()
