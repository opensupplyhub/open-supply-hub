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
| `is_merge` | yes | True when the pair records two facilities that were merged. |
| `facility_id` | see below | The canonical side: `api_facility.id` (an OS ID). |
| `merged_facility_id` | merge rows | The facility merged into `facility_id`. |
| `facility_list_item_id` | no | The candidate side: `api_facilitylistitem.id`. Groups an item's candidate pairs; see below. |
| `item_name`, `item_address` | yes | The candidate's raw values. Do not clean them: matchers clean the way they need to. |
| `item_country` | yes | Upper-case ISO-2 code. Region slices use it. |
| `fac_name`, `fac_address` | yes | The facility's raw values. |
| `fac_country` | yes | Upper-case ISO-2 code. |
| `item_lat`, `item_lng`, `fac_lat`, `fac_lng` | no | Coordinates, when the source has them. |

The loader validates every pair (labels, country codes, unique IDs,
merge-row consistency) and fails on the first problem.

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

## Item IDs

Outcomes are judged per item, on all of its candidate pairs together, and the
splits keep an item's pairs in one partition. Nothing new is required of an
adapter for this: the loader sets each pair's `item_key` (an adapter never
does).

- **All pairs have a `facility_list_item_id`**: used as is.
- **None has one**: the loader derives a key from the item's name, address
  and country (case and spacing ignored), so pairs with identical item values
  are one item. The report says the key was derived.
- **Some have one**: the loader fails. Fill them all or none.

## Worked example: `pairs_geo.py`

The `pairs_geo` export has one row per moderated match: `match_id`, `status`
(CONFIRMED/REJECTED), `confidence`, and the item's and facility's name,
address, country and coordinates. It has no facility IDs and no merge rows.

The adapter maps `match_id` to `pair_id`, `status` to `label`, and the item
and facility columns to their canonical fields, using the raw name and
address. It ignores the export's pre-cleaned columns and its `confidence`
(the score production gave the pair, which the harness cannot reproduce). It leaves `facility_id` and `facility_list_item_id` empty, so the loader
derives both keys. An
unknown status fails the load.
