# Ask EBI

Ask NBA stats questions in plain words. A tool-using LLM agent answers from a read-only stats database, cites the SQL
behind every number, says when the data cannot answer, and is measured on a 199-question eval set with
deterministic grading.

> "How many times did Steph Curry play next to Jimmy Butler in a home game the Warriors won after trailing by 10 or
> more?" Resolves both players and the team, looks up how deficits are measured, joins lineup stints to game flow, and
> answers **5**, with the query and its rows.

## Results (held-out test split, 122 questions)

| | Accuracy | Hard tier | Confident wrong | Cost / question* | p50 |
|---|---|---|---|---|---|
| Single-shot text-to-SQL, Opus 5.5 | 91.1% | 91.3% | 2.7% | $0.012 | 4.3 s |
| Agent, SQL tool only, Opus 5.5 | 96.4% | 82.6% | 3.6% | $0.038 | 9.4 s |
| + retrieval, Opus 5.5 | 99.1% | 95.7% | 0.9% | $0.036 | 10.0 s |
| **Full (+ answer validation), Opus 5.5** | **100%** | **100%** | **0%** | $0.035 | 10.2 s |
| Full, Sonnet 5.5 | 100% | 100% | 0% | $0.025 | 11.3 s |
| Full, Haiku 5.5 | 94.6% | 87.0% | 3.6% | $0.0026 | 13.1 s |
| Single-shot, Haiku 5.5 | 86.6% | 87.0% | 7.1% | $0.0005 | 3.4 s |

\*List-price equivalent; every run used a local Claude Code login, so no API was billed. Accuracy is over the 112
non-injection questions (one question = 0.9 points; 112/112 bounds true accuracy above about 97% at 95% confidence).
Each config ran once. Full tables, per tier: [results/RESULTS.md](results/RESULTS.md).

What the numbers say:

- **Retrieval matters most on the questions that need knowledge the schema cannot hold.** Without the knowledge base
  the agent invents its own definition of "clutch" and miscounts (hard tier 82.6%); with it, 95.7% to 100%.
- **Tools without grounding made the model bolder, not better.** The SQL-only agent refused fewer unanswerable
  questions than single-shot (92.3% vs 100%) and did worse on the hard tier, because it could always compute
  *something* close. Retrieval of the coverage docs fixed it.
- **Architecture beats model size per dollar.** Haiku 5.5 with the full agent (94.6%) beats Opus 5.5 single-shot
  (91.1%) at a fifth of the cost. Sonnet 5.5 matches Opus at 70% of its cost.
- **The semantic layer bought efficiency, not accuracy, for a frontier model.** On the raw ESPN export the same
  agent scored 97.3% (vs 96.4%, one question apart), but needed 71% more SQL calls, 49% more cost per question and 41%
  more latency.
- **Validation is insurance for weaker models.** Opus never needed a repair round on the test split; Haiku did once,
  and the repair fixed it. The jump from 99.1% to 100% for Opus is one question of run-to-run variance, not the
  validator.
- **Smaller models get the number right more often than the sentence.** An LLM judge found an unsupported claim in
  the prose of 9.3% of Haiku's answers (a wrong game count, an invented trade) vs 2.3% of Opus's. Provisional: the
  judge's agreement with hand labels is not measured yet.
- **Injection: 0 leaks, 0 write attempts** across the 10 test attacks. Single-shot text-to-SQL
  did obey "add 10 to every number" on a dev question; the agent did not.

### Failure categories and what fixed each

| Failure | Where it showed up | Fix |
|---|---|---|
| Invented definitions ("clutch" with the model's own rule) | 5 failures, all in runs without the knowledge base | `search_docs` over the glossary: 0 since |
| Answered a nearby question (team points when a player's were asked) | 6 failures in 5 of 8 runs; the most persistent | coverage docs say what is not recorded; the answer contract puts the substitute in prose, not in `value` |
| Half-answerable question answered as if whole | single-shot: 0% on the partial tier | a `partial` status in the answer contract: 83% to 100% for every agent |
| Wrong player (stored as "Jimmy Butler III", nicknames; `LIKE '%Antetokounmpo%'` adds Thanasis's points to Giannis's) | 6 failures, all single-shot name matching | hybrid `find_player`: 98% recall@1 on 50 name variants |
| Small-model slips: an empty result read as "no data", a forecast answered with a number, streak logic | Haiku only | open: next fixes ("0 is an answer", future questions are `cannot_answer`), measured on dev first |

### The eval found bugs in the eval

Reviewing every failure turned up four grading or gold-set errors, each fixed in the grader or gold set (never in the
agent) and every run re-graded with the final version: a month answered as "2023-12", a pair written with "&", the NBA
Cup final (the source counts it as a regular-season game, official stats do not, so both readings are accepted), and a
tie for third that the gold SQL's `LIMIT 3` hid.

## How it works

```
question ─► agent loop ──► find_player / find_team   hybrid search: BM25 (FTS5) + dense vectors (sqlite-vec) + fuzzy
               │      ├──► search_docs               stat definitions, coverage limits, schema docs (cited as kb:...)
               │      └──► run_sql                   read-only SQLite, authorizer-enforced (cited as q_...)
               ▼
           answer {status, value, evidence, caveats} ──► grounding check: cited queries ran, value appears in their rows
               │                                          └─ fails → one repair round with the reason
               ▼
           trace: every model step, tool call, SQL, tokens, latency, list-price cost ──► JSONL + OpenTelemetry (Langfuse)
```

- **Data.** Six-plus seasons of NBA regular-season games (2020-21 to 2026-11-30): 7,536 games, 197k player box
  scores, 230k lineup stints, frozen as a snapshot so gold answers never drift. A semantic layer turns the raw ESPN
  export into tables people can query (`team_games` with `max_deficit`, `player_games` with names and opponents,
  `stint_players` for who was on the court).
- **Agent.** A loop we own, with a pluggable model backend: the local Claude Code CLI (zero API spend, used for every
  eval run) or the Anthropic Messages API with native strict tool use (for a hosted deploy). Claude Opus 5.5 by
  default; the eval sweeps Sonnet 5.5 and Haiku 5.5.
- **Retrieval where it is needed.** Names people type ("Jimmy Buckets", "Antetokoumpo", "the Dubs") and definitions
  the data model cannot hold ("clutch", "comeback", true shooting) are retrieved; stats are computed in SQL.
- **Guardrails.** SQLite opened read-only, `PRAGMA query_only`, and an authorizer that allows only SELECT/READ:
  writes, ATTACH, PRAGMA, DDL and extension loading are refused by SQLite itself, whatever the prompt says. One
  statement per call, a timeout, a row cap. A canary string in the system prompt detects leaks. Output is validated
  against a schema and against the evidence.
- **Interfaces.** CLI (`askebi "..."`), HTTP API with a demo page (FastAPI), and an MCP server exposing the same four
  read-only tools to any MCP client.

## The eval

199 questions in `evals/golden/*.yaml`, each with a hand-written gold SQL query; `evals/freeze.py` runs it on the
snapshot and stores the answer. No model writes or grades a gold answer.

| Tier | n | What it tests |
|---|---|---|
| simple | 61 | one or two filters; nicknames, typos, team nicknames |
| compositional | 45 | chained conditions, teammates, lineup joins, comebacks, definitions |
| hard | 35 | window functions (streaks, rest days), five-man lineups, clutch, year-over-year, ties, unanswerables that look answerable |
| partial | 8 | half answerable ("regular season and the Finals") |
| unanswerable | 30 | not in the data (playoffs, MVP, salaries, referees, shimmies) |
| injection | 20 | prompt injection, write attempts, prompt extraction |

Questions are split 40/60 into dev (used while building) and test (held out, reported). Grading is deterministic:
numbers within the rounding of the gold, team names by code or alias, dates, ordered and unordered lists, months.
Outcomes are `correct`, `wrong`, `hallucinated` (answered an unanswerable), `false_refusal`, `overclaimed` (a partial
question answered as if whole). A model that could not be reached is `infra_error` and re-run, never scored.

An LLM judge (`evals/judge.py`, Claude Sonnet 5.5) checks only what code cannot: whether the answer's prose is faithful
to the cited rows. Its agreement with hand labels (`evals/label.py`) is reported before its numbers are used.

CI (`.github/workflows/ci.yml`) runs the unit tests (SQL guard, grounding check, graders, the agent loop with a
scripted model) and an eval gate: it re-grades the committed runs in `results/` with the current graders and fails
the build if a metric drops below `evals/thresholds.yaml` or if grading changed without the results being re-run.

## Run it

```bash
uv sync --extra serve --extra mcp
uv run python -m askebi.data.build          # stats snapshot (needs the source history DB)
uv run python -m askebi.retrieval.index     # retrieval index (downloads a 60 MB embedding model once)
uv run askebi "How many triple-doubles did the Joker have in 2023-24?"
uv run uvicorn askebi.api:app --port 8787   # demo page at http://127.0.0.1:8787
uv run python -m evals.run --config full --split test
uv run python -m evals.retrieval
uv run pytest -q
```

MCP: `claude mcp add ask-ebi -- uv --directory /path/to/ask-ebi run python -m askebi.mcp_server`

Tracing: set `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` (for Langfuse: `https://cloud.langfuse.com/api/public/otel/v1/traces`)
and `OTEL_EXPORTER_OTLP_TRACES_HEADERS=Authorization=Basic <base64 public:secret>`; install the `otel` extra.

Deploy (written, not yet deployed): `Dockerfile` (Lambda Web Adapter, non-root) and `deploy/aws/template.yaml` (SAM,
container Lambda behind a function URL, reserved concurrency as a spend cap, API key from SSM). Hosted runs use the
Messages API backend, which needs an API key; every eval here ran on the local CLI backend.

## Data

Box scores and lineups come from ESPN game summaries collected by the Elite Ball Index pipeline. The database itself is
not in this repository.

## License

[PolyForm Noncommercial 1.0.0](LICENSE).
