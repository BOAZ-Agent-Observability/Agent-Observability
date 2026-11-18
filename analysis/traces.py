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

from contracts.models import SERVICE_AGENT, ExecuteToolAttrs, span_type
from telemetry import otel

TITLES_KEY = ExecuteToolAttrs.model_fields["retrieved_titles"].alias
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


def load_spans(run_id: str, source: str | None = None) -> list[Span]:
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
        for line in path.read_text(encoding="utf-8").splitlines():
            if line:
                spans.append(parse_sdk_json(json.loads(line)))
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
        "tags": json.dumps({"agentscope.run_id": run_id}),
        "start": now_us - LOOKBACK_S * 1_000_000,
        "end": now_us,
        "limit": 10000,
    }
    with httpx.Client(timeout=30, trust_env=False) as client:
        r = client.get(f"{url.rstrip('/')}/api/traces", params=params)
        r.raise_for_status()
    return parse_jaeger(r.json())


def parse_jaeger(payload: dict) -> list[Span]:
    """Jaeger /api/traces 응답 → Span.

    TODO(역할3): 응답 모양
      {"data": [{"traceID", "spans": [...], "processes": {pid: {"serviceName"}}}]}
      - span: traceID, spanID, operationName, startTime(µs), duration(µs), processID,
              references [{"refType": "CHILD_OF", "spanID": 부모}], tags [{"key", "value"}]
      - kind는 태그 "span.kind" (없으면 internal)에서 꺼내고 attrs에서는 뺀다
      - agentscope.retrieved_titles(string[])는 JSON 문자열로 오므로 json.loads로 되돌린다
      - duration_ms = duration / 1000
    확인: tests/test_analysis.py::test_parse_jaeger, 서버 켠 상태에서 scripts/report.py <run_id>
    """
    _ = TITLES_KEY
    raise NotImplementedError("TODO(역할3): analysis.traces.parse_jaeger")
