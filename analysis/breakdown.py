"""Trace 하나를 '어디서 시간·토큰·비용이 나갔나'로 풀어 쓴다. 판정 규칙은 contracts/README.md.

예: "전체 12.0s 중 도구 재시도 8.0s (67%)" — 전체 시간만 보여주는 것보다 고칠 곳이 바로 보인다.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from statistics import quantiles

from analysis.traces import Span

LOOP_THRESHOLD = 3  # 한 요청에서 같은 도구를 이만큼 이상 부르면 반복 호출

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
    """재시도에 쓴 시간 = Span 시간 − 마지막 HTTP 시도 시간.

    마지막 시도 = http_client 자식 중 가장 늦게 시작한 것.

    시도가 하나 이하면 0. TODO(역할3)
    """
    raise NotImplementedError("TODO(역할3): analysis.breakdown._retry_ms")


def analyze_trace(spans: list[Span]) -> TraceReport | None:
    """한 trace의 Span들 → TraceReport. 루트(invoke_agent)가 없으면 None (실행이 중간에 죽음).

    TODO(역할3): 판정 규칙은 contracts/README.md '판정 규칙'.
      - 루트 속성에서 question_id, fault, answer, error.type, 루트 duration → total_ms
      - chat Span마다: n_llm, llm_retries(http.request.resend_count), 토큰, cost_usd,
        parts["llm"] += 시간 − 재시도 시간, parts["llm_retry"] += 재시도 시간 (_retry_ms)
      - execute_tool Span마다: n_tool, n_tool_errors(error.type 있음), tool_retries,
        tool_calls[도구 이름] += 1, retrieved_titles 합집합, parts["tool"], parts["tool_retry"]
      - parts["other"] = total_ms − 나머지 합 (음수면 0)
    확인: tests/test_analysis.py::test_breakdown_per_fault (fixtures/spans.jsonl, 장애 5종)
    """
    raise NotImplementedError("TODO(역할3): analysis.breakdown.analyze_trace")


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


def summarize(reports: list[TraceReport]) -> dict:
    """요청 수·오류·지연·토큰·비용·재시도·반복 호출. 전체와 장애별.

    TODO(역할3): 돌려줄 모양 (analysis/report.py가 이 키를 읽는다):
      {"all": stats(전체), "by_fault": {fault: stats(그 장애의 요청들)}}
      stats = {requests, errors, tool_errors, retries(LLM+도구), looped, avg_tool_calls,
               p50_ms, p95_ms (percentile 사용), tokens, cost_usd, parts_ms: {PARTS 키: 합}}
    확인: tests/test_analysis.py::test_summarize
    """
    _ = (defaultdict, percentile)
    raise NotImplementedError("TODO(역할3): analysis.breakdown.summarize")
