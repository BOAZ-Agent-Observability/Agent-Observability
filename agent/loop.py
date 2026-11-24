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
    """tool calling 루프. LLM이 답하면 끝, search를 부르면 실행해 결과를 돌려준다.

    MAX_STEPS번 안에 답이 없으면 NoAnswer.
    """
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": item["question"]},
    ]
    for step in range(MAX_STEPS):
        if step == MAX_STEPS - 1:
            messages.append({"role": "user", "content": LAST_STEP})
        msg = _chat(llm, messages, [SEARCH_TOOL])
        calls = msg.get("tool_calls")
        if not calls:
            return _clean(msg.get("content"))
        messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": calls})
        for call in calls:
            try:
                query = str(json.loads(call["function"]["arguments"])["query"])
            except (ValueError, KeyError, TypeError):
                query = ""  # 깨진 인자도 빈 검색으로 돌려 LLM이 다시 고르게 한다
            result = _search(tools, item["id"], query, fault)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
    raise NoAnswer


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
    MockLLM은 "Error"·"No results"로 시작하는 결과를 보면 다시 검색한다 (반복 호출 재현).
    """
    with tool_span("search") as span:
        try:
            result = tools.search(question_id, query, fault)
        except ToolError as e:
            span.set(
                ExecuteToolAttrs(
                    http_status=e.status, retry_count=e.retries, error_type=e.error_type
                )
            )
            return f"Error: search failed ({e.error_type})."
        span.set(
            ExecuteToolAttrs(
                retrieved_titles=[title for title, _ in result.hits],
                http_status=result.status,
                retry_count=result.retries,
            )
        )
    if not result.hits:
        return "No results."
    return "\n\n".join(f"{title}: {text}" for title, text in result.hits)


def _clean(text: str | None) -> str:
    """모델 답 → 짧은 답 (첫 줄, 'Answer:' 접두어 제거, 100자)."""
    lines = (text or "").strip().splitlines()
    first = re.sub(r"^(final answer|answer)\s*:\s*", "", lines[0] if lines else "", flags=re.I)
    answer = first.strip().strip("*").strip()[:ANSWER_MAX]
    if not answer:
        raise NoAnswer
    return answer
