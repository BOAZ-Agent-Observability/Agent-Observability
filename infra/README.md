# infra/ — 관측성 파이프라인 서버 설정

담당: 역할2. 서버는 루트의 `docker-compose.yml`로 띄운다 (`scripts/up.py`).

```
계측 SDK ──OTLP/HTTP :4318──▶ OTel Collector ─┬─▶ Jaeger      Trace 저장·조회   :16686
                                              └─▶ Prometheus  메트릭 DB         :9090
                                                        └────────▶ Grafana 대시보드·알림 :3000
```

| 파일 | 내용 |
|---|---|
| `collector.yaml` | OTLP 받기 → trace는 Jaeger, metric은 Prometheus용 :8889 |
| `prometheus.yml` | Collector :8889를 5초마다 긁기 |
| `grafana/datasources.yaml` | Grafana → Prometheus(uid `prometheus`), Jaeger(uid `jaeger`) |

- 버전 고정: Collector contrib 0.164.0, Jaeger 2.10.0, Prometheus v3.5.0, Grafana 13.3.0
- Jaeger는 메모리 저장소다. 서버를 끄면 trace가 지워진다 (MVP 범위). 오래 둘 trace는 `scripts/report.py`로 보고서를 남긴다.
- 메트릭 이름은 Collector가 Prometheus 규칙으로 바꾼다 (`contracts/span_schema.md`의 '메트릭').
  확인: http://localhost:9090 에서 `gen_ai_client_operation_duration_seconds_count`
