# eval/ — 응답 품질 평가 (확장 기능)

담당: 역할4. Trace만으로는 답이 맞았는지 모른다. HotpotQA 정답과 비교해
**"요청은 성공(HTTP 200)했는데 틀린 답"**을 센다.

- **입력**: `analysis.TraceReport` (최종 답, 검색된 제목), HotpotQA 정답
- **실행**: `uv run python scripts/report.py <run_id> --eval`

| 파일 | 내용 | 상태 |
|---|---|---|
| `metrics.py` | HotpotQA 공식 정규화, EM, F1 | 완성 |
| `score.py` | `classify()` 실패 유형 판정표, `print_scores()` | 완성 |
| `score.py` | `score()`: 요청마다 EM/F1/실패 유형 | **TODO** |

정답 기준: **EM=1** (공식 정규화 후 완전 일치).
TODO(확장): LLM 평가자, 채점 결과를 메트릭으로 내보내 대시보드에 올리기 (계약에 메트릭 추가 필요 → 리더).
