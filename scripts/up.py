"""서버 4개 켜기: OTel Collector, Jaeger, Prometheus, Grafana.

Grafana http://localhost:3000 (admin/admin) · Jaeger http://localhost:16686 · Prometheus http://localhost:9090
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if not (ROOT / ".env").exists():
    raise SystemExit(".env가 없다: .env.example을 복사해 .env를 만든다")
subprocess.run(["docker", "compose", "up", "-d", "--wait"], cwd=ROOT, check=True)
print("Grafana    http://localhost:3000  (admin/admin) → 대시보드 AgentScope")
print("Jaeger     http://localhost:16686")
print("Prometheus http://localhost:9090")
