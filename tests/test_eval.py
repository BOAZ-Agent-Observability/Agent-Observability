"""확장 기능(응답 품질 평가): 공식 채점 규칙과 실패 유형."""

import pytest

from analysis.breakdown import TraceReport
from eval.metrics import exact_match, f1
from eval.score import score
from tests.conftest import ITEMS


def test_metrics_follow_official_rules():
    assert exact_match("The Animorphs.", "animorphs") == 1.0
    assert f1("yes", "no") == 0.0
    assert f1("no, it is not", "no") == 0.0  # yes/no는 정확히 같을 때만
    assert f1("Chief of Protocol of the US", "Chief of Protocol") == pytest.approx(0.75)


@pytest.mark.skip(reason="TODO(역할4): eval.score.score 구현 후 skip을 지운다")
def test_score_counts_ok_but_wrong():
    item = ITEMS[0]  # 정답 yes, 근거 Scott Derrickson·Ed Wood
    base = {"fault": "none", "error_type": None, "total_ms": 1.0}
    reports = [
        TraceReport(
            "t1", item["id"], answer="yes", **base, retrieved_titles={"Scott Derrickson", "Ed Wood"}
        ),
        TraceReport("t2", item["id"], answer="no", **base, retrieved_titles={"Ed Wood"}),
        TraceReport(
            "t3", item["id"], answer=None, fault="tool_error", error_type="no_answer", total_ms=1.0
        ),
    ]
    rows = {r["trace_id"]: r for r in score(reports, ITEMS)}
    assert rows["t1"]["failure_type"] == "correct_grounded"
    assert rows["t2"]["failure_type"] == "wrong_retrieval" and rows["t2"]["ok"]
    assert rows["t3"]["failure_type"] == "error"
