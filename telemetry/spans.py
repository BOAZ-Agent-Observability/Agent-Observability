"""계측 헬퍼. 에이전트(역할1)와 도구 서버는 이 함수들만 쓴다. 속성은 contracts 모델로만 넣는다.

쓰는 모양:
    with agent_span(question_id, model, run_id, fault) as root:
        with chat_span(model, "openrouter") as step:
            with http_client_span("POST", "/chat/completions", attempt) as http:
                headers = inject_headers({})
                ...
                http.set(HttpClientAttrs(method="POST", path=..., http_status=200))
            step.set(ChatAttrs(...))
        with tool_span("search") as step:
            step.set(ExecuteToolAttrs(retrieved_titles=[...]))
        root.set(InvokeAgentAttrs(..., answer=answer))

- step.set()은 모델 전체를 받는다 (앞의 값을 이어 쓰지 않으니 필요한 값을 모두 넣는다).
- error.type이 있는 모델을 넣으면 Span 상태가 ERROR가 된다.
- 예외가 나면 마지막 모델에 error.type만 바꿔 적고 다시 던진다 (이미 적혀 있으면 그대로).
  예외 메시지는 본문이 섞일 수 있어 남기지 않는다.
- Span이 끝나면 contracts.METRICS 메트릭을 자동으로 기록한다 (소요 시간, 토큰, 비용, 재시도).
"""

import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar

from opentelemetry import propagate
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

from contracts.models import (
    ChatAttrs,
    ExecuteToolAttrs,
    Fault,
    HttpClientAttrs,
    HttpServerAttrs,
    InvokeAgentAttrs,
    MetricAttrs,
    SpanAttrs,
)
from telemetry import otel
from telemetry.otel import Telemetry

# 지금 처리 중인 요청의 장애. 자식 Span의 메트릭 라벨에 붙인다.
_fault: ContextVar[Fault | None] = ContextVar("agentscope_fault", default=None)


class Step:
    """Span 하나와 거기에 마지막으로 넣은 계약 모델."""

    def __init__(self, span: Span, attrs: SpanAttrs):
        self.span = span
        self.attrs = attrs
        self.set(attrs)

    def set(self, attrs: SpanAttrs) -> None:
        """계약 모델만 받는다. 모델이 계약 밖 속성(본문 등)을 이미 거부했다."""
        self.span.set_attributes(attrs.otel())
        self.attrs = attrs
        err = getattr(attrs, "error_type", None)
        if err:
            self.span.set_status(Status(StatusCode.ERROR, err))


def error_type(exc: BaseException) -> str:
    """예외 → error.type 값. 시간 초과는 timeout, error_type을 가진 예외는 그 값."""
    if isinstance(exc, TimeoutError):
        return "timeout"
    return getattr(exc, "error_type", None) or type(exc).__name__


@contextmanager
def _span(
    name: str,
    attrs: SpanAttrs,
    *,
    kind: SpanKind = SpanKind.INTERNAL,
    tel: Telemetry | None = None,
    context=None,
) -> Iterator[Step]:
    tel = tel or otel.active()
    start = time.perf_counter()
    with tel.tracer.start_as_current_span(
        name, context=context, kind=kind, record_exception=False, set_status_on_exception=False
    ) as span:
        step = Step(span, attrs)
        try:
            yield step
        except Exception as e:
            if getattr(step.attrs, "error_type", "absent") is None:
                step.set(step.attrs.model_copy(update={"error_type": error_type(e)}))
            raise
        finally:
            _record_metrics(tel, step.attrs, time.perf_counter() - start)


def _record_metrics(tel: Telemetry, attrs: SpanAttrs, seconds: float) -> None:
    """Span이 끝날 때 계약 모델 → 메트릭. http_* Span은 메트릭을 남기지 않는다.

    TODO(역할2): 지금은 아무것도 기록하지 않는다 (다른 역할의 Span이 깨지지 않게 예외 대신 return).
    contracts/span_schema.md의 '메트릭' 표대로 구현한다:
      1. attrs가 InvokeAgentAttrs / ChatAttrs / ExecuteToolAttrs가 아니면 return
      2. 라벨 = MetricAttrs(operation_name, fault, error_type,
                           request_model 또는 tool_name).otel()
         fault는 InvokeAgentAttrs면 attrs.fault, 아니면 _fault.get() (agent_span이 넣어 둔 값)
      3. tel.instruments["duration"].record(seconds, 라벨)            — 세 종류 모두
      4. ChatAttrs: tokens를 input/output 따로 (라벨에 token_type), cost_usd가 있으면 cost.add
      5. ChatAttrs·ExecuteToolAttrs: retry_count > 0이면 retries.add
    확인: tests/test_telemetry.py::test_span_end_records_metrics의 skip을 지우고 통과시킨다.
    """
    _ = (tel, attrs, seconds, MetricAttrs, _fault)  # TODO(역할2) 구현하면 이 줄을 지운다
    return


# ── 에이전트 쪽 ────────────────────────────────────────────


@contextmanager
def agent_span(question_id: str, model: str, run_id: str, fault: Fault) -> Iterator[Step]:
    """루트 Span `invoke_agent agentscope`. 요청 하나 = trace 하나."""
    attrs = InvokeAgentAttrs(
        request_model=model, run_id=run_id, question_id=question_id, fault=fault
    )
    token = _fault.set(fault)
    try:
        with _span("invoke_agent agentscope", attrs) as step:
            yield step
    finally:
        _fault.reset(token)


def chat_span(model: str, provider: str):
    """`chat {model}` Span. 재시도까지 합쳐 Span 하나."""
    return _span(f"chat {model}", ChatAttrs(request_model=model, provider_name=provider))


def tool_span(tool_name: str = "search"):
    """`execute_tool {tool}` Span. 재시도까지 합쳐 Span 하나."""
    return _span(f"execute_tool {tool_name}", ExecuteToolAttrs(tool_name=tool_name))


def http_client_span(method: str, path: str, attempt: int):
    """HTTP 시도 한 번. 안에서 inject_headers()를 부르면 서버 Span이 이 Span의 자식이 된다."""
    attrs = HttpClientAttrs(method=method, path=path, resend_count=attempt)
    return _span(f"{method} {path}", attrs, kind=SpanKind.CLIENT)


def inject_headers(headers: dict) -> dict:
    """지금 Span의 trace 문맥을 traceparent 헤더로 넣는다 (W3C Trace Context)."""
    propagate.inject(headers)
    return headers


# ── 도구 서버 쪽 ───────────────────────────────────────────


def http_server_span(tel: Telemetry, method: str, path: str, headers: Mapping, fault: Fault):
    """도구 서버가 받은 요청. 헤더의 traceparent로 에이전트 trace에 이어 붙는다."""
    context = propagate.extract(dict(headers.items()))
    attrs = HttpServerAttrs(method=method, path=path, fault=fault)
    return _span(f"{method} {path}", attrs, kind=SpanKind.SERVER, tel=tel, context=context)
