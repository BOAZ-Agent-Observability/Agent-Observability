# Claude Code 규칙 (이 저장소에서 일하는 모든 Claude가 따른다)

## 꼭 지킬 것

1. **계약을 마음대로 고치지 않는다.** `contracts/`(span_schema.md, models.py)는 리더 승인 없이는 바꾸지 않는다.
   바꿔야 할 것 같으면 멈추고 사람에게 이유를 알린다.
2. **계약 밖에서 스키마를 정의하지 않는다.** Span 속성·메트릭 이름은 `contracts.models`에서 가져다 쓴다.
   Span 속성은 `telemetry.spans`의 `step.set(<계약 모델>)`로만 넣는다. 메트릭은 `telemetry.spans`가 Span이 끝날 때 기록한다.
3. **본문을 저장하지 않는다.** 프롬프트, 메시지, 답변 전문, 검색어, 문단 본문을 Span·메트릭·로그·파일 어디에도 남기지 않는다.
   저장해도 되는 것은 `contracts/README.md`의 '저장 금지' 절에 있다.
4. **담당 폴더 밖을 고치면 PR 설명에 적는다:** `담당 밖 수정: <경로> — <이유>`. 담당은 `.github/CODEOWNERS`.
5. Agent 프레임워크(LangChain, LlamaIndex 등)를 쓰지 않는다.
6. **TODO는 담당자가 구현한다.** 다른 역할의 `TODO(역할N)`을 대신 채우지 않는다. 구현하면 그 테스트의 skip을 지운다.

## 건드리면 안 되는 파일

`.claude/hooks/guard.py`가 아래 규칙을 실제로 강제한다 (`.claude/settings.json`의 hook). 막히면 우회하지 말고 멈춰서 사람에게 알린다.
역할은 `.env`의 `AGENTSCOPE_ROLE`로 정한다: `leader` | `agent`(역할1) | `telemetry`(역할2) | `analysis`(역할3) | `dashboard`(역할4).

| 등급 | 파일 | 이유 |
|---|---|---|
| 리더만 (그 외 차단) | `contracts/`, `fixtures/`, `.github/`, `.claude/`, `CLAUDE.md`, `tests/conftest.py`, `tests/test_contracts.py` | 계약·공동 샘플·CI·Claude 규칙. 바뀌면 전원에게 영향 |
| 아무도 손으로 안 고침 (차단) | `uv.lock` | `uv add` / `uv lock`으로만 만든다. 충돌 해결은 CONTRIBUTING.md 절차 |
| 묻고 고침 | `pyproject.toml`, `.gitattributes`, `.pre-commit-config.yaml` | 의존성은 `uv add`로만. 줄바꿈·ruff 설정은 팀 공통 |
| 묻고 고침 | 내 역할의 담당 밖 파일 (`.github/CODEOWNERS`) | 고치면 PR에 `담당 밖 수정: <경로> — <이유>` |

- 차단된 파일을 Bash(`sed -i`, `>`, `rm`, `mv`, `cp`, `git checkout` 등)로 우회해서 고치지 않는다.
- hook 자체(`.claude/`)와 이 파일을 끄거나 고치지 않는다. 규칙 변경은 리더가 PR로 한다.
- `AGENTSCOPE_ROLE`이 비어 있으면 리더 전용 파일만 막힌다. 사용자에게 설정하라고 한 번 알린다.

## 작업 방식

- Python 3.11 + uv. 의존성은 `uv add`로만 추가한다.
- 경로는 `pathlib`, 파일은 `encoding="utf-8"`. Mac과 Windows에서 모두 돌아야 한다.
- 서버(Collector, Jaeger, Prometheus, Grafana)는 Docker Compose로만 띄운다. 서버 없이 확인할 때는 `AGENTSCOPE_BACKEND=file`.
- 끝내기 전에 `uv run ruff check . && uv run ruff format --check . && uv run pytest`가 통과해야 한다.
- 다른 모듈을 기다리지 말고 `fixtures/`의 샘플과 mock(`agent.llm.MockLLM`, `--fixtures`, file 백엔드)으로 개발한다.
