"""터미널 보고서: 실행 하나의 요약, 장애별 비교, 느린 요청과 실패 요청의 원인."""

from analysis.breakdown import PARTS, TraceReport, summarize

TOP_N = 5


def _row(name: str, s: dict) -> str:
    return (
        f"{name:<13} {s['requests']:>4} {s['errors']:>4} {s['tool_errors']:>6} {s['retries']:>6} "
        f"{s['looped']:>4} {s['avg_tool_calls']:>6.1f} {s['p50_ms'] / 1000:>7.2f} "
        f"{s['p95_ms'] / 1000:>7.2f} {s['tokens']:>8} {s['cost_usd']:>9.5f}"
    )


def print_report(run_id: str, reports: list[TraceReport], *, unrooted_traces: int = 0) -> None:
    if unrooted_traces:
        print(f"루트 Span이 아직 확인되지 않은 Trace {unrooted_traces}개")
    if not reports:
        print(f"{run_id}: 보고할 요청 Span이 없다 (저장소 도착까지 시간이 걸릴 수 있다)")
        return
    summary = summarize(reports)
    s = summary["all"]
    print(f"run_id {run_id}")
    print(
        f"조회된 요청 {s['requests']}건 · 실패 {s['errors']}건 "
        f"({s['errors'] / s['requests']:.0%}) · "
        f"p50 {s['p50_ms'] / 1000:.2f}s · p95 {s['p95_ms'] / 1000:.2f}s · "
        f"토큰 {s['tokens']:,} · 예상 비용 ${s['cost_usd']:.5f}"
    )
    print(
        f"조회된 도구 시간 초과 {s['tool_timeouts']}건 · 영향받은 요청 {s['timeout_traces']}건 · "
        f"그중 답변 반환 {s['answered_timeout_traces']}건"
    )
    total = sum(s["parts_ms"].values()) or 1
    print(
        "시간이 쓰인 곳: "
        + " · ".join(f"{PARTS[p]} {ms / total:.0%}" for p, ms in s["parts_ms"].items() if ms)
    )

    print()
    print(
        f"{'장애':<13} {'요청':>4} {'실패':>4} {'도구실패':>6} {'재시도':>6} {'반복':>4} "
        f"{'도구/건':>6} {'p50(s)':>7} {'p95(s)':>7} {'토큰':>8} {'비용($)':>9}"
    )
    for fault, fs in summary["by_fault"].items():
        print(_row(fault, fs))
    print(_row("전체", s))

    print()
    print(f"느린 요청 {TOP_N}개")
    for r in sorted(reports, key=lambda r: -r.total_ms)[:TOP_N]:
        print(f"  {r.trace_id[:16]}  {r.fault:<13} {r.explain()}")

    failed = [r for r in reports if not r.ok or r.n_tool_errors]
    if failed:
        print()
        print(f"실패가 있었던 요청 {len(failed)}개 (앞 {TOP_N}개)")
        for r in failed[:TOP_N]:
            where = f"요청 실패 {r.error_type}" if not r.ok else "요청은 성공"
            print(
                f"  {r.trace_id[:16]}  {r.fault:<13} 도구 실패 {r.n_tool_errors}회, "
                f"재시도 {r.tool_retries}회 → {where}"
            )

    looped = [r for r in reports if r.looped]
    if looped:
        print()
        print(f"반복 호출 {len(looped)}개 (앞 {TOP_N}개)")
        for r in looped[:TOP_N]:
            calls = ", ".join(f"{k} {v}회" for k, v in r.tool_calls.items())
            print(
                f"  {r.trace_id[:16]}  {r.fault:<13} {calls}, LLM {r.n_llm}회, "
                f"토큰 {r.input_tokens + r.output_tokens:,}"
            )
