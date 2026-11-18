"""계약 검사: span_schema.md ↔ models.py ↔ fixtures가 서로 맞는지."""

import json
import re
from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from contracts import models as m

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = (ROOT / "contracts" / "span_schema.md").read_text(encoding="utf-8")
FIXTURES = ROOT / "fixtures"


def _sections() -> dict[str, list[str]]:
    """## 제목 → 그 절의 표 첫 칸(`이름`)들."""
    sections, current = {}, None
    for line in SCHEMA.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif current and (hit := re.match(r"\|\s*`([^`]+)`", line)):
            sections[current].append(hit[1])
    return sections


def test_span_schema_md_matches_models():
    sections = _sections()
    for name, model in m.SPAN_ATTRS.items():
        assert set(sections[name]) == {f.alias for f in model.model_fields.values()}, name


def test_metric_table_matches_models():
    metric_rows = [
        r
        for r in SCHEMA.splitlines()
        if r.startswith("| `") and "histogram" in r or r.startswith("| `") and "counter" in r
    ]
    documented = {re.match(r"\|\s*`([^`]+)`", r)[1]: r for r in metric_rows}
    assert set(documented) == {x.name for x in m.METRICS.values()}
    for metric in m.METRICS.values():
        row = documented[metric.name]
        assert f"`{metric.prometheus}`" in row and metric.kind in row, metric.name
    label_names = set(_sections()["메트릭"]) - set(documented)
    assert label_names == {f.alias for f in m.MetricAttrs.model_fields.values()}


def test_span_fixture_follows_contract():
    for line in (FIXTURES / "spans.jsonl").read_text(encoding="utf-8").splitlines():
        span = json.loads(line)
        resource = span["resource"]["attributes"]
        if resource["service.name"] == m.SERVICE_AGENT:
            m.ResourceAttrs.model_validate(
                {k: v for k, v in resource.items() if k.startswith("agentscope.")}
            )
        kind = span["kind"].removeprefix("SpanKind.").lower()
        m.SPAN_ATTRS[m.span_type(span["attributes"], kind)].model_validate(span["attributes"])


def test_run_id_rule():
    assert m.make_run_id("qwen", datetime(2026, 11, 18, 11, 30, 6)) == "20261118_qwen_113006"
    with pytest.raises(ValueError):
        m.make_run_id("qwen/qwen3")  # 모델 별칭에 / 금지


def test_experiment_plan_is_100_requests():
    assert sum(m.EXPERIMENT_PLAN.values()) == 100
    assert set(m.EXPERIMENT_PLAN) == set(m.Fault)


def test_body_attributes_are_rejected():
    """본문 저장 금지: 계약 밖 속성(예: 프롬프트 메시지)은 모델이 막는다."""
    with pytest.raises(ValidationError):
        m.ChatAttrs.model_validate(
            {
                "gen_ai.request.model": "x",
                "gen_ai.provider.name": "mock",
                "gen_ai.input.messages": "[{...prompt...}]",
            }
        )
    with pytest.raises(ValidationError):
        m.HttpClientAttrs.model_validate(
            {"http.request.method": "POST", "url.path": "/search", "url.query": "q=secret"}
        )
    with pytest.raises(ValidationError):  # 메트릭 라벨에 질문 id 같은 고유값 금지
        m.MetricAttrs.model_validate(
            {"gen_ai.operation.name": "chat", "agentscope.question_id": "5a8b"}
        )
