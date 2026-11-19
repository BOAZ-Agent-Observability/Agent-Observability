"""Claude Code 파일 보호 hook. CLAUDE.md의 '건드리면 안 되는 파일'을 실제로 강제한다.

- PreToolUse (Edit/Write/MultiEdit/NotebookEdit/Bash):
  보호 파일 수정을 막거나(deny) 사람에게 묻는다(ask).
- SessionStart (--session): 현재 역할과 담당 폴더를 Claude에게 알려 준다.

역할은 환경변수 AGENTSCOPE_ROLE 또는 .env의 AGENTSCOPE_ROLE로 정한다.
  leader | agent(역할1) | telemetry(역할2) | analysis(역할3) | dashboard(역할4)
표준 라이브러리만 쓴다 (uv·venv 없이도 돈다). Python 3.8+.
"""

import json
import os
import re
import sys
from pathlib import Path, PurePosixPath

# ── 규칙 (CLAUDE.md, .github/CODEOWNERS와 같게 유지) ──

# 리더만 고친다. 리더가 아니면 deny.
LEADER_ONLY = (
    "contracts/",
    "fixtures/",
    ".github/",
    ".claude/",
    "CLAUDE.md",
    "tests/conftest.py",
    "tests/test_contracts.py",
)

# 누구도 손으로 고치지 않는다. 항상 deny. (경로, 이유)
NEVER_EDIT = (
    (
        "uv.lock",
        "uv.lock은 손으로 고치지 않는다. `uv add`/`uv lock`으로 다시 만든다 (CONTRIBUTING.md).",
    ),
)

# 바꾸기 전에 사람에게 묻는다. (경로, 이유)
ASK_FIRST = (
    ("pyproject.toml", "의존성은 `uv add`로만 추가한다. ruff·pytest 설정 변경이면 팀에 알린다."),
    (".gitattributes", "줄바꿈(LF) 규칙 파일이다. 바꾸면 Mac/Windows 전원에게 영향이 간다."),
    (".pre-commit-config.yaml", "ruff 버전은 pyproject.toml과 같아야 한다."),
)

# 역할별 담당 (CODEOWNERS). 담당 밖이면 ask.
OWNED = {
    "agent": (
        "agent/",
        "tool_api/",
        "data/",
        "scripts/run_agent.py",
        "scripts/tool_server.py",
        "tests/test_agent.py",
    ),
    "telemetry": (
        "telemetry/",
        "infra/",
        "docker-compose.yml",
        "scripts/up.py",
        "scripts/down.py",
        "tests/test_telemetry.py",
    ),
    "analysis": ("analysis/", "scripts/report.py", "tests/test_analysis.py"),
    "dashboard": ("dashboard/", "eval/", "tests/test_eval.py"),
}

# 만들어지는 파일이라 누가 써도 된다.
FREE = ("runs/", "data/cache/", "graft/", ".venv/", ".env")

ROLE_ALIASES = {
    "leader": "leader",
    "리더": "leader",
    "0": "leader",
    "agent": "agent",
    "1": "agent",
    "역할1": "agent",
    "telemetry": "telemetry",
    "2": "telemetry",
    "역할2": "telemetry",
    "analysis": "analysis",
    "3": "analysis",
    "역할3": "analysis",
    "dashboard": "dashboard",
    "4": "dashboard",
    "역할4": "dashboard",
}
ROLE_LABEL = {
    "leader": "리더",
    "agent": "역할1(agent)",
    "telemetry": "역할2(telemetry)",
    "analysis": "역할3(analysis)",
    "dashboard": "역할4(dashboard)",
}

# Bash에서 파일을 바꾸는 명령으로 볼 패턴
BASH_WRITE = re.compile(
    r"(>|\btee\b|\bsed\s+-i|\bperl\s+-i|\brm\b|\bmv\b|\bcp\b|\btruncate\b|\bdd\b|"
    r"\bgit\s+(checkout|restore|rm|mv|apply)\b|\bpatch\b|write_text|open\()"
)


def project_dir() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])


def read_role(root: Path) -> str:
    raw = os.environ.get("AGENTSCOPE_ROLE", "").strip()
    if not raw:
        env = root / ".env"
        try:
            for line in env.read_text(encoding="utf-8").splitlines():
                key, sep, value = line.partition("=")
                if sep and key.strip() == "AGENTSCOPE_ROLE":
                    raw = value.split("#", 1)[0].strip().strip("\"'")
        except OSError:
            pass
    return ROLE_ALIASES.get(raw.lower(), "")


def rel_path(root: Path, raw: str) -> str:
    """프로젝트 기준 상대 경로(posix). 프로젝트 밖이면 ''."""
    p = Path(raw)
    if not p.is_absolute():
        p = root / p
    try:
        return PurePosixPath(p.resolve().relative_to(root.resolve())).as_posix()
    except ValueError:
        return ""


def matches(rel: str, prefixes) -> bool:
    return any(rel == p.rstrip("/") or (p.endswith("/") and rel.startswith(p)) for p in prefixes)


def decide(rel: str, role: str):
    """(decision, reason) 또는 None(허용)."""
    if not rel or matches(rel, FREE):
        return None
    for path, why in NEVER_EDIT:
        if rel == path:
            return "deny", why
    if matches(rel, LEADER_ONLY):
        if role == "leader":
            return None
        return "deny", (
            f"`{rel}`은 리더만 고친다 (계약·공동 샘플·CI·Claude 규칙). "
            "바꿔야 하면 멈추고 사람에게 이유를 알린다. 리더라면 .env에 AGENTSCOPE_ROLE=leader."
        )
    for path, why in ASK_FIRST:
        if rel == path:
            return "ask", f"`{rel}` 수정: {why}"
    if role and role != "leader" and not matches(rel, OWNED[role]):
        return "ask", (
            f"`{rel}`은 {ROLE_LABEL[role]} 담당 밖이다 (.github/CODEOWNERS). "
            f"고친다면 PR 설명에 `담당 밖 수정: {rel} — <이유>`를 적는다. "
            "다른 역할의 TODO(역할N)는 대신 채우지 않는다."
        )
    return None


def check_bash(command: str, role: str):
    if role == "leader" or not BASH_WRITE.search(command):
        return None
    for p in LEADER_ONLY:
        if p.rstrip("/") in command:
            return "deny", (
                f"이 명령은 리더 전용 경로 `{p}`을 바꿀 수 있다. "
                "읽기만 하거나, 바꿔야 하면 멈추고 사람에게 알린다."
            )
    return None


def emit(decision: str, reason: str) -> None:
    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }
    sys.stdout.write(json.dumps(out))


def session_context(root: Path) -> None:
    role = read_role(root)
    if not role:
        msg = (
            "[파일 보호] AGENTSCOPE_ROLE이 설정되지 않았다. "
            "리더 전용 파일(contracts/, fixtures/, .github/, .claude/, CLAUDE.md)은 막혀 있다. "
            "사용자에게 .env에 AGENTSCOPE_ROLE=<leader|agent|telemetry|analysis|dashboard>를 "
            "적으라고 한 번 알려 준다."
        )
    elif role == "leader":
        msg = "[파일 보호] 현재 역할: 리더. 계약 변경은 계약만 담은 PR로 연다."
    else:
        msg = (
            f"[파일 보호] 현재 역할: {ROLE_LABEL[role]}. 담당: {', '.join(OWNED[role])}. "
            "담당 밖 파일은 수정 전에 사용자 확인을 받는다."
        )
    sys.stdout.write(msg)


def main() -> None:
    root = project_dir()
    if "--session" in sys.argv:
        session_context(root)
        return
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except ValueError:
        return
    role = read_role(root)
    tool = data.get("tool_name", "")
    args = data.get("tool_input") or {}
    if tool == "Bash":
        result = check_bash(args.get("command", ""), role)
    else:
        raw = args.get("file_path") or args.get("notebook_path") or ""
        result = decide(rel_path(root, raw), role) if raw else None
    if result:
        emit(*result)


if __name__ == "__main__":
    main()
