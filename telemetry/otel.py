"""계측 SDK 초기화: Trace와 Metric을 한 번에. 설정 하나(AGENTSCOPE_BACKEND)로 보낼 곳을 바꾼다.

otlp (기본): OTLP/HTTP → OTel Collector(:4318) → Jaeger(trace), Prometheus(metric).
             주소는 OTEL_EXPORTER_OTLP_ENDPOINT.
file (플랜 B): runs/<run_id>/<service>.spans.jsonl, <service>.metrics.jsonl. 서버가 필요 없다.

전역 TracerProvider를 쓰지 않는다 (OTel은 전역을 한 번만 바꿀 수 있어 테스트·도구 서버와 부딪힌다).
대신 setup()이 만든 Telemetry를 이 모듈이 '현재 것'으로 들고 있고, telemetry.spans가 그걸 쓴다.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import ConsoleMetricExporter, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from contracts.models import METRICS, ResourceAttrs

RUNS_DIR = Path(__file__).resolve().parents[1] / "runs"
BACKENDS = ("otlp", "file")
METRIC_INTERVAL_MS = 5000  # Prometheus가 실행 중에도 값을 보게 5초마다 보낸다


def backend() -> str:
    value = os.environ.get("AGENTSCOPE_BACKEND", "otlp")
    if value not in BACKENDS:
        raise ValueError(f"AGENTSCOPE_BACKEND는 {' 또는 '.join(BACKENDS)}: {value!r}")
    return value


def run_dir(run_id: str) -> Path:
    """플랜 B에서 실행 하나의 파일이 모이는 곳."""
    return RUNS_DIR / run_id


class Instruments:
    """contracts.METRICS의 계기들. telemetry.spans가 Span이 끝날 때 기록한다."""

    def __init__(self, meter: metrics.Meter):
        self.by_key = {}
        for key, m in METRICS.items():
            if m.kind == "histogram":
                self.by_key[key] = meter.create_histogram(
                    m.name,
                    unit=m.unit,
                    description=m.description,
                    explicit_bucket_boundaries_advisory=list(m.boundaries),
                )
            else:
                self.by_key[key] = meter.create_counter(
                    m.name, unit=m.unit, description=m.description
                )

    def __getitem__(self, key: str):
        return self.by_key[key]


@dataclass
class Telemetry:
    tracer_provider: trace.TracerProvider = field(default_factory=trace.NoOpTracerProvider)
    meter_provider: metrics.MeterProvider = field(default_factory=metrics.NoOpMeterProvider)
    _files: list = field(default_factory=list)

    def __post_init__(self):
        self.tracer = self.tracer_provider.get_tracer("agentscope")
        self.instruments = Instruments(self.meter_provider.get_meter("agentscope"))

    def shutdown(self) -> None:
        """남은 Span·메트릭을 보내고 닫는다. 실행이 끝나면 꼭 부른다."""
        for provider in (self.tracer_provider, self.meter_provider):
            if hasattr(provider, "shutdown"):
                provider.shutdown()
        for f in self._files:
            f.close()


_active = Telemetry()  # setup() 전에는 아무것도 보내지 않는다


def active() -> Telemetry:
    return _active


def setup(
    service: str,
    resource: ResourceAttrs | None = None,
    *,
    run_id: str | None = None,
    make_active: bool = True,
) -> Telemetry:
    """Trace·Metric provider를 만든다.

    service: service.name (contracts.SERVICE_AGENT 또는 SERVICE_TOOLS)
    resource: 에이전트의 Resource 속성 (run_id). 도구 서버는 None.
    run_id: file 백엔드에서 파일을 둘 폴더. 없으면 resource의 run_id.
    make_active: True면 telemetry.spans가 이걸 쓴다 (에이전트). 도구 서버는 False로 따로 들고 쓴다.
    """
    attrs = {"service.name": service, **(resource.otel() if resource else {})}
    res = Resource.create(attrs)
    run_id = run_id or (resource.run_id if resource else None)
    files = []

    if backend() == "file":
        if run_id is None:
            raise ValueError("file 백엔드는 run_id가 필요하다")
        folder = run_dir(run_id)
        folder.mkdir(parents=True, exist_ok=True)
        span_out = (folder / f"{service}.spans.jsonl").open("a", encoding="utf-8", newline="\n")
        metric_out = (folder / f"{service}.metrics.jsonl").open("a", encoding="utf-8", newline="\n")
        files = [span_out, metric_out]
        span_exporter = ConsoleSpanExporter(
            out=span_out, formatter=lambda s: s.to_json(indent=None) + "\n"
        )
        metric_exporter = ConsoleMetricExporter(
            out=metric_out, formatter=lambda m: m.to_json(indent=None) + "\n"
        )
    else:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        span_exporter, metric_exporter = OTLPSpanExporter(), OTLPMetricExporter()

    tracer_provider = TracerProvider(resource=res)
    tracer_provider.add_span_processor(BatchSpanProcessor(span_exporter))
    reader = PeriodicExportingMetricReader(
        metric_exporter, export_interval_millis=METRIC_INTERVAL_MS
    )
    meter_provider = MeterProvider(resource=res, metric_readers=[reader])

    tel = Telemetry(tracer_provider, meter_provider, files)
    if make_active:
        global _active
        _active = tel
    return tel
