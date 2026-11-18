"""계약: span_schema.md와 같은 구조를 파이썬으로 적은 것.

수정 절차는 contracts/README.md. tests/test_contracts.py가 두 파일이 서로 맞는지 검사한다.

여기에 있는 것:
  - 열거형(Fault), 실험 계획(EXPERIMENT_PLAN), run_id 규칙
  - Span 속성 모델 (*Attrs) — span에 넣는 값은 이 모델로만
  - 메트릭 정의 (METRICS)와 메트릭 속성 모델 (MetricAttrs)
  - 서비스 이름, 장애 주입 헤더 이름
"""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# ── 서비스와 헤더 ─────────────────────────────────────────────

SERVICE_AGENT = "agentscope-agent"  # 에이전트 프로세스 (service.name)
SERVICE_TOOLS = "agentscope-tools"  # 외부 API/도구 서버 (service.name)

FAULT_HEADER = "X-Agentscope-Fault"  # 도구 서버에 주입할 장애
ATTEMPT_HEADER = "X-Agentscope-Attempt"  # 몇 번째 시도인지 (0부터). tool_flaky가 쓴다


# ── 장애 주입 ─────────────────────────────────────────────────


class Fault(StrEnum):
    """도구 서버가 일부러 일으키는 장애. 요청마다 FAULT_HEADER로 고른다."""

    NONE = "none"  # 정상
    TOOL_LATENCY = "tool_latency"  # 응답을 늦게 준다 (느린 호출 식별)
    TOOL_ERROR = "tool_error"  # 항상 500 (실패한 Span 식별)
    TOOL_FLAKY = "tool_flaky"  # 처음 두 번은 503, 세 번째에 성공 (재시도 추적)
    TOOL_LOOP = "tool_loop"  # 빈 결과를 돌려줘 같은 도구를 반복 호출하게 만든다


# MVP 실험 계획 (합계 100건). 순서대로 문항을 나눠 준다.
EXPERIMENT_PLAN: dict[Fault, int] = {
    Fault.NONE: 40,
    Fault.TOOL_LATENCY: 20,
    Fault.TOOL_ERROR: 15,
    Fault.TOOL_FLAKY: 15,
    Fault.TOOL_LOOP: 10,
}


# ── run_id: 날짜_모델_시분초 (예: 20261118_qwen_113006) ──────────

RUN_ID_RE = re.compile(r"\d{8}_[a-z0-9-]+_\d{6}")
RunId = Annotated[str, Field(pattern=f"^{RUN_ID_RE.pattern}$")]
ANSWER_MAX = 100  # 최종 답 최대 글자 수 (본문 저장 금지)


def make_run_id(model_alias: str, now: datetime | None = None) -> str:
    """로컬 시각 기준. 모델 별칭은 소문자·숫자·하이픈만."""
    now = now or datetime.now()
    run_id = f"{now:%Y%m%d}_{model_alias}_{now:%H%M%S}"
    if not RUN_ID_RE.fullmatch(run_id):
        raise ValueError(f"run_id 규칙 위반: {run_id!r}")
    return run_id


# ── Span 속성 (span_schema.md) ──────────────────────────────


class SpanAttrs(BaseModel):
    # 계약에 없는 속성은 거부한다: 프롬프트·답변 전문 같은 본문이 실수로 들어가지 않게.
    model_config = ConfigDict(
        extra="forbid", validate_by_name=True, validate_by_alias=True, frozen=True
    )

    def otel(self) -> dict:
        """span.set_attributes()에 그대로 넣을 dict (gen_ai.* 이름, None 제외)."""
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


class ResourceAttrs(SpanAttrs):
    """에이전트 프로세스의 Resource 속성. 실행 하나 = 프로세스 하나.

    메트릭에도 붙어 Prometheus 라벨 agentscope_run_id가 된다.
    """

    run_id: RunId = Field(alias="agentscope.run_id")


class InvokeAgentAttrs(SpanAttrs):
    """invoke_agent Span: 사용자 요청(질문) 하나의 루트."""

    operation_name: Literal["invoke_agent"] = Field("invoke_agent", alias="gen_ai.operation.name")
    agent_name: Literal["agentscope"] = Field("agentscope", alias="gen_ai.agent.name")
    request_model: str = Field(alias="gen_ai.request.model")
    run_id: RunId = Field(alias="agentscope.run_id")  # Jaeger 태그 검색용 (resource와 같은 값)
    question_id: str = Field(alias="agentscope.question_id")
    fault: Fault = Field(alias="agentscope.fault")
    answer: str | None = Field(None, alias="agentscope.answer", max_length=ANSWER_MAX)
    error_type: str | None = Field(None, alias="error.type")


class ChatAttrs(SpanAttrs):
    """chat Span: LLM 호출 한 번 (재시도 포함). 시도마다 http_client Span이 자식으로 붙는다."""

    operation_name: Literal["chat"] = Field("chat", alias="gen_ai.operation.name")
    provider_name: Literal["openrouter", "mock"] = Field(alias="gen_ai.provider.name")
    request_model: str = Field(alias="gen_ai.request.model")
    response_model: str | None = Field(None, alias="gen_ai.response.model")
    input_tokens: int | None = Field(None, alias="gen_ai.usage.input_tokens")
    output_tokens: int | None = Field(None, alias="gen_ai.usage.output_tokens")
    cost_usd: float | None = Field(None, alias="agentscope.usage.cost_usd")
    http_status: int | None = Field(None, alias="http.response.status_code")
    retry_count: int = Field(0, alias="http.request.resend_count")
    upstream_provider: str | None = Field(None, alias="agentscope.upstream_provider")
    error_type: str | None = Field(None, alias="error.type")


class ExecuteToolAttrs(SpanAttrs):
    """execute_tool Span: 도구 호출 한 번 (재시도 포함). 검색어와 문단 본문은 저장하지 않는다."""

    operation_name: Literal["execute_tool"] = Field("execute_tool", alias="gen_ai.operation.name")
    tool_name: Literal["search"] = Field("search", alias="gen_ai.tool.name")
    retrieved_titles: list[str] = Field(default_factory=list, alias="agentscope.retrieved_titles")
    http_status: int | None = Field(None, alias="http.response.status_code")
    retry_count: int = Field(0, alias="http.request.resend_count")
    error_type: str | None = Field(None, alias="error.type")


class HttpClientAttrs(SpanAttrs):
    """http_client Span: HTTP 시도 한 번 (LLM API 또는 도구 서버). 재시도마다 새 Span."""

    method: Literal["GET", "POST"] = Field(alias="http.request.method")
    path: str = Field(alias="url.path")  # 쿼리스트링 금지 (검색어가 들어갈 수 있다)
    http_status: int | None = Field(None, alias="http.response.status_code")
    resend_count: int = Field(0, alias="http.request.resend_count")
    error_type: str | None = Field(None, alias="error.type")


class HttpServerAttrs(SpanAttrs):
    """http_server Span: 도구 서버가 받은 요청 하나. 에이전트 trace에 이어 붙는다."""

    method: Literal["GET", "POST"] = Field(alias="http.request.method")
    path: str = Field(alias="url.path")
    http_status: int | None = Field(None, alias="http.response.status_code")
    fault: Fault = Field(Fault.NONE, alias="agentscope.fault")
    error_type: str | None = Field(None, alias="error.type")


SPAN_ATTRS: dict[str, type[SpanAttrs]] = {
    "resource": ResourceAttrs,
    "invoke_agent": InvokeAgentAttrs,
    "chat": ChatAttrs,
    "execute_tool": ExecuteToolAttrs,
    "http_client": HttpClientAttrs,
    "http_server": HttpServerAttrs,
}

OP_KEY = "gen_ai.operation.name"


def span_type(attributes: dict, kind: str) -> str:
    """Span 하나가 SPAN_ATTRS의 어느 종류인지. kind는 'client' / 'server' / 'internal'."""
    if OP_KEY in attributes:
        return attributes[OP_KEY]
    return "http_server" if kind == "server" else "http_client"


# ── 메트릭 (span_schema.md의 '메트릭') ─────────────────────────


@dataclass(frozen=True)
class Metric:
    name: str  # OTel 이름
    kind: Literal["histogram", "counter"]
    unit: str
    description: str
    prometheus: str  # Collector가 Prometheus로 내보낼 때의 이름 (대시보드·알림이 쓴다)
    boundaries: tuple[float, ...] = ()  # histogram 버킷 경계


METRICS: dict[str, Metric] = {
    "duration": Metric(
        "gen_ai.client.operation.duration",
        "histogram",
        "s",
        "요청·LLM 호출·도구 호출 한 번의 소요 시간 (재시도 포함)",
        "gen_ai_client_operation_duration_seconds",
        (0.01, 0.02, 0.04, 0.08, 0.16, 0.32, 0.64, 1.28, 2.56, 5.12, 10.24, 20.48, 40.96, 81.92),
    ),
    "tokens": Metric(
        "gen_ai.client.token.usage",
        "histogram",
        "{token}",
        "LLM 호출 한 번의 입력·출력 토큰 수",
        "gen_ai_client_token_usage",
        (1, 4, 16, 64, 256, 1024, 4096, 16384, 65536, 262144, 1048576),
    ),
    "cost": Metric(
        "agentscope.usage.cost_usd",
        "counter",
        "{USD}",
        "모델 단가 × 토큰으로 계산한 예상 비용",
        "agentscope_usage_cost_usd_total",
    ),
    "retries": Metric(
        "agentscope.retries",
        "counter",
        "{retry}",
        "LLM·도구 호출의 재시도 횟수",
        "agentscope_retries_total",
    ),
}


class MetricAttrs(SpanAttrs):
    """메트릭 속성. Prometheus 라벨이 되므로 값 종류가 적은 것만 둔다 (question_id 금지)."""

    operation_name: Literal["invoke_agent", "chat", "execute_tool"] = Field(
        alias="gen_ai.operation.name"
    )
    request_model: str | None = Field(None, alias="gen_ai.request.model")
    tool_name: str | None = Field(None, alias="gen_ai.tool.name")
    token_type: Literal["input", "output"] | None = Field(None, alias="gen_ai.token.type")
    fault: Fault | None = Field(None, alias="agentscope.fault")
    error_type: str | None = Field(None, alias="error.type")
