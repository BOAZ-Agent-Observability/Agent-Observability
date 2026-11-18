# fixtures/ — 모듈 사이에 주고받는 샘플

다른 사람 작업이 끝나기 전에도 각자 개발할 수 있게 둔다. `tests/test_contracts.py`가 계약대로인지 검사한다.

| 파일 | 만드는 쪽 → 쓰는 쪽 | 내용 |
|---|---|---|
| `hotpotqa_sample.json` | 데이터 → 역할1·4 | HotpotQA distractor dev 4문항 (원본 모양 그대로) |
| `spans.jsonl` | 역할1·2 → 역할3 | file 백엔드 모양의 Span 74개. 실행 `20261118_mock_090000`, MockLLM |

`spans.jsonl` 시나리오: 요청 5개, 장애 하나씩 (`none`, `tool_latency`, `tool_error`, `tool_flaky`, `tool_loop`).
에이전트(`agentscope-agent`)와 도구 서버(`agentscope-tools`) Span이 섞여 있고 traceparent로 한 trace에 이어져 있다.

| 장애 | LLM 호출 | 도구 호출 | 도구 실패 | 도구 재시도 | 병목 |
|---|---|---|---|---|---|
| none | 2 | 1 | 0 | 0 | LLM 호출 |
| tool_latency | 2 | 1 | 0 | 0 | 도구 호출 |
| tool_error | 5 | 4 | 4 | 8 | 도구 재시도 |
| tool_flaky | 2 | 1 | 0 | 2 | 도구 재시도 |
| tool_loop | 5 | 4 | 0 | 0 | LLM 호출 (반복 호출) |

계약이 바뀌면 이 파일들도 같은 PR에서 다시 만든다. HotpotQA는 CC BY-SA 4.0 라이선스다.
