# data/ — HotpotQA 로더

담당: 역할1. 에이전트에게 줄 **테스트 입력 데이터** (관측 데이터는 에이전트를 돌려 직접 만든다).

- **입력**: Hugging Face `hotpotqa/hotpot_qa` distractor validation parquet (리비전 고정, `contracts/README.md`)
- **출력**: 100문항 `list[dict]`. 모양은 `fixtures/hotpotqa_sample.json`
- 받은 파일은 `data/cache/`에 둔다 (git 제외)

| 함수 | 내용 |
|---|---|
| `download()` | parquet 받기 |
| `load_sample()` | 행 순서 그대로 `random.Random(42).sample(rows, 100)` |
| `load_fixture()` | 네트워크 없이 4문항 (`--fixtures`) |
