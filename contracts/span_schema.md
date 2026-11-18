# Span·메트릭 스키마 (계약)

기준: OpenTelemetry GenAI semantic conventions v1.37 (`gen_ai.*`), HTTP semantic conventions.
표준 이름이 없는 값은 `agentscope.*`를 쓴다.
`contracts/models.py`의 `SPAN_ATTRS`·`METRICS`·`MetricAttrs`와 이 문서가 같아야 한다 (`tests/test_contracts.py`가 검사).

## 규칙

- 사용자 요청(질문) 하나 = trace 하나. 모양:

```
invoke_agent agentscope                       (agentscope-agent)
├─ chat {model}                               LLM 호출 한 번 (재시도 포함)
│  └─ POST /chat/completions                  HTTP 시도 한 번 (실제 LLM일 때만)
├─ execute_tool search                        도구 호출 한 번 (재시도 포함)
│  ├─ POST /search  resend_count=0  → 503     HTTP 시도 한 번
│  │  └─ POST /search                         (agentscope-tools) 서버가 받은 요청
│  └─ POST /search  resend_count=1  → 200
│     └─ POST /search                         (agentscope-tools)
└─ chat {model}
```

- 도구 서버는 다른 서비스(`agentscope-tools`)다. 에이전트가 `traceparent` 헤더로 trace를 넘겨 한 trace로 이어진다.
- 지연은 Span 시작~끝 시간이다. 따로 속성을 두지 않는다. 재시도에 쓴 시간 = 도구(또는 chat) Span 시간 − 마지막 시도 Span 시간.
- 속성은 계약 모델로만 넣는다: `step.set(ChatAttrs(...))` (`telemetry.spans`). 계약에 없는 속성은 모델이 거부한다.
- `error.type`이 있으면 Span 상태를 ERROR로 둔다 (Jaeger에서 빨갛게 보인다). 예외 메시지는 남기지 않는다.
- 저장 금지: 프롬프트, 메시지, 답변 전문, 검색어, 문단 본문.
  그래서 `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result`, `url.query`, `url.full`은 쓰지 않는다.

## resource

에이전트 프로세스의 Resource 속성. `service.name`은 `agentscope-agent`로 같이 넣는다.
도구 서버는 `service.name=agentscope-tools`만 넣는다.

| 속성 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `agentscope.run_id` | string | ✓ | 날짜_모델_시분초. 메트릭 라벨 `agentscope_run_id`가 된다 |

## invoke_agent

Span 이름: `invoke_agent agentscope`

| 속성 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `gen_ai.operation.name` | string | ✓ | `invoke_agent` |
| `gen_ai.agent.name` | string | ✓ | `agentscope` |
| `gen_ai.request.model` | string | ✓ | 예: `qwen/qwen3-32b` |
| `agentscope.run_id` | string | ✓ | resource와 같은 값. Jaeger에서 태그로 찾으려고 Span에도 넣는다 |
| `agentscope.question_id` | string | ✓ | HotpotQA `id` |
| `agentscope.fault` | string | ✓ | 이 요청에 주입한 장애 (`none` / `tool_latency` / `tool_error` / `tool_flaky` / `tool_loop`) |
| `agentscope.answer` | string |  | 최종 답 (100자 이하) |
| `error.type` | string |  | 실패했을 때만. 예: `no_answer`, `429` |

## chat

Span 이름: `chat {gen_ai.request.model}`. 재시도까지 합쳐 Span 하나.

| 속성 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `gen_ai.operation.name` | string | ✓ | `chat` |
| `gen_ai.provider.name` | string | ✓ | `openrouter` 또는 `mock` |
| `gen_ai.request.model` | string | ✓ | 요청한 모델 |
| `gen_ai.response.model` | string |  | 응답에 적힌 모델 |
| `gen_ai.usage.input_tokens` | int |  | 입력 토큰 |
| `gen_ai.usage.output_tokens` | int |  | 출력 토큰 |
| `agentscope.usage.cost_usd` | double |  | 예상 비용 (`.env`의 단가 × 토큰) |
| `http.response.status_code` | int |  | 마지막 시도의 HTTP 상태 |
| `http.request.resend_count` | int | ✓ | 재시도 횟수 (처음 시도는 안 셈) |
| `agentscope.upstream_provider` | string |  | OpenRouter 응답의 `provider` (고정한 값과 같아야 함) |
| `error.type` | string |  | 실패했을 때만. 예: `timeout`, `429` |

## execute_tool

Span 이름: `execute_tool search`. 재시도까지 합쳐 Span 하나.

| 속성 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `gen_ai.operation.name` | string | ✓ | `execute_tool` |
| `gen_ai.tool.name` | string | ✓ | `search` |
| `agentscope.retrieved_titles` | string[] | ✓ | 돌려준 문단 제목, 순위 순 (실패·빈 결과면 빈 배열) |
| `http.response.status_code` | int |  | 마지막 시도의 HTTP 상태 |
| `http.request.resend_count` | int | ✓ | 재시도 횟수 |
| `error.type` | string |  | 실패했을 때만. 예: `500`, `timeout` |

## http_client

Span 이름: `{method} {url.path}` (예: `POST /search`). kind = CLIENT. HTTP 시도 한 번 = Span 하나.

| 속성 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `http.request.method` | string | ✓ | `GET` / `POST` |
| `url.path` | string | ✓ | 경로만. 쿼리스트링 금지 |
| `http.response.status_code` | int |  | 응답 상태 (시간 초과면 없음) |
| `http.request.resend_count` | int | ✓ | 몇 번째 재시도인지 (첫 시도 0) |
| `error.type` | string |  | 200이 아니면. 예: `503`, `timeout` |

## http_server

Span 이름: `{method} {url.path}`. kind = SERVER. 도구 서버(`agentscope-tools`)가 만든다.

| 속성 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `http.request.method` | string | ✓ | `GET` / `POST` |
| `url.path` | string | ✓ | 경로만 |
| `http.response.status_code` | int |  | 돌려준 상태 |
| `agentscope.fault` | string | ✓ | 요청 헤더로 받은 장애 |
| `error.type` | string |  | 200이 아니면 |

## 메트릭

Span이 끝날 때 `telemetry.spans`가 자동으로 기록한다 (에이전트 코드는 메트릭을 직접 다루지 않는다).
Collector가 Prometheus 이름으로 바꿔 내보낸다: 점은 밑줄, 단위 `s`는 `_seconds`, counter는 `_total`.

| 메트릭 | 종류 | 단위 | Prometheus 이름 | 기록 시점 |
|---|---|---|---|---|
| `gen_ai.client.operation.duration` | histogram | s | `gen_ai_client_operation_duration_seconds` | invoke_agent·chat·execute_tool Span이 끝날 때 |
| `gen_ai.client.token.usage` | histogram | {token} | `gen_ai_client_token_usage` | chat (input·output 따로) |
| `agentscope.usage.cost_usd` | counter | {USD} | `agentscope_usage_cost_usd_total` | chat |
| `agentscope.retries` | counter | {retry} | `agentscope_retries_total` | chat·execute_tool (재시도가 있을 때) |

### 메트릭 속성

Prometheus 라벨이 된다 (점 → 밑줄). 값 종류가 적은 것만. resource의 `agentscope.run_id`, `service.name`도 라벨로 붙는다.

| 속성 | 설명 |
|---|---|
| `gen_ai.operation.name` | `invoke_agent` / `chat` / `execute_tool` |
| `gen_ai.request.model` | invoke_agent·chat |
| `gen_ai.tool.name` | execute_tool |
| `gen_ai.token.type` | token.usage만. `input` / `output` |
| `agentscope.fault` | 그 요청에 주입한 장애 |
| `error.type` | 실패했을 때만 |

자주 쓰는 질의:

- 요청 수: `gen_ai_client_operation_duration_seconds_count{gen_ai_operation_name="invoke_agent"}`
- 오류 요청 수: 위에 `error_type!=""` 추가
- 단계별 p95: `histogram_quantile(0.95, sum by (le, gen_ai_operation_name) (rate(gen_ai_client_operation_duration_seconds_bucket[5m])))`
