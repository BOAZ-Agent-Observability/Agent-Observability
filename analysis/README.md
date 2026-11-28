# analysis/ — Trace 분석

담당: 역할3. 저장된 trace를 읽어 "전체 12초 중 도구 재시도 8초"처럼 고칠 곳이 보이게 풀어 쓴다.

- **입력**: Jaeger 조회 API (`JAEGER_URL`) 또는 `runs/<run_id>/*.spans.jsonl`. 샘플: `fixtures/spans.jsonl` (장애 5종 요청 하나씩)
- **출력**: `TraceReport` (요청 하나), `summarize()` (전체·장애별), 터미널 보고서
- **실행**: `uv run python -m scripts.report <run_id>`
- 판정 규칙(요청 실패, 반복 호출, 지연 분해): `contracts/README.md`

| 파일 | 내용 | 상태 |
|---|---|---|
| `traces.py` | `Span`, `load_spans()`, `read_files()` (플랜 B), `read_jaeger()` HTTP 호출 | 완성 |
| `traces.py` | `parse_jaeger()`: Jaeger 응답 → Span | 완성 |
| `breakdown.py` | `TraceReport`, `analyze()` (trace별 묶기), `percentile()` | 완성 |
| `breakdown.py` | `_retry_ms()`, `analyze_trace()`, `summarize()` | 완성 |
| `report.py` | `print_report()` 터미널 표 | 완성 |

보고서는 조회된 Span을 집계한다. 루트 Span이 빠진 Trace는 요청 집계에서 제외하고 그 수를 표시한다.
같은 Trace의 중복 Span은 한 번만 세고 같은 ID에 다른 내용이 있으면 보고서를 중단한다.
Jaeger 조회 실패와 조회했지만 기록이 없는 경우는 별도로 알린다.
도구 시간 초과는 최종 `execute_tool`의 오류로 세며, 해당 요청에서 답변을 반환했는지도 함께 표시한다.

TODO(확장): 실행 두 개 비교 (회귀 확인), 반복 호출을 "같은 도구 + 빈 결과 연속"처럼 더 정확히, FastAPI로 조회 API.
