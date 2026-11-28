"""확장 기능: 응답 품질 평가. trace의 최종 답을 HotpotQA 정답과 비교한다.

"HTTP 200 OK(요청 성공)인데 틀린 답"을 센다 — 서버 모니터링으로는 보이지 않는 실패다.
실패 유형:
                근거 문단을 다 찾음      못 찾음
    정답        correct_grounded         correct_memorized
    오답        wrong_reasoning          wrong_retrieval
    답 없음     error                    error
"""

from collections import Counter

from analysis.breakdown import TraceReport
from eval.metrics import exact_match, f1

FAILURE_TYPES = (
    "correct_grounded",
    "correct_memorized",
    "wrong_reasoning",
    "wrong_retrieval",
    "error",
)


def classify(answer: str | None, correct: bool, retrieval_hit: bool) -> str:
    if answer is None:
        return "error"
    if correct:
        return "correct_grounded" if retrieval_hit else "correct_memorized"
    return "wrong_reasoning" if retrieval_hit else "wrong_retrieval"


def score(reports: list[TraceReport], items: list[dict]) -> list[dict]:
    """요청마다 {trace_id, fault, ok, em, f1, failure_type}. 정답 기준: EM=1.

    - items(HotpotQA)에서 question_id로 정답과 근거 제목(supporting_facts.title)을 찾는다.
    - 답이 없으면 em=f1=0.
    - retrieval_hit = 근거 제목 ⊆ report.retrieved_titles
    - failure_type = classify(answer, em == 1.0, retrieval_hit)
    - 정답 데이터에 없는 question_id는 건너뛴다.
    """
    by_id = {item["id"]: item for item in items}
    rows = []
    for report in reports:
        item = by_id.get(report.question_id)
        if item is None:
            continue
        gold = item["answer"]
        answer = report.answer
        em = exact_match(answer, gold) if answer is not None else 0.0
        f1_score = f1(answer, gold) if answer is not None else 0.0
        retrieval_hit = set(item["supporting_facts"]["title"]) <= report.retrieved_titles
        rows.append(
            {
                "trace_id": report.trace_id,
                "fault": report.fault,
                "ok": report.ok,
                "em": em,
                "f1": f1_score,
                "failure_type": classify(answer, em == 1.0, retrieval_hit),
            }
        )
    return rows


def print_scores(rows: list[dict]) -> None:
    n = len(rows)
    if not n:
        print("채점할 요청이 없다 (정답 데이터에 없는 question_id)")
        return
    correct = sum(r["em"] == 1.0 for r in rows)
    ok_but_wrong = sum(r["ok"] and r["em"] < 1.0 for r in rows)
    print(f"정답 (EM)               {correct}/{n} ({correct / n:.0%})")
    print(f"평균 F1                 {sum(r['f1'] for r in rows) / n:.3f}")
    print(f"요청은 성공인데 틀린 답 {ok_but_wrong} ({ok_but_wrong / n:.0%})")
    counts = Counter(r["failure_type"] for r in rows)
    for ft in FAILURE_TYPES:
        print(f"  {ft:<20} {counts[ft]:>4}")
