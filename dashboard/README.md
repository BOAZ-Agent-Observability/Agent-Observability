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
| ✅ 2 | ① 단계별 p95 지연, ② 처리량 · 요청/도구 오류율 | 어느 단계가 느린가? 언제 오류가 났나? |
| ✅ 3 | ③ 장애별 시간 분해 (요청당 chat/execute_tool 평균 시간, 누적 막대), ④ 장애별 평균 응답 시간 · 요청당 재시도 · 요청당 도구 호출 수 | 장애 유형마다 무엇이 달라지나? |
| ✅ 4 | ⑤ 장애별 요청당 토큰 (입력/출력), ⑥ 누적 예상 비용 (장애별) | 토큰과 비용은 어디서? |
| ✅ 5 | ⑦ 요청 Trace (invoke_agent 루트, Jaeger) | 문제 요청의 실행 흐름은? (Trace ID 클릭) |

- 요약 숫자는 `max_over_time(...[$__range])`로 실행별 최종 누적값을 더한다 (실행마다 `agentscope_run_id` 시리즈가 따로라 정확하다).
  장애별 패널(③④⑤⑥)은 이것을 `sum by (agentscope_fault)`로 묶고, 요청당 값은 invoke_agent 수로 나눈다.
- 시간축 패널(①②)은 `rate(...[$__rate_interval])`. 실행이 끝나면 0으로 내려간다.
- Prometheus 쿼리는 모두 `agentscope_run_id=~"$run_id", agentscope_fault=~"$fault"`를 건다.
  ⑦ Trace 표(Jaeger)는 태그 검색이 정확히 같은 값만 받아 All/다중 선택(`.*`)을 쓸 수 없다 → Jaeger 링크에서 `agentscope.run_id`·`agentscope.fault` 태그로 거른다.
- mock에서는 첫 chat이 invoke_agent와 같은 시각에 시작해 Grafana가 trace 이름을 `chat ...`으로 붙인다. 행은 모두 invoke_agent 루트 trace라서 이름 열은 숨겼다.
- Grafana 화면에서 고친 뒤 JSON으로 내보내 `agentscope.json`에 덮어쓰면 된다.
- 알림을 받으려면 `.env`의 `SLACK_WEBHOOK_URL`을 실제 Incoming Webhook 주소로 바꾸고 Grafana를 다시 띄운다.

TODO(역할4):
- ⬜ 알림 규칙 추가 (`alerts.yaml`의 TODO), 비용 기준을 실제 단가에 맞추기
- ⬜ 실행 두 개 비교 패널
