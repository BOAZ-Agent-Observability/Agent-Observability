# contracts/ — 모두가 따르는 약속

| 파일 | 내용 |
|---|---|
| `span_schema.md` | Span 종류별 속성, 메트릭 이름·라벨 |
| `models.py` | 위 문서와 같은 구조의 pydantic 모델, 장애 종류, 실험 계획, run_id 규칙 |

## 수정 절차

**계약 수정은 리더 승인이 필요하다.** `.github/CODEOWNERS`가 `contracts/`의 승인자를 리더로 정한다.

1. 계약만 바꾸는 PR을 따로 연다. 다른 변경을 섞지 않는다.
2. 두 파일(`span_schema.md`, `models.py`)과 `fixtures/`를 함께 고친다. `uv run pytest`가 통과해야 한다.
3. 메트릭 이름·라벨이 바뀌면 `dashboard/`의 PromQL도 같은 PR에서 고친다.
4. 리더가 승인하면 병합한다. 병합 뒤 팀 채널에 알린다.

계약 밖(다른 폴더)에서 Span 속성·메트릭 이름을 새로 정의하지 않는다. `contracts.models`에서 가져다 쓴다.

## run_id

`날짜_모델_시분초`, 로컬 시각. 예: `20261118_qwen_113006`

- 모델 자리는 `.env`의 `LLM_MODEL_ALIAS` (mock 실행은 `mock`). 소문자·숫자·하이픈만.
- 만드는 함수: `contracts.models.make_run_id()`
- 실행 하나에 여러 장애가 섞일 수 있다. 장애는 요청마다 `agentscope.fault`로 구분한다.

## 데이터

- 원본: Hugging Face `hotpotqa/hotpot_qa`, 리비전 `1908d6afbbead072334abe2965f91bd2709910ab`,
  파일 `distractor/validation-00000-of-00001.parquet` (HotpotQA distractor dev, 7405문항).
- 100문항 뽑기: 파일의 행 순서 그대로 `random.Random(42).sample(rows, 100)`.
- `question_id` = 원본의 `id`.
- HotpotQA는 질문·정답을 줄 뿐, 관측 데이터는 에이전트를 직접 돌려 만든다.

## 실험 계획 (`EXPERIMENT_PLAN`)

100문항을 순서대로 나눠 장애를 주입한다 (`scripts/run_agent.py --plan`).

| 장애 (`Fault`) | 건수 | 도구 서버 동작 | 확인할 것 |
|---|---|---|---|
| `none` | 40 | 정상 | Trace가 빠짐없이 저장되는가 |
| `tool_latency` | 20 | 응답 지연 (`TOOL_FAULT_LATENCY_S`, 기본 3초) | 느린 호출을 찾을 수 있는가 |
| `tool_error` | 15 | 항상 500 | 실패한 Span을 찾을 수 있는가 |
| `tool_flaky` | 15 | 처음 두 번 503, 세 번째에 200 | 재시도 횟수와 추가 지연이 보이는가 |
| `tool_loop` | 10 | 빈 결과 | 반복 호출과 토큰·비용 증가가 보이는가 |

## 판정 규칙 (analysis/)

- 요청 실패: invoke_agent에 `error.type`이 있다 (답을 못 냄).
- 도구 실패: execute_tool에 `error.type`이 있다 (요청은 성공할 수도 있다).
- 반복 호출: 한 trace에서 같은 도구를 `LOOP_THRESHOLD`(3)번 이상 부름.
- 지연 분해: 루트 시간을 `llm`, `llm_retry`, `tool`, `tool_retry`, `other`로 나눈다.
  `*_retry` = 그 Span 시간 − 마지막 HTTP 시도 Span 시간.

## 저장 금지

프롬프트, 메시지, 답변 전문, 검색어, 문단 본문은 Span·메트릭·로그 어디에도 넣지 않는다.
저장하는 것: run_id, question_id, 장애 종류, 도구 이름, 검색된 문단 제목, 토큰, 비용, 지연, provider, HTTP 상태, 재시도 횟수, 최종 답(100자 이하).
실제 운영으로 넓힐 때는 개인정보·API 키가 들어갈 수 있는 값을 마스킹하거나 수집하지 않는다.
