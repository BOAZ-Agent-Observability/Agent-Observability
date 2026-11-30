"""실행 하나의 보고서: 요청 수·실패·지연·토큰·비용, 장애별 비교, 느린·실패·반복 요청의 원인.

예:
  uv run python -m scripts.report 20261118_qwen_113006            # Jaeger에서 읽기 (서버 켠 상태)
  uv run python -m scripts.report 20261118_mock_113006 --eval     # 정답 채점까지 (확장 기능)
읽을 곳: AGENTSCOPE_BACKEND=file이면 runs/<run_id>/, 아니면 Jaeger. --source로 바꿀 수 있다.
"""

import argparse
from pathlib import Path

import httpx
from dotenv import load_dotenv

from analysis.breakdown import analyze
from analysis.report import print_report
from analysis.traces import IncompleteTraceFile, load_spans
from data.hotpotqa import load_fixture, load_sample
from eval.score import print_scores, score


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("run_id")
    parser.add_argument("--source", choices=["file", "jaeger"])
    parser.add_argument("--eval", action="store_true", help="HotpotQA 정답과 비교 (확장 기능)")
    parser.add_argument("--fixtures", action="store_true", help="정답을 fixtures 4문항에서")
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

    try:
        spans = load_spans(args.run_id, args.source)
        reports = analyze(spans)
    except httpx.HTTPError:
        parser.exit(1, "Jaeger를 조회할 수 없다. 주소와 서버 상태를 확인한다.\n")
    except OSError:
        parser.exit(1, "Trace 파일을 읽을 수 없다. 경로와 권한을 확인한다.\n")
    except (IncompleteTraceFile, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    trace_count = len({span.trace_id for span in spans})
    print_report(args.run_id, reports, unrooted_traces=trace_count - len(reports))
    if args.eval and reports:
        print()
        print_scores(score(reports, load_fixture() if args.fixtures else load_sample()))


if __name__ == "__main__":
    main()
