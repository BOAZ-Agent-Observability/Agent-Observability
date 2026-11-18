# 1일차 체크리스트

목표: 저녁까지 각자 **자기 TODO 하나를 fixtures/mock만으로 끝내고 그 테스트의 skip을 지운다**. 다른 사람을 기다리지 않는다.

## 모두 (오전)

- [ ] 저장소 받기 → `uv sync` → `.env.example`을 `.env`로 복사
- [ ] `uv run pre-commit install`
- [ ] `uv run pytest` 통과 (skip 7개는 아직 구현 안 된 TODO)
- [ ] `README.md`의 아키텍처 그림, `contracts/README.md`, `contracts/span_schema.md` 읽기 — 궁금한 점은 오전 안에 리더에게
- [ ] 자기 TODO 찾기: `grep -rn "TODO(역할N)" .`
- [ ] 자기 브랜치 만들기: `feat/<역할>-<기능>`
- [ ] Claude Code를 쓰면 `CLAUDE.md`를 먼저 읽게 한다

## 리더

- [ ] GitHub 저장소 만들고 push, 팀원 초대
- [ ] `.github/CODEOWNERS`와 `.github/workflows/contracts-approval.yml`의 아이디 채우기
- [ ] `main` 보호 규칙 설정 (`CONTRIBUTING.md` 맨 아래)
- [ ] OpenRouter 키·provider·단가, Slack Webhook을 팀에 나눠 주기 (`.env`는 git에 올리지 않는다)

## 역할1 — 에이전트 · LLM · 외부 API/도구 (`agent/`, `tool_api/`, `data/`)

- [ ] `agent.loop._solve`, `_search` → `run_agent.py --mock --fixtures`가 4문항 모두 `ok`
- [ ] `agent.tools.SearchClient.search` (재시도 + 시도마다 http_client Span + traceparent)
- [ ] `tool_api.server.ToolServer.handle_search` 장애 주입 4종
- [ ] `OpenRouterClient.chat()`으로 실제 1회 호출, 응답의 `provider`가 고정한 값인지 확인
- 완료 기준: `tests/test_agent.py`의 skip을 지우고 통과. `--plan`으로 100건이 끝까지 돈다

## 역할2 — 계측 SDK · Collector · Jaeger · Prometheus (`telemetry/`, `infra/`)

- [ ] Docker Desktop 설치 → `uv run python scripts/up.py` → Grafana·Jaeger·Prometheus 열기
- [ ] `telemetry.spans._record_metrics` 구현 (메트릭 4종, `contracts/span_schema.md` '메트릭')
- [ ] 서버 켠 상태에서 Prometheus(:9090)에 `gen_ai_client_operation_duration_seconds_count`가 보이는지,
      이름이 계약 표의 'Prometheus 이름'과 같은지 확인 (다르면 리더에게)
- [ ] Mac 한 명, Windows 한 명이 `up.py`를 실제로 돌려 보기
- 완료 기준: `tests/test_telemetry.py`의 skip을 지우고 통과. Jaeger에서 `agentscope-agent`와 `agentscope-tools`가 한 trace로 보임

## 역할3 — Trace 분석 (`analysis/`)

- [ ] `analysis.breakdown._retry_ms`, `analyze_trace` → `fixtures/spans.jsonl`의 장애 5종이 맞게 나뉘는지
- [ ] `analysis.breakdown.summarize` → `scripts/report.py`가 표를 출력
- [ ] `analysis.traces.parse_jaeger` → 역할2가 서버를 띄우면 `report.py <run_id>`를 Jaeger에서 읽기
- 완료 기준: `tests/test_analysis.py`의 skip 3개를 지우고 통과

## 역할4 — 대시보드 · 알림 · 품질 평가 (`dashboard/`, `eval/`)

- [ ] 역할2가 서버를 띄우면 대시보드 `AgentScope`의 요약 숫자·Jaeger 표가 보이는지 확인
- [ ] 패널 추가 (`dashboard/README.md`의 TODO 표): 단계별 p95 지연, 장애별 비교, 토큰·비용
- [ ] 알림 규칙 추가 (`dashboard/alerts.yaml` TODO), Slack 테스트 메시지 받기
- [ ] (확장) `eval.score.score` 구현
- 완료 기준: `tests/test_eval.py`의 skip을 지우고 통과. 대시보드에서 장애 5종이 서로 다르게 보임

## 저녁 (모두, 15분)

- [ ] 각자 완료 기준 통과했는지 공유
- [ ] `run_agent.py --mock --fixtures --plan` → 대시보드·Jaeger·`report.py`를 같이 보며 한 바퀴
- [ ] 계약을 바꿔야 할 것 같은 점 모으기 → 리더가 내일 아침 한 PR로 정리
