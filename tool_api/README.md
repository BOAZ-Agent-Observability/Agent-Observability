# tool_api/ — 외부 API/도구 서버 (검색 + 장애 주입)

담당: 역할1. 아키텍처 그림의 **외부 API/도구**. 에이전트와 다른 서비스(`agentscope-tools`)라 Jaeger에서 따로 보인다.

- `POST /search {"question_id", "query", "k"}` → `{"hits": [{"title", "text"}]}`
- 장애는 요청 헤더 `X-Agentscope-Fault`로 고른다 (표: `contracts/README.md` '실험 계획')
- 받은 `traceparent` 헤더로 에이전트 trace에 이어 붙는다
- 띄우기: 기본은 `run_agent.py`가 프로세스 안에 띄운다. 따로 띄우려면 `scripts/tool_server.py` + `.env`의 `TOOL_API_URL`

| 파일 | 내용 | 상태 |
|---|---|---|
| `server.py` | `ToolServer` (http.server, 요청마다 http_server Span), `rank()` 단어 겹침 검색 | 완성 |
| `server.py` | `ToolServer.handle_search()` 장애 주입 4종 | **TODO** |

TODO(확장): 검색 품질 높이기 (BM25 등), 도구 종류 늘리기 (예: 계산기) — `contracts`의 `gen_ai.tool.name`도 같이.
