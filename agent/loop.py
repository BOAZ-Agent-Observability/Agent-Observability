"""에이전트 루프 (프레임워크 없이). 질문 하나를 풀며 LLM과 search 도구를 부르고 Span을 남긴다.

    사용자 요청 → [chat → execute_tool search]* → chat → 응답

LLM이 tool_calls를 주면 search를 실행해 결과를 돌려주고, 답을 주면 끝낸다.
"""

import json
import re
import sys

from agent.llm import LLMError
from agent.tools import SEARCH_TOOL, SearchClient, ToolError
from contracts.models import ANSWER_MAX, ChatAttrs, ExecuteToolAttrs, Fault, InvokeAgentAttrs
from telemetry.spans import agent_span, chat_span, tool_span

MAX_STEPS = 6  # 질문 하나당 LLM 호출 상한

SYSTEM_PROMPT = (
    "Answer the question. Use the search tool to find evidence; each search returns the 2 best "
    "paragraphs. Search again with other words if needed. Reply with only the final answer: "
    "a short phrase (a name, date, number), or yes/no. No explanation, no full sentence."
)
LAST_STEP = "No searches left. Give your best final answer now."


class NoAnswer(Exception):
    error_type = "no_answer"


def run_question(item: dict, llm, tools: SearchClient, run_id: str, fault: Fault) -> str | None:
    """HotpotQA 문항 하나 → 최종 답(짧은 문자열). 실패하면 None."""
    qid = item["id"]
    try:
        with agent_span(qid, llm.model, run_id, fault) as root:
            answer = _solve(item, llm, tools, fault)
            root.set(
                InvokeAgentAttrs(
                    request_model=llm.model,
                    run_id=run_id,
                    question_id=qid,
                    fault=fault,
                    answer=answer,
                )
            )
        return answer
    except Exception as e:
        # 한 문항 실패로 실행 전체를 멈추지 않는다. 메시지는 본문이 섞일 수 있어 타입만 찍는다.
        print(f"[{qid}] 실패: {type(e).__name__}", file=sys.stderr)
        return None


def _solve(item: dict, llm, tools: SearchClient, fault: Fault) -> str:
    """TODO(역할1): tool calling 루프.

    messages = [system: SYSTEM_PROMPT, user: item["question"]]
    MAX_STEPS번까지:
      - 마지막 단계면 user: LAST_STEP을 붙인다
      - msg = _chat(llm, messages, [SEARCH_TOOL])
      - tool_calls가 없으면 return _clean(msg["content"])
      - 있으면 assistant 메시지(tool_calls 포함)를 붙이고, 호출마다
        query = json.loads(arguments)["query"] (깨졌으면 "") → _search(...) 결과를
        {"role": "tool", "tool_call_id": ..., "content": 결과}로 붙인다
    끝까지 답이 없으면 raise NoAnswer
    확인: uv run python scripts/run_agent.py --mock --fixtures, tests/test_agent.py
    """
    _ = (json, SEARCH_TOOL, LAST_STEP, MAX_STEPS)
    raise NotImplementedError("TODO(역할1): agent.loop._solve")


def _chat(llm, messages: list[dict], tools: list[dict] | None = None) -> dict:
    """chat Span 하나 = llm.chat 한 번(재시도 포함). 응답의 assistant message를 돌려준다."""
    with chat_span(llm.model, llm.provider_name) as span:
        base = {"request_model": llm.model, "provider_name": llm.provider_name}
        try:
            reply, status, retries = llm.chat(messages, tools)
        except LLMError as e:
            span.set(
                ChatAttrs(
                    **base, http_status=e.status, retry_count=e.retries, error_type=e.error_type
                )
            )
            raise
        usage = reply.get("usage") or {}
        tokens_in, tokens_out = usage.get("prompt_tokens"), usage.get("completion_tokens")
        span.set(
            ChatAttrs(
                **base,
                response_model=reply.get("model"),
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                cost_usd=llm.pricing.cost(tokens_in, tokens_out),
                http_status=status,
                retry_count=retries,
                upstream_provider=reply.get("provider"),
            )
        )
    return reply["choices"][0]["message"]


def _search(tools: SearchClient, question_id: str, query: str, fault: Fault) -> str:
    """execute_tool Span 하나. 결과를 LLM에 보여 줄 텍스트로 (Span에는 제목만).

    도구가 실패해도 예외를 올리지 않고 LLM에게 실패를 알린다 (요청은 계속된다).

    TODO(역할1): 위 _chat()과 같은 모양으로.
      `with tool_span("search") as span:` 안에서 tools.search(question_id, query, fault)
      - ToolError면 span.set(ExecuteToolAttrs(http_status, retry_count, error_type))
        → "Error: search failed (<error_type>)." 를 돌려준다
      - 성공이면 span.set(ExecuteToolAttrs(retrieved_titles=[제목들], http_status, retry_count))
      - 결과가 비었으면 "No results.", 아니면 "제목: 본문"을 빈 줄로 이어 돌려준다
      MockLLM은 "Error"·"No results"로 시작하는 결과를 보면 다시 검색한다 (반복 호출 재현).
    """
    _ = (tool_span, ToolError, ExecuteToolAttrs)
    raise NotImplementedError("TODO(역할1): agent.loop._search")


def _clean(text: str | None) -> str:
    """모델 답 → 짧은 답 (첫 줄, 'Answer:' 접두어 제거, 100자)."""
    lines = (text or "").strip().splitlines()
    first = re.sub(r"^(final answer|answer)\s*:\s*", "", lines[0] if lines else "", flags=re.I)
    answer = first.strip().strip("*").strip()[:ANSWER_MAX]
    if not answer:
        raise NoAnswer
    return answer
