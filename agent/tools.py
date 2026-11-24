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

        시도마다 http_client Span. 실패하면 ToolError. OpenRouterClient.chat()과 같은 모양.
        """
        body = {"question_id": question_id, "query": query, "k": 2}
        error, status = "unknown", None
        for attempt in range(MAX_RETRIES + 1):
            if attempt:
                time.sleep(BACKOFF_S * 2 ** (attempt - 1))
            with http_client_span("POST", SEARCH_PATH, attempt) as http:
                # 이 Span 안에서 넣어야 도구 서버 Span이 이 시도의 자식이 된다
                headers = inject_headers({FAULT_HEADER: fault.value, ATTEMPT_HEADER: str(attempt)})
                try:
                    r = self._http.post(SEARCH_PATH, json=body, headers=headers)
                except httpx.TimeoutException:
                    error, status = "timeout", None
                    http.set(_attempt(attempt, None, error))
                    continue
                ok = r.status_code == 200
                http.set(_attempt(attempt, r.status_code, None if ok else str(r.status_code)))
            if ok:
                hits = [(h["title"], h["text"]) for h in r.json()["hits"]]
                return SearchResult(hits, 200, attempt)
            error, status = str(r.status_code), r.status_code
            if r.status_code not in RETRY_STATUS:
                break
        raise ToolError(error, status, attempt)

    def close(self) -> None:
        self._http.close()


def _attempt(attempt: int, status: int | None, error: str | None) -> HttpClientAttrs:
    return HttpClientAttrs(
        method="POST", path=SEARCH_PATH, http_status=status, resend_count=attempt, error_type=error
    )
