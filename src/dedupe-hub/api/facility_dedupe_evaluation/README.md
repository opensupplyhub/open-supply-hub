# Facility dedupe evaluation harness

An offline tool for deciding whether a new facility matching model is better
than the production model. It runs two matchers on the same labeled pairs:

- **baseline**: the production Gazetteer model (country, name, address),
  trained on production's own training file, with the production thresholds;
- **candidate**: the model you want to evaluate.

Each matcher is trained and tested on the same seeded splits, grouped by
facility and by item so no model is tested on a facility it trained on and
every item is judged on all of its candidates. The report breaks results down
overall, by region and for merge rows, in two sections, per seed and as mean
± spread across seeds:

- **Pair predictions**: each scored pair graded Automated Success, Human
  Moderated or Automated Mistake, with pair-level precision and recall;
- **Item outcomes**: one moderation outcome per item (correct match,
  incorrect match, multiple above threshold, needs review, correctly new,
  duplicate), as moderation sees it.

Nothing here runs in the matching service. It is a command-line tool, and its
reports contain aggregate numbers only.

## What do you want to do?

| I want to… | Read |
|---|---|
| Run an evaluation or read a report | [harness/README.md](harness/README.md) |
| Evaluate a new model | [matchers/README.md](matchers/README.md) |
| Evaluate on a new dataset or export | [adapters/README.md](adapters/README.md) |

## Layout

```
facility_dedupe_evaluation/
  harness/    fixed: splits, metrics, report, CLI. Does not change when
              a model or a dataset is added.
  matchers/   one subpackage per model (gazetteer, gazetteer_retrained,
              precomputed, …)
  adapters/   one module per dataset format (canonical_csv, pairs_geo, …)
  tests/      the tool's tests and synthetic fixtures (no real data)
```

Adding a model touches only `matchers/`; adding a dataset touches only
`adapters/`.

## Quick start

The harness runs in the dedupe-hub (`api-app`) container, which has dedupe
and numpy installed. From the repository root:

```bash
# 1. Start the container (builds the image the first time; also starts the
#    database and kafka it depends on). After a change to
#    src/dedupe-hub/api/requirements.txt, add --build.
docker compose up -d api-app

# 2. Copy the dataset in. Keep it out of the repository.
docker compose cp /path/to/pairs.csv api-app:/tmp/pairs.csv

# 3. Run the evaluation (the container starts in src/dedupe-hub/api). This
#    example's candidate is the retrained Gazetteer challenger.
docker compose exec api-app python -m facility_dedupe_evaluation \
  --dataset /tmp/pairs.csv --adapter pairs_geo \
  --matcher facility_dedupe_evaluation.matchers.gazetteer_retrained.matcher:GazetteerRetrainedMatcher \
  --matcher-config facility_dedupe_evaluation/matchers/gazetteer_retrained/retrained.json

# 4. Move the reports out, next to the repository. Removing the container's
#    copy keeps a report you delete later from coming back with the next run.
docker compose cp api-app:/usr/local/facility-dedupe-evaluation-reports ..
docker compose exec api-app rm -rf /usr/local/facility-dedupe-evaluation-reports /tmp/pairs.csv
```

Each run writes `report.html` (open it in a browser), `report.md`,
`report.json` and `config.json` to a new timestamped directory in
`facility-dedupe-evaluation-reports/` and prints the paths. Inside the
container that directory is `/usr/local/facility-dedupe-evaluation-reports/`,
because the repository itself is not mounted there; step 4 brings it out.
Use `--out` to choose another directory; it refuses a path inside the
repository.

To run the harness's tests:

```bash
docker compose exec api-app python -m unittest discover -s facility_dedupe_evaluation/tests -t .
```
