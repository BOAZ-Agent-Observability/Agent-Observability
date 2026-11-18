"""서버 끄기. --volumes를 붙이면 Prometheus·Grafana 데이터까지 지운다.

Jaeger는 메모리 저장소라 끄면 항상 지워진다.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

subprocess.run(["docker", "compose", "down", *sys.argv[1:]], cwd=ROOT, check=True)
