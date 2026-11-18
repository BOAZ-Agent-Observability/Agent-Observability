# dashboard/ — Grafana 대시보드와 알림

담당: 역할4. Grafana가 뜰 때 이 폴더를 읽는다 (provisioning, `docker-compose.yml`).

- **입력**: Prometheus 메트릭 (`contracts/span_schema.md`의 '메트릭'), Jaeger trace
- **확인**: `scripts/up.py` → `scripts/run_agent.py --mock --fixtures --plan` → http://localhost:3000 대시보드 `AgentScope`

| 파일 | 내용 |
|---|---|
| `agentscope.json` | 대시보드. 변수: 실행(run_id), 장애(fault) |
| `alerts.yaml` | 알림 규칙 (지금은 요청 실패율 하나) + Slack 받을 곳 |
| `provider.yaml` | 이 폴더의 *.json을 대시보드로 올리는 설정 |

대시보드 구성 (✅ 있음 · ⬜ TODO):

| | 패널 | 답하는 질문 |
|---|---|---|
| ✅ 1 | 요청 수 · 실패율 · 도구 실패 · p95 · 재시도 · 토큰 · 비용 | 전체 상태는? |
| ⬜ 2 | 단계별 p95 지연, 처리량과 오류 | 어느 단계가 느린가? 언제 오류가 났나? |
| ⬜ 3 | 장애별 평균 응답 시간 · 도구 재시도 · 요청당 도구 호출 수 | 장애 유형마다 무엇이 달라지나? |
| ⬜ 4 | 토큰 사용량, 누적 예상 비용 | 토큰과 비용은 어디서? |
| ✅ 5 | 최근 요청 Trace (Jaeger) | 문제 요청의 실행 흐름은? (Trace ID 클릭) |

- 요약 숫자는 `max_over_time(...[$__range])`로 실행별 최종 누적값을 더한다 (실행마다 `agentscope_run_id` 시리즈가 따로라 정확하다).
- Grafana 화면에서 고친 뒤 JSON으로 내보내 `agentscope.json`에 덮어쓰면 된다.
- 알림을 받으려면 `.env`의 `SLACK_WEBHOOK_URL`을 실제 Incoming Webhook 주소로 바꾸고 Grafana를 다시 띄운다.

TODO(역할4):
- ⬜ 패널 쓸 PromQL 예 (`contracts/span_schema.md` '자주 쓰는 질의'):
  - 단계별 p95: `histogram_quantile(0.95, sum by (le, gen_ai_operation_name) (rate(gen_ai_client_operation_duration_seconds_bucket[$__rate_interval])))`
  - 장애별 평균 응답 시간: `..._sum{gen_ai_operation_name="invoke_agent"}` ÷ `..._count`를 `sum by (agentscope_fault)`로
  - 요청당 도구 호출 수: execute_tool count ÷ invoke_agent count (3 이상이면 반복 호출)
- ⬜ 알림 규칙 추가 (`alerts.yaml`의 TODO), 비용 기준을 실제 단가에 맞추기
- ⬜ 실행 두 개 비교 패널
