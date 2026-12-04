# Writing an adapter

An adapter reads one dataset format and yields canonical `Pair`s. The harness
only ever sees the canonical schema, so supporting a new export means adding
one module here. Nothing in `harness/` or `matchers/` changes.

If you control the export, the simplest option is to write it in the
canonical format and use the existing `canonical_csv` adapter.

## Steps

1. Add `adapters/my_export.py` with a function `read(path)` that yields
   `Pair`s (see `harness/schema.py`).
2. Register it in `adapters/__init__.py`:

   ```python
   ADAPTERS = {
       ...
       'my_export': my_export.read,
   }
   ```
3. Run with `--adapter my_export`.
4. Add a test that writes a small synthetic file in the source format and
   checks the mapping (see the tool's `tests/test_dataset.py`).
   Never commit real rows as fixtures.

Put the column mapping in the adapter's docstring, as `pairs_geo.py` does.

## The canonical schema

| Field | Required | Meaning |
|---|---|---|
| `pair_id` | yes | Unique per pair. |
| `label` | yes | `1` CONFIRMED (same facility), `0` REJECTED. Pending or unlabeled pairs do not belong in an evaluation dataset; drop them or fail. |
| `legacy_confidence` | see below | Production's Gazetteer confidence for the pair, in [0, 1]. None for merge rows (legacy never proposed the match). |
| `is_merge` | yes | True when the pair records two facilities that were merged. |
| `facility_id` | see below | The canonical side: `api_facility.id` (an OS ID). |
| `merged_facility_id` | merge rows | The facility merged into `facility_id`. |
| `facility_list_item_id` | no | The candidate side: `api_facilitylistitem.id`. |
| `item_name`, `item_address` | yes | The candidate's raw values. Do not clean them: matchers clean the way they need to. |
| `item_country` | yes | Upper-case ISO-2 code. Region slices use it. |
| `fac_name`, `fac_address` | yes | The facility's raw values. |
| `fac_country` | yes | Upper-case ISO-2 code. |
| `item_lat`, `item_lng`, `fac_lat`, `fac_lng` | no | Coordinates, when the source has them. |

The loader validates every pair (labels, country codes, confidence range,
unique IDs, merge-row consistency) and fails on the first problem.

## Facility IDs

The splits group pairs by facility, so a model is never tested on a facility
it trained on. Give every pair a `facility_id` whenever the source has one.

- **All pairs have one**: used as is.
- **None has one**: leave `facility_id` as None and the loader derives a key
  from the facility's name, address and country (case and spacing ignored).
  Two different facilities with identical values then share a group, which
  only makes the split stricter. The report says the key was derived.
- **Some have one**: the loader fails. Fill them all or none.
- **Merge rows** need real IDs for both facilities (`facility_id` and
  `merged_facility_id`); the loader fails without them.

## Legacy confidence

The legacy matcher scores each pair with its `legacy_confidence`, and the
legacy band slice is defined by it. Merge rows never have one. For every
other pair:

- **All have one**: legacy and the band slice use it.
- **None has one**: a normal case, since legacy is a nice-to-have. The run
  skips legacy and the band slice. The report says the confidence was
  absent.
- **Some have one**: the loader fails. Legacy would count the pairs without
  one as missed and look worse than it is. Fill them all or none.

## Worked example: `pairs_geo.py`

The `pairs_geo` export has one row per moderated match: `match_id`, `status`
(CONFIRMED/REJECTED), `confidence`, and the item's and facility's name,
address, country and coordinates. It has no facility IDs and no merge rows.

The adapter maps `match_id` to `pair_id`, `status` to `label`, `confidence`
to `legacy_confidence`, and the item and facility columns to their canonical
fields, using the raw name and address (the export's pre-cleaned columns are
ignored). It leaves `facility_id` empty, so the loader derives the key. An
unknown status fails the load.
