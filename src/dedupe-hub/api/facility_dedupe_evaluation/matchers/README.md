# Writing a matcher

A matcher is a model the harness can train and score. To evaluate a new
model, add a subpackage here and point `--matcher` at its class. Nothing in
`harness/` changes.

```
matchers/
  my_model/
    __init__.py
    matcher.py      # the class
    default.json    # its config (optional, but keep configs next to the code)
```

## The contract

The harness builds a **fresh instance for every seed**, so an instance only
ever sees one seed's data. It calls, in order:

```python
matcher = MyMatcher(config)        # config: the --matcher-config JSON, as a dict
matcher.set_seed(seed)             # optional; called if defined
matcher.fit(train, val)            # PairSets for this seed
matcher.thresholds()               # -> Thresholds(auto, candidate_floor)
matcher.score(test)                # -> numpy array, one P(match) per test pair
```

| Member | Rules |
|---|---|
| `name: str` | Shown in the report. |
| `feature_names: list[str]` | What the model looks at. Checked before any training: a name containing `confidence` fails the run. |
| `fit(train, val)` | Learn from `train`; use `val` for anything tuned, such as thresholds. Never look at test data: you are not given it. |
| `score(pairs)` | One float per pair, in the order of `pairs`. Higher means more likely the same facility. `NaN` means "no score" and is treated as a new facility. |
| `thresholds()` | `auto`: a score at or above it is auto-matched. `candidate_floor`: a score above it (and below `auto`) goes to review. |
| `set_seed(seed)` | Optional. Use it to seed any randomness, so reruns give identical reports. |

A `PairSet` iterates `Pair`s (see `harness/schema.py`: item and facility
name, address, country and coordinates) and has `labels` as a numpy array.
Clean text inside the matcher; adapters pass raw values through.

### Rules

- **Never use `legacy_confidence`.** It is the score being compared against.
  Only the legacy matcher reads it, and it is marked `reference_scorer =
  True` to say so. Do not set that flag on a model.
- **Derive thresholds from `val`**, not fixed numbers, unless the matcher
  describes a fixed production rule (as legacy does). Use
  `harness.matcher.derive_thresholds(scores, labels, policy)` with a policy
  in your config:

  ```json
  "thresholds": {
    "auto":      {"rule": "min_precision", "value": 0.95},
    "candidate": {"rule": "min_recall",    "value": 0.95}
  }
  ```

  `min_precision` picks the lowest threshold whose auto-matches reach that
  precision (the most recall at that precision); `min_recall` picks the
  highest threshold that still keeps that recall.
- **Make it repeatable.** Seed every source of randomness from `set_seed` and
  a `random_state` in the config. Libraries that use numpy's global
  generator need it seeded around the call (see the Gazetteer matchers).
- **Put everything that changes the model in the config.** The report prints
  a hash of it, so two runs with the same hash are the same model.

## Worked example: the Gazetteer matchers

[`gazetteer/matcher.py`](gazetteer/matcher.py) is the baseline: the
production model, built the way `gazetteer_train.py` builds it. dedupe's
Gazetteer compares cleaned country (Exact), name and address (String), and
its classifier is trained on the labeled pairs in `app/data/training.json`.
It never learns from the evaluation data, so it is the same model on every
seed. Its config, `baseline.json`, sets `"thresholds": "production"`, so it
also uses the production thresholds.

- `__init__` reads `fields` and `thresholds` from the config;
  `feature_names` are the field names.
- `fit` builds a `dedupe.Gazetteer`, turns the training pairs into field
  distances with `data_model.distances`, and fits the classifier on them.
  Blocking and indexing are skipped because the harness supplies the pairs.
  With a threshold policy instead of `"production"`, it then scores `val`
  and derives thresholds.
- `score` returns the classifier's P(match) for each pair; a pair with an
  empty field scores NaN, as production would never match it.
- What it learns from is two small methods, `training_pairs(train)` and
  `training_seed()`.

[`gazetteer_retrained/matcher.py`](gazetteer_retrained/matcher.py) is a
challenger that shows how to vary a model without copying it: it subclasses
the Gazetteer matcher and overrides only those two methods, so it trains on
each seed's train pairs (seeded per split) and derives its thresholds on val
(`retrained.json`). Run it as the candidate to see what the production design
gains from more training data, before any new attributes.

Two things the Gazetteer code handles that a new matcher may also meet:

- dedupe 1.9.4 declares the classifier on the class, so all Gazetteer
  instances would share one. The matcher gives each instance its own.
- rlr picks the classifier's regularization by cross-validation on a thread
  pool whose threads share one model, so a fold can be scored with another
  fold's weights and the choice varies from run to run. The matcher runs the
  same search serially (`select_alpha`), seeding numpy's global generator
  (from `random_state`, plus the split seed when retraining) and restoring
  it afterwards.

## Other matchers here

| Matcher | Use |
|---|---|
| `legacy/` | Production's decisions: legacy confidence and production thresholds. Run when the dataset has legacy confidence. |
| `gazetteer/` | The baseline: the production model and thresholds. The example above. |
| `gazetteer_retrained/` | Challenger: the production model retrained on each seed's data. |
| `precomputed/` | A model that cannot run in the harness (another language, an external service). Reads scores or decisions per `(seed, pair_id)` from a CSV; see its docstring. Reports mark it "not checked by harness", because the harness cannot see how it was trained or what it used. Prefer a real matcher. |

## Testing a matcher

Add a test in this tool's `tests/` folder, using the synthetic data in
`tests/fixtures.py` (see `tests/test_gazetteer.py`). At minimum: CONFIRMED pairs
score higher than REJECTED ones, the same seed gives the same scores, and
`feature_names` passes `harness.matcher.check_features`.
