"""search 도구의 클라이언트. 실제 검색은 외부 도구 서버(tool_api/)가 한다.

문단은 프롬프트에 넣지 않고 이 도구로만 보여준다.
HTTP 시도마다 http_client Span을 남기고, traceparent 헤더로 서버 Span을 같은 trace에 잇는다.
"""

import time
from dataclasses import dataclass

import httpx

from contracts.models import ATTEMPT_HEADER, FAULT_HEADER, Fault, HttpClientAttrs
from telemetry.spans import http_client_span, inject_headers

# 네이티브 tool calling용 도구 정의 (OpenAI 형식)
SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search",
        "description": "Search the paragraphs for this question. Returns titles and text.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
}

SEARCH_PATH = "/search"
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRIES = 2  # 처음 시도 + 재시도 2번
BACKOFF_S = 0.5  # 0.5, 1초
TIMEOUT = 10.0


class ToolError(Exception):
    """마지막 시도까지 실패. execute_tool Span의 error.type이 된다."""

    def __init__(self, error_type: str, status: int | None, retries: int):
        super().__init__(error_type)
        self.error_type, self.status, self.retries = error_type, status, retries


@dataclass
class SearchResult:
    hits: list[tuple[str, str]]  # (제목, 본문)
    status: int
    retries: int


class SearchClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        # 로컬 서버라 시스템 프록시 설정을 타지 않게 한다
        self._http = httpx.Client(base_url=self.base_url, timeout=TIMEOUT, trust_env=False)

    def search(self, question_id: str, query: str, fault: Fault = Fault.NONE) -> SearchResult:
        """그 질문의 문단 10개 안에서 찾아 (제목, 본문) 2개. 5xx·시간 초과는 재시도.

        TODO(역할1): agent/llm.py의 OpenRouterClient.chat()과 같은 모양으로 구현한다.
          - body = {"question_id", "query", "k": 2}를 POST SEARCH_PATH
          - 시도마다(attempt = 0..MAX_RETRIES): 두 번째부터 BACKOFF_S * 2**(attempt-1) 대기
            `with http_client_span("POST", SEARCH_PATH, attempt) as http:` 안에서
            headers = inject_headers({FAULT_HEADER: fault.value, ATTEMPT_HEADER: str(attempt)})
            → 도구 서버 Span이 이 시도의 자식이 된다
            결과는 http.set(_attempt(attempt, 상태, 200이 아니면 str(상태)))
          - 200이면 SearchResult(hits, 200, attempt)
          - 시간 초과·RETRY_STATUS면 재시도, 그 밖의 상태는 바로 중단
          - 끝까지 실패하면 ToolError(error_type, status, 재시도 횟수)
        확인: tests/test_agent.py::test_agent_trace_per_fault
        """
        _ = (time, httpx, http_client_span, inject_headers, ATTEMPT_HEADER, FAULT_HEADER)
        raise NotImplementedError("TODO(역할1): SearchClient.search")

    def close(self) -> None:
        self._http.close()


def _attempt(attempt: int, status: int | None, error: str | None) -> HttpClientAttrs:
    return HttpClientAttrs(
        method="POST", path=SEARCH_PATH, http_status=status, resend_count=attempt, error_type=error
    )
