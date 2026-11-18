# agent/ — 에이전트 루프와 LLM·도구 클라이언트

담당: 역할1. 아키텍처 그림의 **에이전트**와 **LLM 서비스** 호출.

- **입력**: HotpotQA 문항 (`data.hotpotqa`), `.env`의 `LLM_*`
- **출력**: Span (`contracts/span_schema.md`). 메트릭은 `telemetry.spans`가 Span에서 만든다
- **실행**: `uv run python scripts/run_agent.py --mock --fixtures`
- **mock**: `MockLLM` — 검색 결과가 실패·빈 결과면 다시 검색하는 규칙형 가짜 LLM (반복 호출 재현)

| 파일 | 내용 | 상태 |
|---|---|---|
| `llm.py` | `OpenRouterClient` (provider 고정, 백오프, 시도마다 Span), `MockLLM`, `Pricing` | 완성 |
| `tools.py` | `SEARCH_TOOL` 정의, `SearchClient.search()` (도구 서버 호출 + 재시도) | **TODO** `search` |
| `loop.py` | `run_question()`, `_chat()` (완성, 참고용 예시), `_solve()`, `_search()` | **TODO** `_solve`, `_search` |

문단 10개를 프롬프트에 넣지 않는다. search로만 보여준다.
