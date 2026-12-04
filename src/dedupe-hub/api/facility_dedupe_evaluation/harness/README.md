# Running an evaluation

The harness is the fixed part of the tool. To evaluate a new model, write a
matcher ([../matchers/README.md](../matchers/README.md)); to read a new data
format, write an adapter ([../adapters/README.md](../adapters/README.md)).
Neither needs a change here.

## Command

Run inside the dedupe-hub container (it has dedupe and numpy). Copy the
dataset in rather than placing it in the repository:

```bash
docker compose cp /path/to/pairs.csv api-app:/tmp/pairs.csv
docker compose exec api-app python -m facility_dedupe_evaluation \
  --dataset /tmp/pairs.csv \
  --adapter pairs_geo \
  --matcher package.module:ClassName \
  --matcher-config /tmp/candidate.json
```

Without `--out`, each run writes to a new directory,
`facility-dedupe-evaluation-reports/<UTC timestamp>/`, next to the
repository. Inside the container the repository is not visible (only
`src/dedupe-hub/api` is mounted at `/usr/local/src`), so there the directory
is `/usr/local/facility-dedupe-evaluation-reports/<timestamp>/`. The command
prints the path; copy it out with
`docker compose cp api-app:/usr/local/facility-dedupe-evaluation-reports ..`
(run from the repository root, so it lands next to the repository).

| Option | Meaning |
|---|---|
| `--dataset` | The labeled pairs file. |
| `--adapter` | How to read it (`canonical_csv` by default; see `adapters/`). |
| `--matcher` | The candidate matcher, as `package.module:ClassName`. |
| `--matcher-config` | JSON passed to the candidate's constructor. |
| `--baseline`, `--baseline-config` | Override the baseline (default: the Gazetteer matcher with `matchers/gazetteer/baseline.json`, i.e. the production model and thresholds). |
| `--seeds` | Split seeds (default: three fixed seeds). |
| `--out` | Output directory. Must be outside the repository. Default: a new timestamped directory in `facility-dedupe-evaluation-reports/` next to the repository. |

The command prints the paths of the three files it writes.

## What happens

1. **Load.** The adapter turns each row into a canonical `Pair`
   (`schema.py`), and `dataset.py` resolves the facility key the splits group
   on:
   - every pair has a `facility_id`: use it;
   - some pairs have one and some don't: fail (one facility would end up in
     two groups);
   - none has one and there are merge rows: fail (a merge row needs real IDs
     for both facilities);
   - none has one and there are no merge rows: derive the key from the
     facility's name, address and country. The report says which was used.
2. **Split** (`splits.py`). For each seed, 70/15/15 train/val/test, grouped by
   facility (a merge row joins its two facilities into one group) and
   stratified by label and country. The same data and seed always give the
   same split.
3. **Fit and score** (`runner.py`). Every matcher is built once before
   anything is trained, so a bad spec or config fails the run at once. Then,
   for each seed and each of baseline and candidate, a fresh instance is fit
   on that seed's train and val pairs, derives its thresholds, and scores
   that seed's test pairs.
4. **Measure** (`metrics.py`, `slices.py`) every slice of the test pairs.
5. **Report** (`report.py`).

## Slices

| Slice | Pairs |
|---|---|
| `overall` | all test pairs |
| `region:XX` | one per item country in the whole dataset, largest first, so every seed has the same regions (a country with no test pairs in a seed is n/a there) |
| `merge_rows` | pairs where two facilities were merged |

## Metrics and outcomes

Decisions: a score at or above `auto` is auto-matched; a score above
`candidate_floor` (and below `auto`) goes to review; anything else, including
no score, becomes a new facility.

| Metric | Meaning | Label in `report.html` / `report.md` |
|---|---|---|
| `auto_precision` | share of auto-matches that are CONFIRMED | Correct share of auto-matches |
| `auto_recall` | share of CONFIRMED pairs auto-matched | True matches auto-matched |
| `candidate_recall` | share of CONFIRMED pairs auto-matched or sent to review | True matches caught |
| `mcc` | Matthews correlation of the auto-match decision | not shown; `report.json` only |
| `pr_auc` | average precision of the scores (n/a for decision-only matchers) | Score ranking quality |

`report.html` and `report.md` describe every metric in moderation terms
(correct and incorrect matches, duplicates) instead of precision and
recall. `report.json` and the
code use the metric names above.

Each pair gets exactly one moderation outcome, and the counts add up to the
slice size:

| Outcome | Pair |
|---|---|
| `correct_match` | CONFIRMED, auto-matched |
| `incorrect_match` | REJECTED, auto-matched |
| `needs_review` | sent to review (also split by label) |
| `correctly_new` | REJECTED, neither matched nor reviewed |
| `duplicate` | CONFIRMED, neither matched nor reviewed: a duplicate facility would be created |

A metric that is undefined for a slice (no CONFIRMED pairs, nothing
auto-matched, an empty slice) is `n/a`.

## Output

| File | Contents |
|---|---|
| `report.html` | The report as a standalone web page (no scripts, nothing loaded from elsewhere): dataset summary, matchers (spec, config hash, features), thresholds, how to read the results, and per slice a measures table and an outcomes table with one row per matcher and one column per measure or outcome. Every value is the mean ± sample standard deviation across seeds; a collapsed "Per seed" section under each table shows each seed's values. Regions are cards shown side by side; a "Choose regions" dropdown picks which ones, and the three largest start selected. |
| `report.md` | The same document in Markdown, with the per-seed sections shown in place. |
| `report.json` | The same numbers, machine-readable, plus a `summary` of means and spreads. Has no timestamp, so repeated runs on the same data and config produce identical files. |
| `config.json` | What reproduces the run: seeds, ratios, facility-key source, full matcher configs and SHA-256 hashes, thresholds derived per seed, and when it ran. |

Reports hold aggregate numbers only: no pair IDs, names or addresses.

Precision and outcome rates depend on the share of CONFIRMED pairs in the
dataset. If the dataset was sampled to balance labels, they are not
production rates; the report states the share.
