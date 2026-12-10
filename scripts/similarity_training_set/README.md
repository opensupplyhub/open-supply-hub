# Similarity training set export

Turns the data team's labeled-pair CSV (`pairs_geo.csv`) into an enriched
copy (`pairs_geo_v1.csv`) that the facility matcher can be trained and
evaluated on. Each pair gains native-language names, geocode precision,
raw and alias names. One confirmed pair is added per facility merge,
because merges record duplicates the old matcher missed. See
[OSDEV-3971](https://opensupplyhub.atlassian.net/browse/OSDEV-3971).

The output is internal data. **Never commit it.** Both the script and
`run_export.sh` refuse an output folder inside a git checkout.

## What's here

| File | Purpose |
| --- | --- |
| `export_similarity_training_set.py` | The export. Standalone: Python 3.9+ and psycopg2, no Django. |
| `run_export.sh` | Runs the export in the Django container and copies the result out. Holds the database settings for runs against production. |
| `test_export_similarity_training_set.py` | Tests, run against the local development database. |
| `run_tests.sh` | Runs the tests in the Django container. |

Both shell scripts copy their files into a temporary folder in the
container, run there, and remove that folder when they finish, whether
they succeed or fail. They start the `django` service if it isn't
running. Run them from anywhere; they find the repository themselves.

## Running the export

```bash
scripts/similarity_training_set/run_export.sh ~/data/pairs_geo.csv ~/data
```

This writes `~/data/pairs_geo_v1.csv` and `~/data/pairs_geo_v1.README.md`.
The README records when and how the file was made, what every column
means, and the run's summary.

Options after the output folder are passed to the export:

| Option | Default | Meaning |
| --- | --- | --- |
| `--limit N` | none | Export at most N input rows and at most N merge rows. Use it for a trial run. |
| `--no-include-merges` | merges on | Leave out the merge pairs. |
| `--batch-size N` | 500 | Pairs or merges looked up per query. |
| `--sleep S` | 1 | Seconds to pause between batches. |
| `--statement-timeout MS` | 60000 | How long one batch query may run before the database cancels it. |

At the defaults, the ~41,000 pairs in `pairs_geo.csv` take about 82
batches, so a few minutes.

### Against production

By default the export uses the database the Django container is already
configured for. There are two ways to point it at another one.

**Fill in the settings at the top of `run_export.sh`:**

```bash
DB_CONNECTION="host=... port=5432 dbname=... sslmode=require"
DB_USER="..."
DB_PASSWORD="..."
```

`DB_CONNECTION` is a PostgreSQL connection string. Once it is set, the
container's own database settings are ignored. `DB_USER` and
`DB_PASSWORD` take precedence over everything else. `run_export.sh`
passes the three into the container as environment variables, by name
only, so the password never appears on a command line. The Python
script reads them from there, so you can also set them yourself when
running it without the wrapper.

> **Empty them again as soon as you're done, and never commit them
> filled in.** This repository is public. Check with `git diff` before
> you commit anything from this folder.

**Or set the standard PostgreSQL variables** in your shell, which keeps
the password out of the file. `run_export.sh` passes these on by name
too:

```bash
export PGHOST=... PGPORT=5432 PGDATABASE=... PGUSER=...
read -rs PGPASSWORD && export PGPASSWORD
scripts/similarity_training_set/run_export.sh ~/data/pairs_geo.csv ~/data --limit 200
```

`PGSSLMODE` is passed on as well. The settings at the top of
`run_export.sh` take precedence over these variables.

Either way, the host must be reachable **from inside the container**,
not just from your machine. Get the connection details and access from
the internal infrastructure docs; don't add them here.

Always do a `--limit 200` run first and check the fill rates in its
summary before you run the whole file.

### Load on the database

The export is built to run alongside production traffic:

- Every query runs in a **read-only** transaction, so it cannot write.
- Each batch is one query that uses only indexed lookups. Merges are
  paged through the alias table's primary key.
- The script **pauses** between batches (`--sleep`).
- A batch that runs past `--statement-timeout` is cancelled by the
  database rather than left running. If that happens, run again with a
  smaller `--batch-size`.

### If a run fails

Run the same command again. Nothing is resumable, and nothing needs
cleaning up. The CSV is written under a temporary name inside the
container and copied out only after the export finishes, so a failed run
never leaves a file that looks complete.

## What the export contains

The README written next to each export is the full reference. In short:

- **`source=moderation` rows**: one per input row whose `match_id` still
  exists, in input order, with the input columns unchanged. Rows whose
  `match_id` is gone are skipped and listed in the summary.
- **`source=merge` rows**: one per merge. The item side is the
  merged-away facility as it was just before the merge, read from its
  history. The facility side is the surviving facility now.
  `status=CONFIRMED`; `match_id` and `confidence` are empty.
- **Added columns**: `item_list_item_id`, `facility_id`, `merged_os_id`,
  `item_raw_name`, `fac_raw_name`, `fac_alias_names`,
  `item_native_names`, `fac_native_names`, `item_geo_precision`,
  `fac_geo_precision`, `fac_has_inexact_coordinates`. Name lists are JSON.
- **Geocode precision**: `CONTRIBUTOR` when the contributor supplied the
  coordinates. Otherwise the geocoder's `location_type`, with `_PARTIAL`
  added for a partial match, or `UNKNOWN` when neither is available.

Two rules to keep in mind when using the data:

1. **Values are current, not as labeled.** Everything the export adds is
   read as it is now. Names, matches and coordinates may have changed
   since the pair was labeled or merged.
2. **The facility side leaves out the item's own data.** A match copies
   the item's name and native names onto the facility, and a merge moves
   the merged facility's names across. Left in, the item side would
   appear on both sides of every confirmed pair, and a model would learn
   that overlap instead of real similarity. So `fac_alias_names` and
   `fac_native_names` exclude the pair's own list items. Native names
   that came from a claim can't be traced to a side and are kept.

## Tests

```bash
scripts/similarity_training_set/run_tests.sh
```

They run in the Django container against the local development
database. They create a throwaway schema with fixtures and drop it
afterwards. They check:

- every geocode-precision branch;
- native-name collection, in both of the forms it is stored in;
- that the item's own data is left off the facility side;
- merge pairing and merges with no history;
- skipped `match_id`s and `--limit`;
- the git-checkout guard;
- that the export's connection cannot write.

One test also plans both queries against the real tables, so a renamed or
removed column fails the tests instead of a production run. The tests
refuse to run while `PGHOST`, `DB_CONNECTION`, `DB_USER` or
`DB_PASSWORD` is set in their environment, so they can't touch a remote
database. `run_tests.sh` passes none of them on.

These tests are not part of the Django suite, so CI does not run them.
