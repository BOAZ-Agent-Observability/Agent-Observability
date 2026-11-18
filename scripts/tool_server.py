"""외부 API/도구 서버를 따로 띄운다 (에이전트와 다른 프로세스로 보고 싶을 때).

예: uv run python scripts/tool_server.py --port 8081
그다음 .env에 TOOL_API_URL=http://127.0.0.1:8081 을 넣고 run_agent.py를 돌린다.
Span은 Collector로 보낸다 (AGENTSCOPE_BACKEND=otlp만).
"""

import argparse
from pathlib import Path

from dotenv import load_dotenv

from contracts.models import SERVICE_TOOLS
from data.hotpotqa import load_fixture, load_sample
from telemetry.otel import backend, setup
from tool_api.server import ToolServer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--fixtures", action="store_true", help="HotpotQA 대신 fixtures 4문항")
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    if backend() != "otlp":
        raise SystemExit("따로 띄운 도구 서버는 AGENTSCOPE_BACKEND=otlp에서만 쓴다")

    items = load_fixture() if args.fixtures else load_sample()
    tel = setup(SERVICE_TOOLS, make_active=False)
    server = ToolServer(items, tel, args.host, args.port)
    print(f"도구 서버 {server.url} (Ctrl+C로 끄기)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.httpd.server_close()
        tel.shutdown()


if __name__ == "__main__":
    main()
