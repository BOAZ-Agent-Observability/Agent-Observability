# AgentScope — Agent Observability Platform

AI 에이전트가 답을 만드는 동안 **어떤 모델과 도구를 어떤 순서로 불렀고, 어디서 시간이 걸렸고,
토큰·비용·오류가 얼마나 났는지**를 기록하고 보여주는 개발자용 모니터링 플랫폼.
에이전트 자체가 아니라 **에이전트를 관찰하는 도구**를 만든다.

## 참여자

권준희 · 강신욱 · 김보성 · 박상현 (BOAZ)

## 아키텍처

![에이전트 관측성 아키텍처](docs/architecture.png)

아키텍처는 위아래 두 층으로 나뉜다. 위층은 **관찰 대상**인 에이전트가 일하는 흐름이고,
아래층은 그 과정에서 나온 **계측 데이터**를 모아 저장하고 보여주는 관측성 파이프라인이다.

### 1. 에이전트 상호작용 흐름 (역할1 · `agent/`, `tool_api/`, `data/`)

| 단계 | 하는 일 |
|---|---|
| 사용자 요청 | HotpotQA 질문 100개를 사용자 요청으로 쓴다 (여러 문서를 이어 답해야 하는 질문) |
| 에이전트 | 프레임워크 없이 직접 만든 tool calling 루프. 답을 낼 때까지 LLM과 도구를 번갈아 부른다 |
| LLM 서비스 | OpenRouter(실제 모델) 또는 MockLLM(네트워크 없이 개발·테스트) |
| 외부 API 및 도구 | 별도 서비스인 검색 서버. 실험을 위해 **장애를 일부러 주입**한다 (지연, 오류, 재시도 유도, 빈 결과로 반복 호출 유도) |
| 응답 | 최종 답을 사용자에게 돌려준다 |

### 2. 에이전트 관측성 파이프라인

| 구성 요소 | 역할 | 하는 일 |
|---|---|---|
| 계측 SDK | 역할2 · `telemetry/` | OpenTelemetry로 요청·LLM 호출·도구 호출·HTTP 시도마다 Span을 만들고, 소요 시간·토큰·비용·재시도 메트릭을 기록한다. `traceparent` 헤더로 도구 서버까지 한 trace로 잇는다 |
| OTel Collector | 역할2 · `infra/` | OTLP로 받은 데이터를 trace는 Jaeger로, 메트릭은 Prometheus로 나눠 보낸다 |
| Trace 저장소 (Jaeger) | 역할2 | 요청 하나의 실행 순서와 단계별 시간을 저장·조회한다 |
| Trace 분석·보고서 | 역할3 · `analysis/` | trace를 읽어 **"전체 12초 중 도구 재시도 8초"**처럼 지연을 원인별로 나누고, 실패·반복 호출을 찾는다 |
| 메트릭 DB (Prometheus) | 역할2 | 요청 수·오류 수·지연 분포·토큰·비용을 시계열로 저장한다 |
| 대시보드/UI·알림 | 역할4 · `dashboard/` | Grafana로 전체 수치와 장애별 비교를 보여주고, 기준을 넘으면 Slack으로 알린다 |

### 한 요청의 trace 모양

```
invoke_agent agentscope                  요청 하나 = trace 하나 (agentscope-agent)
├─ chat {model}                          LLM 호출 (토큰·비용)
├─ execute_tool search                   도구 호출 (재시도 포함)
│  ├─ POST /search  → 503                HTTP 시도 1
│  │  └─ POST /search                    도구 서버가 받은 요청 (agentscope-tools)
│  └─ POST /search  → 200                HTTP 시도 2 (재시도)
│     └─ POST /search
└─ chat {model}                          최종 답
```

속성과 메트릭 이름은 [contracts/span_schema.md](contracts/span_schema.md), 장애 실험 계획은
[contracts/README.md](contracts/README.md).

**플랜 B (서버 없이)**: 계측 SDK가 `runs/<run_id>/*.jsonl`에 쓰고 `scripts/report.py`가 같은 분석을 터미널에 출력한다.

## 처음 한 번

1. [uv](https://docs.astral.sh/uv/) 설치 → `uv sync` (Python 3.11은 uv가 받아 온다)
2. `.env.example`을 복사해 `.env`를 만든다. 실제 LLM을 쓰면 `LLM_API_KEY`, `LLM_PROVIDER`, 단가를 채운다
3. `uv run pre-commit install`
4. `uv run pytest` 통과 확인 (skip은 아직 구현하지 않은 TODO)
5. 서버를 쓸 사람은 Docker Desktop 설치

## 서버 켜고 끄기

```
uv run python scripts/up.py      # Collector :4318, Jaeger :16686, Prometheus :9090, Grafana :3000
uv run python scripts/down.py    # 끄기 (--volumes: Prometheus·Grafana 데이터까지 지움)
```

- Grafana http://localhost:3000 (admin / admin) → 대시보드 `AgentScope`
- Jaeger http://localhost:16686 → Service `agentscope-agent` → 요청 하나의 실행 흐름

## 한 바퀴

```
uv run python scripts/run_agent.py --mock --fixtures --plan   # 네트워크 없이 실험 100건 (장애 5종)
uv run python scripts/run_agent.py --limit 5                  # 실제 LLM, HotpotQA 5문항
uv run python scripts/run_agent.py --plan                     # MVP 실험: 정상 40·지연 20·오류 15·재시도 15·반복 10
uv run python scripts/report.py <run_id>                      # 지연 분해·실패·반복 호출 보고서
uv run python scripts/report.py <run_id> --eval               # + 정답 채점 (확장 기능)
```

## 플랜 B: 서버 없이

`.env`에서 `AGENTSCOPE_BACKEND=file` 하나만 바꾼다. Trace·메트릭이 `runs/<run_id>/`에 JSONL로 쌓이고
`scripts/report.py`가 같은 보고서를 출력한다. Grafana·Jaeger 화면만 없다.

## 폴더와 담당

| 폴더 | 담당 | 아키텍처 그림의 상자 | 내용 |
|---|---|---|---|
| `contracts/` | 리더 | (모두의 약속) | Span 속성·메트릭 이름·장애 종류·실험 계획. **수정은 리더 승인** ([규칙](contracts/README.md)) |
| `agent/`, `tool_api/`, `data/` | 역할1 | 에이전트, LLM 서비스, 외부 API/도구 | 에이전트 루프, LLM 클라이언트, 검색 서버와 장애 주입, HotpotQA 로더 |
| `telemetry/`, `infra/`, `docker-compose.yml` | 역할2 | 계측 SDK, OTel Collector, Jaeger, Prometheus | Span·메트릭 헬퍼, 서버 설정 |
| `analysis/` | 역할3 | Trace 저장소 → 분석 | Jaeger·파일에서 trace 읽기, 지연 분해, 반복 호출 탐지, 보고서 |
| `dashboard/`, `eval/` | 역할4 | 대시보드/UI | Grafana 패널·Slack 알림, 응답 품질 평가(확장) |
| `fixtures/` | 공동 | | 모듈 사이에 주고받는 샘플 (장애 5종 trace) |
| `scripts/` | 각 담당 | | 실행 진입점 (Makefile 대신, Mac/Windows 공통) |

역할 분담: [docs/roles.md](docs/roles.md). 첫날 할 일: [docs/day1.md](docs/day1.md). 협업 규칙: [CONTRIBUTING.md](CONTRIBUTING.md).

## 지금 상태

뼈대·계약·서버 설정·실행 스크립트는 돌아간다. 각 역할의 핵심 로직은 `TODO(역할N)`으로 비워 두었다
(`NotImplementedError` 또는 빈 동작). 각 TODO의 docstring에 할 일과 확인할 테스트가 적혀 있고,
해당 테스트는 `@pytest.mark.skip(reason="TODO(역할N) ...")`로 꺼져 있다. 구현하면 skip을 지운다.

```
grep -rn "TODO(역할" --include=*.py --include=*.yaml --include=*.md .
```
