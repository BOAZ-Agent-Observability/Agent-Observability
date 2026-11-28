# 역할2 (계측 SDK · 인프라) 작업 정리 — kjh

- 브랜치: `feat/kjh_role2`
- 작업일: 2026-11-28
- 환경: macOS (Apple Silicon), Docker Desktop, Python 3.11 + uv 0.13

## 한 일 요약

| TODO (`docs/roles.md` 역할2) | 결과 |
|---|---|
| Span이 끝날 때 메트릭 4종 기록 (`telemetry/spans.py` `_record_metrics()`) | ✅ 구현, `test_span_end_records_metrics` skip 제거 후 통과 |
| 서버 띄우기 (`scripts/up.py`) | ✅ Mac에서 4개 모두 기동 확인 / Windows는 다른 팀원 확인 필요 |
| 이미지 버전과 설정 검증 | ✅ 태그 4개 모두 pull 성공, Collector `otlp/jaeger` exporter 정상 기동 |
| 메트릭 이름 검증 | ✅ Prometheus 이름 4종이 `contracts/span_schema.md`와 일치 (리더 보고 불필요) |
| 완료 기준: Jaeger에서 `agentscope-agent`와 `agentscope-tools`가 한 trace | ✅ 확인 |

## 1. `_record_metrics()` 구현

`contracts/span_schema.md` '메트릭' 표 그대로 기록한다. 라벨은 `contracts.models.MetricAttrs`로만 만든다 (계약 밖 이름 없음).

| Span 종류 | duration | tokens (input/output 따로) | cost | retries |
|---|---|---|---|---|
| `invoke_agent` | ✓ | | | |
| `chat` | ✓ | ✓ (값이 있을 때) | ✓ (`cost_usd`가 있을 때) | ✓ (`retry_count > 0`) |
| `execute_tool` | ✓ | | | ✓ (`retry_count > 0`) |
| `http_client` / `http_server` | 기록 안 함 | | | |

- 라벨: `gen_ai.operation.name`, `gen_ai.request.model`(invoke_agent·chat), `gen_ai.tool.name`(execute_tool), `agentscope.fault`, `error.type`(실패 시만). 토큰에는 `gen_ai.token.type` 추가.
- `agentscope.fault`: `invoke_agent`는 자기 속성값, 자식 Span은 `agent_span`이 ContextVar에 넣어 둔 값.
- `question_id`처럼 값 종류가 많은 것은 라벨에 넣지 않는다 (계약 규칙).

## 2. 서버 기동 확인 (Mac)

`uv run python scripts/up.py` → 4개 컨테이너 모두 정상.

| 서버 | 이미지 | 확인 |
|---|---|---|
| Jaeger | `jaegertracing/jaeger:2.10.0` | `:16686/api/services` 200 |
| Prometheus | `prom/prometheus:v3.5.0` | `:9090/-/ready` 200, scrape 대상 `otel-collector:8889` = up |
| OTel Collector | `otel/opentelemetry-collector-contrib:0.164.0` | 로그 `Everything is ready`, `otlp/jaeger`·`prometheus` exporter 기동 |
| Grafana | `grafana/grafana:13.3.0` | `:3000/api/health` 200, 데이터소스 Jaeger·Prometheus health OK, 대시보드 `AgentScope` 로드 |

## 3. 끝단 검증 (OTLP → Collector → Jaeger·Prometheus)

`telemetry.spans` 헬퍼로 `tool_flaky` 요청 하나를 흉내 내서 OTLP로 보냈다
(에이전트 루프·도구 서버 장애 주입은 역할1 TODO라 헬퍼를 직접 호출).

**Jaeger** — trace 하나에 Span 9개, 서비스 2개가 이어짐:

```
agentscope-agent  invoke_agent agentscope
agentscope-agent  ├─ chat mock
agentscope-agent  └─ execute_tool search
agentscope-agent     ├─ POST /search (resend 0 → 503)
agentscope-tools     │  └─ POST /search
agentscope-agent     ├─ POST /search (resend 1 → 503)
agentscope-tools     │  └─ POST /search
agentscope-agent     └─ POST /search (resend 2 → 200)
agentscope-tools        └─ POST /search
```

**Prometheus** — 계약의 'Prometheus 이름'과 비교:

| 계약 이름 | Prometheus에 실제로 생긴 이름 | 일치 |
|---|---|---|
| `gen_ai_client_operation_duration_seconds` | `..._bucket` / `_count` / `_sum` | ✅ |
| `gen_ai_client_token_usage` | `..._bucket` / `_count` / `_sum` | ✅ |
| `agentscope_usage_cost_usd_total` | `agentscope_usage_cost_usd_total` | ✅ |
| `agentscope_retries_total` | `agentscope_retries_total` | ✅ |

라벨 `agentscope_run_id`, `agentscope_fault`, `gen_ai_operation_name`도 붙어 있어 실행별·장애별로 거를 수 있다.

## 4. 테스트

```
uv run ruff check .          → All checks passed
uv run ruff format --check . → 48 files already formatted
uv run pytest                → 12 passed, 14 skipped (남은 skip은 역할1·3·4 TODO)
```

## 팀에 알릴 것

- **Collector 경고 2개 (지금은 동작함, 나중에 깨질 수 있음)**
  - `"otlp" alias is deprecated; use "otlp_grpc"` → exporter 이름을 `otlp_grpc/jaeger`로 바꾸면 사라진다.
  - `resource_to_telemetry_conversion is deprecated; use resource_constant_labels` → 대체 설정의 동작(라벨 `agentscope_run_id`가 그대로 붙는지)을 확인한 뒤 바꿔야 해서 이번에는 그대로 뒀다.
- **Windows 기동 확인**은 아직 안 됐다. Windows 쓰는 팀원이 `uv run python scripts/up.py` 한 번 돌려 주면 된다.
- 역할3은 이제 Jaeger(`:16686`)에서 trace를 읽을 수 있고, 역할4는 Prometheus 메트릭으로 패널을 만들 수 있다.
- uv가 없으면 `brew install uv` (Mac) 먼저.
