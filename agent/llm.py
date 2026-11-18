"""LLM 호출: OpenRouter(OpenAI 호환)와 MockLLM. 응답은 API가 준 dict 그대로 돌려준다.

HTTP 시도마다 http_client Span을 남긴다 (재시도가 trace에 그대로 보인다).
비용은 Pricing(.env의 단가)으로 계산해 chat Span에 넣는다.
"""

import itertools
import json
import os
import time
from dataclasses import dataclass

import httpx

from contracts.models import HttpClientAttrs
from telemetry.spans import http_client_span

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRIES = 4  # 대기 2, 4, 8, 16초
BACKOFF_S = 2.0
TIMEOUT = 120
CHAT_PATH = "/chat/completions"


class LLMError(Exception):
    """마지막 시도까지 실패. error_type은 chat Span의 error.type (예: "429", "timeout")."""

    def __init__(self, error_type: str, status: int | None, retries: int):
        super().__init__(error_type)
        self.error_type, self.status, self.retries = error_type, status, retries


@dataclass(frozen=True)
class Pricing:
    """모델 단가 (USD / 100만 토큰). .env의 LLM_PRICE_INPUT_PER_MTOK, LLM_PRICE_OUTPUT_PER_MTOK."""

    input_per_mtok: float = 0.0
    output_per_mtok: float = 0.0

    @classmethod
    def from_env(cls) -> "Pricing":
        e = os.environ
        return cls(
            float(e.get("LLM_PRICE_INPUT_PER_MTOK") or 0),
            float(e.get("LLM_PRICE_OUTPUT_PER_MTOK") or 0),
        )

    def cost(self, input_tokens: int | None, output_tokens: int | None) -> float:
        return (
            (input_tokens or 0) * self.input_per_mtok + (output_tokens or 0) * self.output_per_mtok
        ) / 1_000_000


class OpenRouterClient:
    """provider 하나로 고정(allow_fallbacks=false). 429·5xx·타임아웃은 지수 백오프로 재시도.

    실패하면 LLMError. 정상 반환이면 HTTP 200이다.
    """

    provider_name = "openrouter"

    def __init__(self, base_url: str, api_key: str, model: str, provider: str, pricing: Pricing):
        self.base_url, self.api_key, self.model = base_url, api_key, model
        self.provider, self.pricing = provider, pricing

    @classmethod
    def from_env(cls) -> "OpenRouterClient":
        e = os.environ
        return cls(
            e["LLM_BASE_URL"],
            e["LLM_API_KEY"],
            e["LLM_MODEL"],
            e["LLM_PROVIDER"],
            Pricing.from_env(),
        )

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> tuple[dict, int, int]:
        """(응답 dict, 마지막 HTTP 상태, 재시도 횟수)."""
        body = {
            "model": self.model,
            "messages": messages,
            "provider": {"order": [self.provider], "allow_fallbacks": False},
        }
        if tools:
            body["tools"] = tools
        headers = {"Authorization": f"Bearer {self.api_key}"}
        error, status = "unknown", None
        for attempt in range(MAX_RETRIES + 1):
            if attempt:
                time.sleep(BACKOFF_S * 2 ** (attempt - 1))
            with http_client_span("POST", CHAT_PATH, attempt) as http:
                try:
                    r = httpx.post(
                        f"{self.base_url}{CHAT_PATH}", json=body, headers=headers, timeout=TIMEOUT
                    )
                except httpx.TimeoutException:
                    error, status = "timeout", None
                    http.set(_attempt(attempt, None, error))
                    continue
                ok = r.status_code == 200
                http.set(_attempt(attempt, r.status_code, None if ok else str(r.status_code)))
            if ok:
                reply = r.json()
                # OpenRouter는 upstream 오류를 200 + error 본문으로 줄 때가 있다
                if not reply.get("choices"):
                    raise LLMError("bad_response", 200, attempt)
                return reply, 200, attempt
            error, status = str(r.status_code), r.status_code
            if r.status_code not in RETRY_STATUS:
                break
        raise LLMError(error, status, attempt)


def _attempt(attempt: int, status: int | None, error: str | None) -> HttpClientAttrs:
    return HttpClientAttrs(
        method="POST", path=CHAT_PATH, http_status=status, resend_count=attempt, error_type=error
    )


# ── Mock ──────────────────────────────────────────────────


MOCK_MAX_SEARCHES = 4  # 검색이 실패·빈 결과면 다시 검색하는 상한 (tool_loop 재현용)
MOCK_LATENCY_S = 0.05  # 응답 지연 흉내 (대시보드에 0초가 찍히지 않게)


class MockLLM:
    """네트워크 없이 규칙대로 답하는 가짜 LLM.

    - 검색 결과가 아직 없거나 마지막 검색이 실패·빈 결과면 search를 부른다
      (최대 MOCK_MAX_SEARCHES번)
    - 아니면 answers에서 차례로 답한다 (끝나면 처음부터)
    토큰은 메시지 글자 수 / 4로 흉내 낸다.
    """

    provider_name = "mock"

    def __init__(
        self,
        answers: list[str] | None = None,
        pricing: Pricing | None = None,
        latency_s: float = MOCK_LATENCY_S,
    ):
        self._answers = itertools.cycle(answers or ["yes"])
        self.model = "mock/mock-model"
        self.pricing = pricing or Pricing()
        self.latency_s = latency_s
        self._calls = itertools.count(1)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> tuple[dict, int, int]:
        time.sleep(self.latency_s)
        tool_results = [m["content"] for m in messages if m["role"] == "tool"]
        unhelpful = not tool_results or tool_results[-1].startswith(("Error", "No results"))
        if tools and unhelpful and len(tool_results) < MOCK_MAX_SEARCHES:
            call = {
                "id": f"call_{next(self._calls)}",
                "type": "function",
                "function": {"name": "search", "arguments": json.dumps({"query": "mock"})},
            }
            message, finish, out = {"content": None, "tool_calls": [call]}, "tool_calls", 20
        else:
            message, finish, out = {"content": next(self._answers)}, "stop", 5
        prompt_tokens = sum(len(m.get("content") or "") for m in messages) // 4 + 50
        reply = {
            "model": self.model,
            "provider": "mock",
            "choices": [{"message": {"role": "assistant", **message}, "finish_reason": finish}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": out},
        }
        return reply, 200, 0
