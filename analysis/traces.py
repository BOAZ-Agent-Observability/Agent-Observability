"""Trace 읽기: run_id의 Span을 두 곳 중 하나에서 같은 모양(Span)으로 꺼낸다.

jaeger: Jaeger 조회 API (/api/traces). agentscope.run_id 태그로 찾는다. 주소는 JAEGER_URL.
file:   runs/<run_id>/*.spans.jsonl (플랜 B). 모양은 fixtures/spans.jsonl과 같다.
"""

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import httpx

from contracts.models import RUN_ID_RE, SERVICE_AGENT, ExecuteToolAttrs, InvokeAgentAttrs, span_type
from telemetry import otel

TITLES_KEY = ExecuteToolAttrs.model_fields["retrieved_titles"].alias
RUN_ID_KEY = InvokeAgentAttrs.model_fields["run_id"].alias
LOOKBACK_S = 7 * 24 * 3600  # Jaeger에서 찾을 기간


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_id: str | None
    name: str
    service: str
    kind: str  # client / server / internal
    start_us: int
    duration_ms: float
    attrs: dict = field(default_factory=dict)

    @property
    def type(self) -> str:
        """contracts.SPAN_ATTRS의 키: invoke_agent, chat, execute_tool, http_*."""
        return span_type(self.attrs, self.kind)


class IncompleteTraceFile(Exception):
    """A JSONL writer has not completed the closing record."""


def load_spans(run_id: str, source: str | None = None) -> list[Span]:
    if not RUN_ID_RE.fullmatch(run_id):
        raise ValueError("run_id 형식은 날짜_모델_시분초다")
    source = source or ("file" if otel.backend() == "file" else "jaeger")
    if source == "file":
        return read_files(otel.run_dir(run_id))
    return read_jaeger(run_id, os.environ.get("JAEGER_URL", "http://localhost:16686"))


# ── 파일 (플랜 B) ──────────────────────────────────────────


def _hex(value: str | None) -> str | None:
    return value.removeprefix("0x") if value else None


def _us(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp() * 1_000_000)


def read_files(folder: Path) -> list[Span]:
    spans = []
    for path in sorted(folder.glob("*.spans.jsonl")):
        with path.open("rb") as stream:
            for line in stream:
                if not line.rstrip(b"\r\n"):
                    continue
                try:
                    raw = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    if not line.endswith(b"\n"):
                        raise IncompleteTraceFile(f"{path.name}: 마지막 Span 기록 중") from exc
                    raise ValueError(f"{path.name}: 손상된 Span 레코드") from exc
                spans.append(parse_sdk_json(raw))
    return spans


def parse_sdk_json(s: dict) -> Span:
    """OTel SDK ReadableSpan.to_json() 한 줄 → Span."""
    start, end = _us(s["start_time"]), _us(s["end_time"])
    return Span(
        trace_id=_hex(s["context"]["trace_id"]),
        span_id=_hex(s["context"]["span_id"]),
        parent_id=_hex(s["parent_id"]),
        name=s["name"],
        service=s["resource"]["attributes"].get("service.name", ""),
        kind=s["kind"].removeprefix("SpanKind.").lower(),
        start_us=start,
        duration_ms=(end - start) / 1000,
        attrs=dict(s["attributes"]),
    )


# ── Jaeger ─────────────────────────────────────────────────


def read_jaeger(run_id: str, url: str) -> list[Span]:
    now_us = int(time.time() * 1_000_000)
    params = {
        "service": SERVICE_AGENT,
        "tags": json.dumps({RUN_ID_KEY: run_id}),
        "start": now_us - LOOKBACK_S * 1_000_000,
        "end": now_us,
        "limit": 10000,
    }
    with httpx.Client(timeout=30, trust_env=False) as client:
        r = client.get(f"{url.rstrip('/')}/api/traces", params=params)
        r.raise_for_status()
    return parse_jaeger(r.json())


def parse_jaeger(payload: dict) -> list[Span]:
    """Jaeger 조회 결과를 파일과 동일한 Span으로 변환한다."""
    if payload.get("errors"):
        raise ValueError("Jaeger 조회 결과에 오류가 포함됐다")
    spans = []
    for trace in payload.get("data") or []:
        processes = trace["processes"]
        for item in trace["spans"]:
            attrs = {tag["key"]: tag["value"] for tag in item["tags"]}
            kind = attrs.pop("span.kind", "internal")
            if isinstance(attrs.get(TITLES_KEY), str):
                attrs[TITLES_KEY] = json.loads(attrs[TITLES_KEY])
            trace_id = item["traceID"]
            parent = next(
                (
                    ref["spanID"]
                    for ref in item.get("references") or []
                    if ref["refType"] == "CHILD_OF" and ref.get("traceID", trace_id) == trace_id
                ),
                None,
            )
            spans.append(
                Span(
                    trace_id=trace_id,
                    span_id=item["spanID"],
                    parent_id=parent,
                    name=item["operationName"],
                    service=processes[item["processID"]]["serviceName"],
                    kind=kind,
                    start_us=item["startTime"],
                    duration_ms=item["duration"] / 1000,
                    attrs=attrs,
                )
            )
    return spans
