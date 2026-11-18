"""외부 API/도구 서버: 문단 검색 + 장애 주입. 에이전트와 다른 서비스(agentscope-tools)다.

    POST /search  {"question_id": ..., "query": ..., "k": 2}  →  {"hits": [{"title", "text"}]}
    GET  /health  →  {"ok": true}

장애는 요청 헤더 X-Agentscope-Fault로 고른다 (contracts.Fault, 표는 contracts/README.md).
요청마다 http_server Span을 남기고, traceparent 헤더가 있으면 에이전트 trace에 이어 붙는다.
표준 라이브러리 http.server만 쓴다 (의존성 없음, 스레드로 띄우기 쉬움).
"""

import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from contracts.models import ATTEMPT_HEADER, FAULT_HEADER, Fault, HttpServerAttrs
from telemetry.otel import Telemetry
from telemetry.spans import http_server_span

FLAKY_FAILS = 2  # tool_flaky: 시도 0, 1은 503, 2부터 200
STOPWORDS = set(
    "a an the of in on at to for and or is was were are be by with what which who".split()
)


def latency_s() -> float:
    """tool_latency가 늦추는 시간. .env의 TOOL_FAULT_LATENCY_S (기본 3초)."""
    return float(os.environ.get("TOOL_FAULT_LATENCY_S") or 3.0)


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower())) - STOPWORDS


def rank(query: str, item: dict, k: int = 2) -> list[tuple[str, str]]:
    """그 질문의 문단 10개(item["context"]) 안에서 (제목, 본문) k개.

    순위: 검색어와 겹치는 단어 수 (제목 겹침은 2배). 같으면 원래 순서.
    """
    q = _words(query)
    docs = [
        (title, "".join(sentences))
        for title, sentences in zip(
            item["context"]["title"], item["context"]["sentences"], strict=True
        )
    ]
    scored = sorted(docs, key=lambda d: -(2 * len(q & _words(d[0])) + len(q & _words(d[1]))))
    return scored[:k]  # sorted는 안정 정렬이라 같은 점수면 원래 순서


def _fault_of(value: str | None) -> Fault:
    try:
        return Fault(value or Fault.NONE)
    except ValueError:
        return Fault.NONE


class ToolServer:
    """검색 서버.

    items: HotpotQA 문항 목록 (data.hotpotqa)
    tel: 이 서버 전용 Telemetry (service=agentscope-tools)
    """

    def __init__(self, items: list[dict], tel: Telemetry, host: str = "127.0.0.1", port: int = 0):
        self.items = {item["id"]: item for item in items}
        self.tel = tel
        self.httpd = ThreadingHTTPServer((host, port), self._handler())
        self.httpd.daemon_threads = True
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> "ToolServer":
        """백그라운드 스레드로 띄운다 (scripts/run_agent.py, 테스트)."""
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def serve_forever(self) -> None:
        self.httpd.serve_forever()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def handle_search(self, body: dict, fault: Fault, attempt: int) -> tuple[int, dict]:
        """(HTTP 상태, 응답 본문). 장애 주입은 여기서만.

        TODO(역할1): 장애 주입. 지금은 fault를 무시하고 늘 정상 응답한다.
        contracts/README.md '실험 계획' 표대로:
          tool_error   → 500 {"error": "injected"}
          tool_flaky   → attempt < FLAKY_FAILS면 503, 그다음은 정상
          tool_latency → time.sleep(latency_s()) 후 정상
          tool_loop    → 200 {"hits": []}  (빈 결과 → 에이전트가 다시 검색한다)
        확인: tests/test_agent.py::test_tool_server_faults
        """
        _ = (fault, attempt, time, latency_s, FLAKY_FAILS)
        item = self.items.get(body.get("question_id"))
        if item is None:
            return 404, {"error": "unknown question_id"}
        hits = rank(str(body.get("query", "")), item, int(body.get("k", 2)))
        return 200, {"hits": [{"title": t, "text": x} for t, x in hits]}

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # 접속 로그를 남기지 않는다
                pass

            def _send(self, status: int, payload: dict) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/health":
                    self._send(200, {"ok": True})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                path = self.path.split("?", 1)[0]
                fault = _fault_of(self.headers.get(FAULT_HEADER))
                attempt = int(self.headers.get(ATTEMPT_HEADER) or 0)
                with http_server_span(server.tel, "POST", path, self.headers, fault) as span:
                    if path != "/search":
                        status, payload = 404, {"error": "not found"}
                    else:
                        length = int(self.headers.get("Content-Length") or 0)
                        try:
                            body = json.loads(self.rfile.read(length) or b"{}")
                            status, payload = server.handle_search(body, fault, attempt)
                        except (ValueError, TypeError):
                            status, payload = 400, {"error": "bad request"}
                    span.set(
                        HttpServerAttrs(
                            method="POST",
                            path=path,
                            http_status=status,
                            fault=fault,
                            error_type=None if status == 200 else str(status),
                        )
                    )
                    self._send(status, payload)

        return Handler
