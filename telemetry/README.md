# telemetry/ — 계측 SDK

담당: 역할2. 아키텍처 그림의 **계측 SDK**.

- **입력**: 에이전트·도구 서버가 넘기는 계약 모델 (`contracts.models`의 `*Attrs`)
- **출력**: OTLP/HTTP → Collector (trace + metric), 또는 `runs/<run_id>/*.jsonl` (플랜 B)
- **설정**: `.env`의 `AGENTSCOPE_BACKEND` (otlp | file), `OTEL_EXPORTER_OTLP_ENDPOINT`
- **확인**: `uv run pytest tests/test_telemetry.py`

| 파일 | 내용 | 상태 |
|---|---|---|
| `otel.py` | `setup()`: Trace·Metric provider, exporter 전환, 계기(Instruments) | 완성 |
| `spans.py` | `agent_span`, `chat_span`, `tool_span`, `http_client_span`, `http_server_span`, traceparent 전파 | 완성 |
| `spans.py` | `_record_metrics()`: Span이 끝날 때 메트릭 4종 기록 | **TODO** |

TODO(확장): 개인정보·키 마스킹 (Collector `transform`/`redaction` 프로세서), 샘플링.
