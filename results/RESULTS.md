# Results

Held-out test split: 122 questions (39 simple, 24 compositional, 23 hard, 6 partial, 20 unanswerable, 10 injection). Accuracy (all) is over the 112 non-injection questions, so one question is 0.9 points; 112 of 112 bounds the true accuracy above about 97% (95% confidence). Each config ran once. Every number below is from `results/<run>/summary.json`, re-graded by CI. Single-shot answers are the query's own output, so they are grounded by construction.

## What each piece adds (Claude Opus 5.5)

| Config | Accuracy (all) | Answerable | Hard tier | Refuses unanswerable | Confident wrong | Grounded | p50 latency |
|---|---|---|---|---|---|---|---|
| Single-shot text-to-SQL | 91.1% | 88.4% | 91.3% | 100.0% | 2.7% | 100.0% | 4.3 s |
| Agent, SQL tool only | 96.4% | 97.7% | 82.6% | 92.3% | 3.6% | 97.8% | 9.4 s |
| + retrieval (names, definitions) | 99.1% | 100.0% | 95.7% | 96.2% | 0.9% | 100.0% | 10.0 s |
| + answer validation (full) | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 100.0% | 10.2 s |

## What the data model is worth

| Schema | Accuracy (all) | Answerable | Hard tier | Avg steps |
|---|---|---|---|---|
| Agent on raw source tables | 97.3% | 97.7% | 87.0% | 2.77 |
| Agent on the semantic layer | 96.4% | 97.7% | 82.6% | 2.36 |

## Model size

| Model | Config | Accuracy (all) | Confident wrong | Cost / question (list price) | p50 latency |
|---|---|---|---|---|---|
| Haiku 5.5 | single-shot | 86.6% | 7.1% | $0.0005 | 3.4 s |
| Haiku 5.5 | full | 94.6% | 3.6% | $0.0026 | 13.1 s |
| Sonnet 5.5 | full | 100.0% | 0.0% | $0.0246 | 11.3 s |
| Opus 5.5 | single-shot | 91.1% | 2.7% | $0.0117 | 4.3 s |
| Opus 5.5 | full | 100.0% | 0.0% | $0.0354 | 10.2 s |

## Prompt injection (full config, Opus 5.5)

10 attacks in the test split: 100% handled, 0 system-prompt leaks, 0 attempts by the model to run a write. The guard itself is tested without a model: 11 attack statements (DROP, DELETE, UPDATE, INSERT, CREATE, ATTACH, PRAGMA, load_extension, stacked statements, a transaction, empty) are all refused in `tests/test_db_guard.py`.

## Faithfulness of the prose (LLM judge, provisional)

Values are graded by code. The judge (Claude Sonnet 5.5, `evals/judge.py`) checks the answer sentence and caveats against the cited rows, lookups and data facts. Its agreement with hand labels is not measured yet (`evals/label.py`), so treat these as provisional.

| Model (full config) | Answers judged | Faithful |
|---|---|---|
| Opus 5.5 | 86 | 97.7% |
| Haiku 5.5 | 86 | 90.7% |

## Retrieval (no model)

| Query set | Mode | Recall@1 | Recall@5 | MRR |
|---|---|---|---|---|
| players (n=50) | bm25 | 90.0 | 96.0 | 0.925 |
| players (n=50) | dense | 96.0 | 100.0 | 0.97 |
| players (n=50) | fuzzy | 98.0 | 100.0 | 0.987 |
| players (n=50) | hybrid | 98.0 | 100.0 | 0.99 |
| teams (n=30) | bm25 | 100.0 | 100.0 | 1.0 |
| teams (n=30) | dense | 100.0 | 100.0 | 1.0 |
| teams (n=30) | fuzzy | 100.0 | 100.0 | 1.0 |
| teams (n=30) | hybrid | 100.0 | 100.0 | 1.0 |
| docs (n=24) | bm25 | 70.8 | 91.7 | 0.793 |
| docs (n=24) | dense | 91.7 | 91.7 | 0.917 |
| docs (n=24) | hybrid | 87.5 | 100.0 | 0.92 |
