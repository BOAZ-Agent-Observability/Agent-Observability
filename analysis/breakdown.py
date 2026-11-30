"""Trace 하나를 '어디서 시간·토큰·비용이 나갔나'로 풀어 쓴다. 판정 규칙은 contracts/README.md.

예: "전체 12.0s 중 도구 재시도 8.0s (67%)" — 전체 시간만 보여주는 것보다 고칠 곳이 바로 보인다.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from statistics import quantiles

from analysis.traces import Span
from contracts.models import ChatAttrs, ExecuteToolAttrs, InvokeAgentAttrs

LOOP_THRESHOLD = 3  # 한 요청에서 같은 도구를 이만큼 이상 부르면 반복 호출
ROOT_FIELDS = InvokeAgentAttrs.model_fields
CHAT_FIELDS = ChatAttrs.model_fields
TOOL_FIELDS = ExecuteToolAttrs.model_fields

PARTS = {
    "llm": "LLM 호출",
    "llm_retry": "LLM 재시도",
    "tool": "도구 호출",
    "tool_retry": "도구 재시도",
    "other": "에이전트 처리",
}


@dataclass
class TraceReport:
    trace_id: str
    question_id: str
    fault: str
    answer: str | None
    error_type: str | None
    total_ms: float
    n_llm: int = 0
    n_tool: int = 0
    n_tool_errors: int = 0
    llm_retries: int = 0
    tool_retries: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    parts: dict[str, float] = field(default_factory=dict)  # PARTS 키 → ms
    tool_calls: dict[str, int] = field(default_factory=dict)  # 도구 이름 → 호출 수
    retrieved_titles: set[str] = field(default_factory=set)
    n_tool_timeouts: int = 0

    @property
    def ok(self) -> bool:
        return self.error_type is None

    @property
    def looped(self) -> bool:
        return any(n >= LOOP_THRESHOLD for n in self.tool_calls.values())

    @property
    def bottleneck(self) -> tuple[str, float]:
        return max(self.parts.items(), key=lambda kv: kv[1])

    def explain(self) -> str:
        part, ms = self.bottleneck
        share = ms / self.total_ms if self.total_ms else 0
        return f"전체 {self.total_ms / 1000:.1f}s 중 {PARTS[part]} {ms / 1000:.1f}s ({share:.0%})"


def _retry_ms(span: Span, children: list[Span]) -> float:
    """호출 시간에서 마지막 HTTP 시도의 시간을 뺀다."""
    attempts = [
        child for child in children if child.kind == "client" and child.type == "http_client"
    ]
    if len(attempts) < 2:
        return 0.0
    last = max(attempts, key=lambda attempt: attempt.start_us)
    return max(0.0, span.duration_ms - last.duration_ms)


def analyze_trace(spans: list[Span]) -> TraceReport | None:
    """저장소에 도착한 한 요청의 지연, 오류, 토큰과 비용을 집계한다."""
    unique: dict[str, Span] = {}
    for span in spans:
        previous = unique.setdefault(span.span_id, span)
        if previous != span:
            raise ValueError(f"같은 span_id에 다른 원본 기록이 있다 ({span.span_id})")

    roots = [span for span in unique.values() if span.type == "invoke_agent"]
    if not roots:
        return None
    if len(roots) != 1:
        raise ValueError(f"trace에 invoke_agent 루트가 두 개 이상 있다 ({roots[0].trace_id})")

    root = roots[0]
    children: dict[str, list[Span]] = defaultdict(list)
    for span in unique.values():
        if span.parent_id is not None:
            children[span.parent_id].append(span)

    report = TraceReport(
        trace_id=root.trace_id,
        question_id=root.attrs[ROOT_FIELDS["question_id"].alias],
        fault=root.attrs[ROOT_FIELDS["fault"].alias],
        answer=root.attrs.get(ROOT_FIELDS["answer"].alias),
        error_type=root.attrs.get(ROOT_FIELDS["error_type"].alias),
        total_ms=root.duration_ms,
        parts=dict.fromkeys(PARTS, 0.0),
    )
    for span in unique.values():
        if span.type not in ("chat", "execute_tool"):
            continue
        attrs = span.attrs
        retry_ms = _retry_ms(span, children[span.span_id])
        if span.type == "chat":
            report.n_llm += 1
            report.llm_retries += int(attrs.get(CHAT_FIELDS["retry_count"].alias) or 0)
            report.input_tokens += int(attrs.get(CHAT_FIELDS["input_tokens"].alias) or 0)
            report.output_tokens += int(attrs.get(CHAT_FIELDS["output_tokens"].alias) or 0)
            report.cost_usd += float(attrs.get(CHAT_FIELDS["cost_usd"].alias) or 0)
            report.parts["llm"] += span.duration_ms - retry_ms
            report.parts["llm_retry"] += retry_ms
        else:
            name = attrs.get(TOOL_FIELDS["tool_name"].alias, TOOL_FIELDS["tool_name"].default)
            error = attrs.get(TOOL_FIELDS["error_type"].alias)
            report.n_tool += 1
            report.n_tool_errors += int(error is not None)
            report.n_tool_timeouts += int(error == "timeout")
            report.tool_retries += int(attrs.get(TOOL_FIELDS["retry_count"].alias) or 0)
            report.tool_calls[name] = report.tool_calls.get(name, 0) + 1
            report.retrieved_titles.update(attrs.get(TOOL_FIELDS["retrieved_titles"].alias) or ())
            report.parts["tool"] += span.duration_ms - retry_ms
            report.parts["tool_retry"] += retry_ms

    report.parts["other"] = max(0.0, report.total_ms - sum(report.parts.values()))
    return report


def analyze(spans: list[Span]) -> list[TraceReport]:
    """run 하나의 Span 전부 → 요청별 TraceReport (시작 시각 순)."""
    by_trace: dict[str, list[Span]] = defaultdict(list)
    for s in spans:
        by_trace[s.trace_id].append(s)
    start = {t: min(s.start_us for s in ss) for t, ss in by_trace.items()}
    reports = [analyze_trace(ss) for _, ss in sorted(by_trace.items(), key=lambda kv: start[kv[0]])]
    return [r for r in reports if r is not None]


def percentile(values: list[float], q: int) -> float:
    """q 백분위수 (값이 하나면 그 값)."""
    if len(values) < 2:
        return values[0] if values else 0.0
    return quantiles(values, n=100, method="inclusive")[q - 1]


def _stats(reports: list[TraceReport]) -> dict:
    durations = [report.total_ms for report in reports]
    with_timeouts = [report for report in reports if report.n_tool_timeouts]
    return {
        "requests": len(reports),
        "errors": sum(not report.ok for report in reports),
        "tool_errors": sum(report.n_tool_errors for report in reports),
        "tool_timeouts": sum(report.n_tool_timeouts for report in with_timeouts),
        "timeout_traces": len(with_timeouts),
        "answered_timeout_traces": sum(report.answer is not None for report in with_timeouts),
        "retries": sum(report.llm_retries + report.tool_retries for report in reports),
        "looped": sum(report.looped for report in reports),
        "avg_tool_calls": sum(report.n_tool for report in reports) / len(reports)
        if reports
        else 0.0,
        "p50_ms": percentile(durations, 50),
        "p95_ms": percentile(durations, 95),
        "tokens": sum(report.input_tokens + report.output_tokens for report in reports),
        "cost_usd": sum(report.cost_usd for report in reports),
        "parts_ms": {
            part: sum(report.parts.get(part, 0.0) for report in reports) for part in PARTS
        },
    }


def summarize(reports: list[TraceReport]) -> dict:
    """요청 수와 원인을 전체 및 장애별로 집계한다."""
    by_fault: dict[str, list[TraceReport]] = defaultdict(list)
    for report in reports:
        by_fault[report.fault].append(report)
    return {
        "all": _stats(reports),
        "by_fault": {fault: _stats(rows) for fault, rows in sorted(by_fault.items())},
    }
