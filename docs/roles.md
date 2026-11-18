# 역할 분담

AgentScope(Agent Observability Platform)를 4명 + 리더가 나눠 만든다.
뼈대·계약·서버 설정·실행 스크립트는 이미 돌아가고, **각 역할의 핵심 로직은 `TODO(역할N)`으로 비어 있다.**

## 한눈에 보기

```
에이전트 상호작용 흐름 (서비스 플로우)                                         ← 역할1
  사용자 요청 ──▶ 에이전트 ──LLM 호출──▶ LLM 서비스 (OpenRouter / MockLLM)
                    │      ──툴 호출───▶ 외부 API/도구 (검색 서버 + 장애 주입)
                    │      ──응답─────▶ 사용자
                    ▼
에이전트 관측성 파이프라인
  계측 SDK ──▶ OTel Collector ─┬─▶ Trace 저장소 (Jaeger)    ──▶ Trace 분석·보고서   ← 역할3
                               └─▶ 메트릭 DB (Prometheus)   ──▶ 대시보드/UI·알림     ← 역할4
  └────────────── 역할2 ──────────────┘
```

| 역할 | 맡는 것 | 폴더 | 아키텍처 그림의 상자 |
|---|---|---|---|
| **리더** | 계약, 공동 샘플, 팀 운영 | `contracts/`, `fixtures/` | (모두의 약속) |
| **역할1** | 에이전트 · LLM · 외부 도구 | `agent/`, `tool_api/`, `data/` | 에이전트, LLM 서비스, 외부 API/도구 |
| **역할2** | 계측 SDK · 인프라 | `telemetry/`, `infra/`, `docker-compose.yml` | 계측 SDK, OTel Collector, Jaeger, Prometheus |
| **역할3** | Trace 분석 | `analysis/` | Trace 저장소 → 분석 |
| **역할4** | 대시보드 · 알림 · 품질 평가 | `dashboard/`, `eval/` | 대시보드/UI |

담당 폴더는 `.github/CODEOWNERS`에도 적혀 있다. PR이 그 폴더를 건드리면 담당자에게 리뷰 요청이 간다.

---

## 리더

**하는 일**: 모두가 따르는 약속(계약)을 지키고, 팀이 막히지 않게 한다.

- `contracts/` — Span 속성, 메트릭 이름·라벨, 장애 종류(`Fault`), 실험 계획(`EXPERIMENT_PLAN`), run_id 규칙
- `fixtures/` — 모듈 사이에 주고받는 샘플 (`spans.jsonl`: 장애 5종 요청 하나씩)
- 계약 변경 PR 승인 (CI 검사 `leader-approved`)

**첫날 할 일**

- [ ] GitHub 저장소 push, 팀원 초대
- [ ] `.github/CODEOWNERS`, `.github/workflows/contracts-approval.yml`의 아이디 채우기
- [ ] `main` 보호 규칙 설정 (`CONTRIBUTING.md` 맨 아래)
- [ ] OpenRouter 키·provider·단가, Slack Webhook 주소를 팀에 나눠 주기 (`.env`는 git에 올리지 않는다)
- [ ] 저녁에 "계약을 바꿔야 할 것 같은 점"을 모아 다음 날 아침 한 PR로 정리

---

## 역할1 — 에이전트 · LLM · 외부 도구

**하는 일**: 관찰 대상인 에이전트를 만들고, 장애를 일부러 일으키는 외부 도구 서버를 만든다.
에이전트가 제대로 돌아야 나머지 역할이 진짜 데이터를 볼 수 있다.

| 이미 있는 것 | 위치 |
|---|---|
| LLM 클라이언트 (provider 고정, 백오프, 시도마다 Span) | `agent/llm.py` `OpenRouterClient` |
| 규칙형 가짜 LLM (실패·빈 결과면 다시 검색) | `agent/llm.py` `MockLLM` |
| chat Span 넣는 예시 | `agent/loop.py` `_chat()` |
| 검색 서버 뼈대 + 단어 겹침 검색 | `tool_api/server.py` `ToolServer`, `rank()` |
| HotpotQA 100문항 로더 | `data/hotpotqa.py` |

| TODO | 위치 | 확인할 테스트 |
|---|---|---|
| tool calling 루프 | `agent/loop.py` `_solve()` | `tests/test_agent.py::test_agent_trace_per_fault` |
| 도구 호출 + execute_tool Span | `agent/loop.py` `_search()` | 위와 같음 |
| 도구 서버 호출 (재시도, 시도마다 Span, traceparent 헤더) | `agent/tools.py` `SearchClient.search()` | 위와 같음 |
| 장애 주입 4종 (`tool_latency`, `tool_error`, `tool_flaky`, `tool_loop`) | `tool_api/server.py` `handle_search()` | `tests/test_agent.py::test_tool_server_faults` |

**완료 기준**: `tests/test_agent.py`의 skip을 지우고 통과. `run_agent.py --mock --fixtures --plan`으로 100건이 끝까지 돈다.

**막혔을 때**: 정답 모양은 `fixtures/spans.jsonl`과 `fixtures/README.md`의 시나리오 표.

---

## 역할2 — 계측 SDK · 인프라

**하는 일**: 에이전트가 남긴 기록이 Collector를 거쳐 Jaeger·Prometheus에 들어가게 한다.
서버가 떠야 역할3(Jaeger 읽기)과 역할4(대시보드)가 화면을 볼 수 있다.

| 이미 있는 것 | 위치 |
|---|---|
| Trace·Metric provider, otlp/file 전환 | `telemetry/otel.py` `setup()` |
| Span 헬퍼 5종, traceparent 전파 | `telemetry/spans.py` |
| 서버 4개 설정 | `docker-compose.yml`, `infra/collector.yaml`, `infra/prometheus.yml`, `infra/grafana/datasources.yaml` |

| TODO | 위치 | 확인할 것 |
|---|---|---|
| Span이 끝날 때 메트릭 4종 기록 (소요 시간, 토큰, 비용, 재시도) | `telemetry/spans.py` `_record_metrics()` | `tests/test_telemetry.py::test_span_end_records_metrics` |
| 서버 띄우기 (Mac 한 명, Windows 한 명) | `scripts/up.py` | Grafana :3000, Jaeger :16686, Prometheus :9090이 열림 |
| **이미지 버전과 설정 검증** | `docker-compose.yml`, `infra/collector.yaml` | Jaeger 2.10.0·Prometheus v3.5.0 태그가 받아지는지, Collector `otlp/jaeger` exporter가 뜨는지 |
| **메트릭 이름 검증** | Prometheus :9090 | `gen_ai_client_operation_duration_seconds_count` 등이 `contracts/span_schema.md` 'Prometheus 이름'과 같은지. 다르면 리더에게 |

**완료 기준**: 테스트 skip을 지우고 통과. Jaeger에서 `agentscope-agent`와 `agentscope-tools`가 한 trace로 이어져 보인다.

> 서버 설정은 아직 실제로 띄워 보지 못했다. 역할2의 첫 확인이 가장 중요하다.

---

## 역할3 — Trace 분석

**하는 일**: 저장된 trace를 읽어 **"전체 12초 중 도구 재시도 8초"**처럼 고칠 곳이 바로 보이게 풀어 쓴다.
이 프로젝트의 차별화 포인트다.

| 이미 있는 것 | 위치 |
|---|---|
| Span 모양, 파일 읽기, Jaeger API 호출 | `analysis/traces.py` `Span`, `read_files()`, `read_jaeger()` |
| trace별 묶기, 백분위수 | `analysis/breakdown.py` `analyze()`, `percentile()` |
| 터미널 보고서 출력 | `analysis/report.py` `print_report()` |

| TODO | 위치 | 확인할 테스트 |
|---|---|---|
| 재시도에 쓴 시간 | `analysis/breakdown.py` `_retry_ms()` | `tests/test_analysis.py::test_breakdown_per_fault` |
| trace 하나 → 지연 분해·토큰·비용·반복 호출 | `analysis/breakdown.py` `analyze_trace()` | 위와 같음 |
| 전체·장애별 요약 | `analysis/breakdown.py` `summarize()` | `tests/test_analysis.py::test_summarize` |
| Jaeger 응답 → Span | `analysis/traces.py` `parse_jaeger()` | `tests/test_analysis.py::test_parse_jaeger` |

판정 규칙(요청 실패, 반복 호출 = 같은 도구 3번 이상, 지연 분해 5칸)은 `contracts/README.md` '판정 규칙'.

**완료 기준**: skip 3개를 지우고 통과. `scripts/report.py <run_id>`가 장애별 표와 느린 요청 원인을 출력한다.

**막혔을 때**: `fixtures/spans.jsonl`만으로 끝까지 개발할 수 있다. 역할1·2를 기다리지 않는다.

---

## 역할4 — 대시보드 · 알림 · 품질 평가

**하는 일**: 운영자가 한 화면에서 상태를 보고, 문제가 생기면 Slack으로 알림을 받게 한다.
확장 기능으로 답이 맞았는지도 채점한다.

| 이미 있는 것 | 위치 |
|---|---|
| 요약 숫자 7개 (요청 수, 실패율, 도구 실패, p95, 재시도, 토큰, 비용) + Jaeger trace 표 | `dashboard/agentscope.json` |
| 알림 규칙 1개 (요청 실패율 20% 초과) + Slack 받을 곳 | `dashboard/alerts.yaml` |
| EM/F1, 실패 유형 판정표 | `eval/metrics.py`, `eval/score.py` `classify()` |

| TODO | 위치 | 확인할 것 |
|---|---|---|
| 패널: 단계별 p95 지연, 처리량·오류 | `dashboard/agentscope.json` | Grafana 화면 |
| 패널: 장애별 평균 응답 시간·재시도·요청당 도구 호출 수 | 위와 같음 | 장애 5종이 서로 다르게 보이는지 |
| 패널: 토큰 사용량, 누적 예상 비용 | 위와 같음 | |
| 알림: 도구 p95 5초 초과, 시간당 비용, 반복 호출 | `dashboard/alerts.yaml` | Slack 테스트 메시지 |
| (확장) 요청마다 EM/F1·실패 유형 | `eval/score.py` `score()` | `tests/test_eval.py::test_score_counts_ok_but_wrong` |

쓸 PromQL 예시는 `dashboard/README.md`, 메트릭 이름은 `contracts/span_schema.md` '메트릭'.
Grafana 화면에서 고친 뒤 JSON으로 내보내 `agentscope.json`에 덮어쓰면 된다.

**완료 기준**: 대시보드에서 장애 5종이 구분되고, 일부러 장애를 낸 실행에서 Slack 알림이 온다.

---

## 서로 기다리는 지점

| 누가 | 무엇을 기다리나 | 기다리는 동안 |
|---|---|---|
| 역할3 | 역할2의 서버 (Jaeger 읽기 확인) | `fixtures/spans.jsonl` + file 백엔드로 `analyze_trace`·`summarize` 먼저 |
| 역할4 | 역할2의 서버 + 메트릭 기록 | PromQL을 `contracts/span_schema.md` 표 기준으로 미리 작성, `eval/score.py` 먼저 |
| 역할4 | 역할1의 에이전트 (실제 데이터) | `run_agent.py --mock --fixtures --plan`은 역할1 TODO가 끝나야 의미 있는 데이터가 나온다 |
| 모두 | 계약 변경 | 리더에게 이유를 말하고, 계약만 바꾸는 PR로 |

권장 순서: **1일차 오전 역할2 서버 기동 → 역할1 에이전트 루프** 가 가장 먼저 풀려야 한다.

## 같이 지키는 규칙

- TODO는 담당자가 구현한다. 끝나면 그 테스트의 `@pytest.mark.skip`을 지운다.
- 남의 폴더를 고치면 PR 설명에 `담당 밖 수정: <경로> — <이유>`.
- 프롬프트·답변 전문·검색어·문단 본문은 어디에도 저장하지 않는다 (`contracts/README.md` '저장 금지').
- 커밋 전: `uv run ruff check . && uv run ruff format --check . && uv run pytest`
- 내 TODO 찾기: `grep -rn "TODO(역할N)" agent tool_api telemetry analysis eval dashboard`

## 저녁 맞춰 보기 (1일차, 15분)

1. 각자 완료 기준을 통과했는지 공유
2. `uv run python scripts/run_agent.py --mock --fixtures --plan` 한 번
3. 같은 run_id로 Grafana 대시보드 · Jaeger trace · `scripts/report.py` 보고서를 함께 본다
4. 계약을 바꿔야 할 점을 리더에게 모은다

자세한 체크리스트: [day1.md](day1.md) · 계약: [contracts/README.md](../contracts/README.md)
