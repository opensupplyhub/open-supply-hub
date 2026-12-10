#!/usr/bin/env python3
"""Write an enriched copy of a labeled-pair CSV for the facility matcher.

Reads a labeled-pair CSV (pairs_geo.csv: one row per match_id), looks every
pair up in the Open Supply Hub database, and writes the same rows with
extra attributes: native-language names, geocode precision, raw and alias
names. With merges on (the default) it also adds one confirmed pair per
MERGE FacilityAlias.

Standalone: needs Python 3.9+ and psycopg2, not Django. The Django
container has both, and run_export.sh runs it there. See README.md.

It is meant to run by hand against production, so every query is
read-only, runs one bounded batch at a time under a statement timeout, and
the script pauses between batches. Nothing is resumable: if a run dies,
run it again. The output is written under a temporary name and moved into
place only when the run finishes.

Connection: the DB_CONNECTION, DB_USER and DB_PASSWORD environment
variables, where set (run_export.sh sets them). DB_CONNECTION is a
PostgreSQL connection string, e.g. 'host=... port=5432 dbname=...'; when
it is set, the container's own database settings are not used. Without
it, the POSTGRES_HOST, POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER and
POSTGRES_PASSWORD variables the Django container already has, each
overridden by its standard libpq variable (PGHOST, PGPORT, PGDATABASE,
PGUSER, PGPASSWORD) when that is set. DB_USER and DB_PASSWORD take
precedence over everything else.
"""
import argparse
import csv
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone

import psycopg2

# Environment variables that point the export at another database.
CONNECTION_OVERRIDES = ('DB_CONNECTION', 'DB_USER', 'DB_PASSWORD')

MODERATION = 'moderation'
MERGE = 'merge'

CONTRIBUTOR = 'CONTRIBUTOR'
UNKNOWN = 'UNKNOWN'
PARTIAL_SUFFIX = '_PARTIAL'

# Columns of the input labeled-pair CSV. Merge rows fill these from the
# database; moderation rows keep the input values unchanged.
PAIR_COLUMNS = (
    'match_id', 'status', 'confidence',
    'item_clean_name', 'item_name', 'item_clean_address', 'item_address',
    'item_country', 'item_lat', 'item_lng',
    'fac_name', 'fac_address', 'fac_country', 'fac_lat', 'fac_lng',
)

ENRICHED_COLUMNS = (
    'source', 'item_list_item_id', 'facility_id', 'merged_os_id',
    'item_raw_name', 'fac_raw_name', 'fac_alias_names',
    'item_native_names', 'fac_native_names',
    'item_geo_precision', 'fac_geo_precision',
    'fac_has_inexact_coordinates',
)

# Fields whose fill rate the summary reports, with the test for "filled".
FILL_RATE_FIELDS = (
    ('item_raw_name', lambda v: v != ''),
    ('fac_raw_name', lambda v: v != ''),
    ('fac_alias_names', lambda v: v != '[]'),
    ('item_native_names', lambda v: v != '[]'),
    ('fac_native_names', lambda v: v != '[]'),
    ('item_geo_precision', lambda v: v != UNKNOWN),
    ('fac_geo_precision', lambda v: v != UNKNOWN),
    ('fac_has_inexact_coordinates', lambda v: v == 'true'),
)

# libpq variable -> the Django container's variable for the same setting.
CONNECTION_ENV = (
    ('host', 'PGHOST', 'POSTGRES_HOST'),
    ('port', 'PGPORT', 'POSTGRES_PORT'),
    ('dbname', 'PGDATABASE', 'POSTGRES_DB'),
    ('user', 'PGUSER', 'POSTGRES_USER'),
    ('password', 'PGPASSWORD', 'POSTGRES_PASSWORD'),
)


class InputError(Exception):
    """The run cannot start. The message says why."""


def geo_precision(geocode_entry):
    """
    The precision of a location, from the fields of its list item's latest
    GEOCODE processing result that the export queries pull out.

    Contributor-supplied coordinates (the geocoder was skipped) are
    CONTRIBUTOR. Otherwise it is the first geocoder result's location_type,
    suffixed with _PARTIAL when that result was a partial match. Anything
    else, including a failed geocode or no geocode entry, is UNKNOWN.
    """
    if not geocode_entry:
        return UNKNOWN
    if geocode_entry.get('skipped_geocoder') is True:
        return CONTRIBUTOR
    location_type = geocode_entry.get('location_type')
    if not isinstance(location_type, str) or not location_type:
        return UNKNOWN
    if geocode_entry.get('partial_match') is True:
        return location_type + PARTIAL_SUFFIX
    return location_type


def is_inside_git_checkout(path):
    """
    Whether path is inside a git checkout. The output is internal data and
    must never land in the repository, where it could be committed.
    """
    current = os.path.dirname(os.path.realpath(path))
    while True:
        if os.path.exists(os.path.join(current, '.git')):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def readme_path_for(out_path):
    stem, _ = os.path.splitext(out_path)
    return stem + '.README.md'


def chunks(values, size):
    for start in range(0, len(values), size):
        yield values[start:start + size]


def connection_settings(environ=None):
    """Keyword arguments for psycopg2.connect(), from the environment."""
    environ = os.environ if environ is None else environ
    connection = environ.get('DB_CONNECTION', '')
    user = environ.get('DB_USER', '')
    password = environ.get('DB_PASSWORD', '')

    if connection:
        settings = {'dsn': connection}
    else:
        settings = _environment_settings(environ)
    # Explicit keywords take precedence over the connection string.
    if user:
        settings['user'] = user
    if password:
        settings['password'] = password
    return settings


def _environment_settings(environ):
    settings = {}
    for key, libpq_name, django_name in CONNECTION_ENV:
        # Leave the key out when the libpq variable is set: libpq reads it
        # itself, and an explicit keyword would override it.
        if not environ.get(libpq_name) and environ.get(django_name):
            settings[key] = environ[django_name]
    return settings


def connect():
    connection = psycopg2.connect(
        application_name='export_similarity_training_set',
        **connection_settings(),
    )
    # Every statement runs in a read-only transaction, so a mistake in the
    # SQL cannot write to the database.
    connection.set_session(readonly=True, autocommit=False)
    return connection


# --- SQL ---------------------------------------------------------------
#
# The fragments below are formatted into the batch queries. Braces that
# belong to Postgres JSON paths are doubled for str.format. Table names
# are unqualified, so the queries follow the connection's search_path.

# The fields of the latest GEOCODE entry in an item's processing_results
# that geo_precision() needs. Only these are fetched: the full entry
# carries the whole geocoder response.
_GEOCODE_ENTRY = """
    (SELECT jsonb_build_object(
                'skipped_geocoder', pr.e -> 'skipped_geocoder',
                'location_type',
                    pr.e #> '{{data,results,0,geometry,location_type}}',
                'partial_match', pr.e #> '{{data,results,0,partial_match}}')
       FROM jsonb_array_elements(
                CASE WHEN jsonb_typeof({item}.processing_results) = 'array'
                     THEN {item}.processing_results
                     ELSE '[]'::jsonb END
            ) WITH ORDINALITY AS pr(e, ord)
      WHERE pr.e ->> 'action' = 'geocode'
      ORDER BY pr.ord DESC
      LIMIT 1)
"""

# Distinct, sorted native-language names from api_extendedfield rows
# matching {where} (which may refer to the row as ef). List uploads store
# the name as a bare JSON string; other writers wrap it in raw_value.
_NATIVE_NAMES = """
    (SELECT COALESCE(jsonb_agg(DISTINCT n.name ORDER BY n.name), '[]'::jsonb)
       FROM (SELECT CASE jsonb_typeof(ef.value)
                        WHEN 'string' THEN ef.value #>> '{{}}'
                        ELSE ef.value ->> 'raw_value'
                    END AS name
               FROM api_extendedfield ef
              WHERE ef.field_name = 'native_language_name'
                AND {where}) n
      WHERE n.name IS NOT NULL AND n.name <> '')
"""

# Names of the facility's other confirmed matches, by the same rule as
# Facility.other_names() in the Django app, minus the list items
# {excluded} names (a predicate on an item id in ai.id).
_ALIAS_NAMES = """
    (SELECT COALESCE(jsonb_agg(DISTINCT ai.name ORDER BY ai.name),
                     '[]'::jsonb)
       FROM api_facilitymatch am
       JOIN api_facilitylistitem ai ON ai.id = am.facility_list_item_id
       JOIN api_source s ON s.id = ai.source_id
      WHERE am.facility_id = f.id
        AND am.is_active
        AND am.status IN ('AUTOMATIC', 'CONFIRMED', 'MERGED')
        AND s.is_active AND s.is_public
        AND ai.name <> '' AND ai.name <> f.name
        AND NOT COALESCE(({excluded}), false))
"""


def _fac_side(excluded):
    """
    The facility-side columns. ``excluded`` is a predicate, with {id} for a
    list item id, naming the items that belong to the other side of the
    pair. Their names and native names were moved onto the facility when
    they were matched or merged into it, so leaving them in would copy the
    item side of the pair onto the facility side.
    """
    return f"""
        {_ALIAS_NAMES.format(excluded=excluded.format(id='ai.id'))}
            AS fac_alias_names,
        {_NATIVE_NAMES.format(where=(
            'ef.facility_id = f.id AND NOT COALESCE(('
            + excluded.format(id='ef.facility_list_item_id')
            + '), false)'
        ))} AS fac_native_names,
        {_GEOCODE_ENTRY.format(item='cf')} AS fac_geocode,
        cf.name AS fac_raw_name,
        f.has_inexact_coordinates AS fac_has_inexact_coordinates
    """


MODERATION_SQL = f"""
    SELECT fm.id AS match_id,
           fli.id AS item_list_item_id,
           f.id AS facility_id,
           fli.name AS item_raw_name,
           {_NATIVE_NAMES.format(where='ef.facility_list_item_id = fli.id')}
               AS item_native_names,
           {_GEOCODE_ENTRY.format(item='fli')} AS item_geocode,
           {_fac_side('{id} = fli.id')}
      FROM api_facilitymatch fm
      JOIN api_facilitylistitem fli ON fli.id = fm.facility_list_item_id
      JOIN api_facility f ON f.id = fm.facility_id
      JOIN api_facilitylistitem cf ON cf.id = f.created_from_id
     WHERE fm.id = ANY(%s)
"""

# A merge moves every item of the merged-away facility onto the survivor
# and records the merged OS ID in the item's processing_results. Those
# items, and the merged facility's own created_from item, are the item
# side of the pair.
_MERGED_ITEM = """
    {id} = mcf.id OR {id} IN (
        SELECT x.id FROM api_facilitylistitem x
         WHERE x.facility_id = f.id
           AND x.processing_results @> jsonb_build_array(
                   jsonb_build_object('merged_os_id', a.os_id)))
"""

# The merged-away facility is read from its latest history record: the
# one the merge wrote when it deleted the facility, which holds the
# values it had just before the merge. Paged by alias primary key.
MERGE_SQL = f"""
    SELECT a.os_id AS merged_os_id,
           h.history_id IS NOT NULL AS has_history,
           mcf.id AS item_list_item_id,
           f.id AS facility_id,
           h.name AS item_name,
           h.address AS item_address,
           h.country_code AS item_country,
           ST_Y(h.location) AS item_lat,
           ST_X(h.location) AS item_lng,
           mcf.name AS item_raw_name,
           mcf.clean_name AS item_clean_name,
           mcf.clean_address AS item_clean_address,
           f.name AS fac_name,
           f.address AS fac_address,
           f.country_code AS fac_country,
           ST_Y(f.location) AS fac_lat,
           ST_X(f.location) AS fac_lng,
           {_NATIVE_NAMES.format(where='ef.facility_list_item_id = mcf.id')}
               AS item_native_names,
           {_GEOCODE_ENTRY.format(item='mcf')} AS item_geocode,
           {_fac_side(_MERGED_ITEM)}
      FROM api_facilityalias a
      JOIN api_facility f ON f.id = a.facility_id
      JOIN api_facilitylistitem cf ON cf.id = f.created_from_id
      LEFT JOIN LATERAL (
            SELECT hf.history_id, hf.name, hf.address, hf.country_code,
                   hf.location, hf.created_from_id
              FROM api_historicalfacility hf
             WHERE hf.id = a.os_id
             ORDER BY hf.history_date DESC, hf.history_id DESC
             LIMIT 1) h ON true
      LEFT JOIN api_facilitylistitem mcf ON mcf.id = h.created_from_id
     WHERE a.reason = 'MERGE'
       AND a.os_id > %s
     ORDER BY a.os_id
     LIMIT %s
"""


def fetch(connection, sql, params, statement_timeout_ms):
    """
    Run one batch query in its own transaction, which is read-only on a
    connection from connect(). The timeout cancels a slow batch rather
    than leaving it to compete with production queries.
    """
    with connection.cursor() as cursor:
        try:
            cursor.execute(
                'SET LOCAL statement_timeout = %s',
                [int(statement_timeout_ms)],
            )
            cursor.execute(sql, params)
            names = [column.name for column in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
        finally:
            connection.rollback()


def _json_list(value):
    return json.dumps(value or [], ensure_ascii=False)


def _text(value):
    return '' if value is None else str(value)


def _enriched(source, row, merged_os_id=''):
    return {
        'source': source,
        'item_list_item_id': _text(row['item_list_item_id']),
        'facility_id': _text(row['facility_id']),
        'merged_os_id': merged_os_id,
        'item_raw_name': _text(row['item_raw_name']),
        'fac_raw_name': _text(row['fac_raw_name']),
        'fac_alias_names': _json_list(row['fac_alias_names']),
        'item_native_names': _json_list(row['item_native_names']),
        'fac_native_names': _json_list(row['fac_native_names']),
        'item_geo_precision': geo_precision(row['item_geocode']),
        'fac_geo_precision': geo_precision(row['fac_geocode']),
        'fac_has_inexact_coordinates':
            'true' if row['fac_has_inexact_coordinates'] else 'false',
    }


def read_pairs(path, limit=None):
    """The input header and rows, keeping at most ``limit`` rows."""
    with open(path, newline='', encoding='utf-8') as pairs_file:
        reader = csv.DictReader(pairs_file)
        header = list(reader.fieldnames or [])
        missing = [c for c in PAIR_COLUMNS if c not in header]
        if missing:
            raise InputError(
                f'{path} is missing the column(s): {", ".join(missing)}.'
            )
        clashing = [c for c in ENRICHED_COLUMNS if c in header]
        if clashing:
            raise InputError(
                f'{path} already has the output column(s): '
                f'{", ".join(clashing)}.'
            )
        rows = []
        for line_number, row in enumerate(reader, start=2):
            if limit is not None and len(rows) >= limit:
                break
            try:
                row['match_id'] = str(int(row['match_id']))
            except (TypeError, ValueError):
                raise InputError(
                    f'{path} line {line_number}: match_id '
                    f'{row["match_id"]!r} is not an integer.'
                )
            rows.append(row)
    return header, rows


class Exporter:
    def __init__(self, connection, log, batch_size, sleep_seconds,
                 statement_timeout_ms):
        self.connection = connection
        self.log = log
        self.batch_size = batch_size
        self.sleep_seconds = sleep_seconds
        self.statement_timeout_ms = statement_timeout_ms
        self.missing_match_ids = []
        self.merges_without_history = []

    def _fetch(self, sql, params):
        return fetch(
            self.connection, sql, params, self.statement_timeout_ms
        )

    def _pause(self):
        if self.sleep_seconds > 0:
            time.sleep(self.sleep_seconds)

    def moderation_rows(self, pairs):
        """Input rows with the enriched columns, in input order."""
        match_ids = list(dict.fromkeys(int(p['match_id']) for p in pairs))
        found = {}
        done = 0
        for batch in chunks(match_ids, self.batch_size):
            for row in self._fetch(MODERATION_SQL, [batch]):
                found[row['match_id']] = _enriched(MODERATION, row)
            done += len(batch)
            self.log(f'moderation: {done}/{len(match_ids)} match ids')
            self._pause()

        missing = set()
        for pair in pairs:
            enriched = found.get(int(pair['match_id']))
            if enriched is None:
                missing.add(int(pair['match_id']))
                continue
            yield {**pair, **enriched}
        self.missing_match_ids = sorted(missing)

    def merge_rows(self, limit=None):
        """One confirmed pair per MERGE alias, in OS ID order."""
        last_os_id = ''
        produced = 0
        looked_up = 0
        while limit is None or produced < limit:
            batch = self._fetch(MERGE_SQL, [last_os_id, self.batch_size])
            if not batch:
                break
            for row in batch:
                if limit is not None and produced >= limit:
                    break
                if not row['has_history'] or row['item_list_item_id'] is None:
                    self.merges_without_history.append(row['merged_os_id'])
                    continue
                produced += 1
                yield {
                    'match_id': '',
                    'status': 'CONFIRMED',
                    'confidence': '',
                    **{
                        column: _text(row[column])
                        for column in PAIR_COLUMNS
                        if column in row
                    },
                    **_enriched(MERGE, row, row['merged_os_id']),
                }
            looked_up += len(batch)
            last_os_id = batch[-1]['merged_os_id']
            self.log(f'merge: {looked_up} aliases')
            if len(batch) < self.batch_size:
                break
            self._pause()


def summarize(rows):
    """Counts for the printed summary and the README sidecar."""
    return {
        'total': len(rows),
        'by_source': Counter(r['source'] for r in rows),
        'by_label': Counter((r['source'], r['status']) for r in rows),
        'by_country': Counter(r['item_country'] for r in rows),
        'fill': {
            name: sum(1 for r in rows if is_filled(r[name]))
            for name, is_filled in FILL_RATE_FIELDS
        },
        'precision': {
            side: Counter(r[f'{side}_geo_precision'] for r in rows)
            for side in ('item', 'fac')
        },
    }


def format_summary(summary, missing_match_ids, merges_without_history,
                   top_countries=20):
    total = summary['total']

    def pct(count):
        return f'{(100.0 * count / total):.1f}%' if total else 'n/a'

    lines = [f'Rows written: {total}', '', 'Rows by source:']
    for source, count in sorted(summary['by_source'].items()):
        lines.append(f'  {source}: {count}')
    lines += ['', 'Rows by source and label:']
    for (source, label), count in sorted(summary['by_label'].items()):
        lines.append(f'  {source} / {label}: {count}')
    lines += ['', f'Rows by item country (top {top_countries}):']
    countries = summary['by_country'].most_common()
    for country, count in countries[:top_countries]:
        lines.append(f'  {country or "(blank)"}: {count}')
    rest = sum(count for _, count in countries[top_countries:])
    if rest:
        lines.append(
            f'  {len(countries) - top_countries} other countries: {rest}'
        )
    lines += ['', 'Fill rates:']
    for name, count in summary['fill'].items():
        lines.append(f'  {name}: {count} ({pct(count)})')
    for side, counts in summary['precision'].items():
        lines += ['', f'{side}_geo_precision values:']
        for value, count in counts.most_common():
            lines.append(f'  {value}: {count} ({pct(count)})')
    lines += [
        '',
        f'Skipped input rows, match_id no longer in the database: '
        f'{len(missing_match_ids)} distinct match id(s)',
    ]
    if missing_match_ids:
        shown = ', '.join(str(m) for m in missing_match_ids[:20])
        more = len(missing_match_ids) - 20
        lines.append(f'  {shown}' + (f' and {more} more' if more > 0 else ''))
    lines.append(
        f'Skipped MERGE aliases with no facility history: '
        f'{len(merges_without_history)}'
    )
    return '\n'.join(lines)


README_TEMPLATE = """# {name}

Enriched labeled pairs for the facility matcher, written by
`export_similarity_training_set.py` on {generated_at} from
`{pairs_name}`{merges_note}.

This file is internal data. Do not commit it.

## Values are current, not as labeled

Every column the export adds, and every column of a `merge` row, is read
from the database **as it was when the export ran**, not as it was when
the pair was labeled or merged. Names, coordinates, matches and native
names may have changed since. Moderation rows keep the input file's own
columns unchanged.

## Rows

- `source=moderation`: one row per input row whose `match_id` still
  exists, in input order. Rows whose `match_id` no longer exists are
  skipped and counted in the summary below.
- `source=merge`: one row per `FacilityAlias` with reason `MERGE`. The
  item side is the merged-away facility, from its latest
  `api_historicalfacility` record (name, address, country, location) and
  its `created_from` list item (clean name and address, native names,
  geocode precision). The facility side is the surviving facility now.
  `status=CONFIRMED`, `match_id` and `confidence` are empty.

## Added columns

- `source`: `moderation` or `merge`.
- `item_list_item_id`: the item side's list item: the matched item, or
  the merged-away facility's `created_from` item.
- `facility_id`: the facility side's OS ID now. A match moved by a later
  merge points at the surviving facility.
- `merged_os_id`: `merge` rows only, the merged-away OS ID.
- `item_raw_name`: the name of the item side's list item as stored now.
- `fac_raw_name`: the name of the facility's `created_from` list item.
- `fac_alias_names`: JSON list of the names of the facility's active
  AUTOMATIC, CONFIRMED and MERGED matches from active public sources,
  other than the facility's own name (the rule of
  `Facility.other_names()`).
- `item_native_names`: JSON list of the `native_language_name` values of
  the item side's list item.
- `fac_native_names`: JSON list of the `native_language_name` values
  attached to the facility.
- `item_geo_precision`, `fac_geo_precision`: from the latest GEOCODE
  entry of the list item (the facility side uses its `created_from`
  item). `CONTRIBUTOR` if the geocoder was skipped; otherwise the first
  geocoder result's `location_type`, suffixed `_PARTIAL` for a partial
  match; otherwise `UNKNOWN`.
- `fac_has_inexact_coordinates`: `true` or `false`.

`fac_alias_names` and `fac_native_names` leave out the item side's own
list items: the matched item for a `moderation` row, and every item moved
over by the merge for a `merge` row. Those values were copied onto the
facility by the match or merge itself, so keeping them would put the
item side's names on both sides of the pair. Native names that came with
a claim, rather than a list item, cannot be traced to a side and are
kept.

## Summary

```
{summary}
```
"""


def write_readme(path, out_path, pairs_path, include_merges, summary_text):
    with open(path, 'w', encoding='utf-8') as readme:
        readme.write(README_TEMPLATE.format(
            name=os.path.basename(out_path),
            generated_at=datetime.now(timezone.utc).strftime(
                '%Y-%m-%d %H:%M UTC'
            ),
            pairs_name=os.path.basename(pairs_path),
            merges_note=(
                ', with MERGE positives' if include_merges
                else ', without MERGE positives'
            ),
            summary=summary_text,
        ))


def check_paths(pairs_path, out_path):
    """Every check that must pass before the first query or write."""
    if is_inside_git_checkout(out_path):
        raise InputError(
            f'--out {out_path} is inside a git checkout. The export is '
            'internal data and must be written outside the repository.'
        )
    if not os.path.isdir(os.path.dirname(out_path)):
        raise InputError(
            f'The folder for --out, {os.path.dirname(out_path)}, '
            'does not exist.'
        )
    if not os.path.isfile(pairs_path):
        raise InputError(f'--pairs {pairs_path} is not a file.')


def export(connection, pairs_path, out_path, include_merges=True,
           limit=None, batch_size=500, sleep_seconds=1.0,
           statement_timeout_ms=60000, log=print):
    """Write the enriched CSV and its README. Returns the summary text."""
    out_path = os.path.abspath(out_path)
    check_paths(pairs_path, out_path)
    header, pairs = read_pairs(pairs_path, limit)

    exporter = Exporter(
        connection, log, batch_size, sleep_seconds, statement_timeout_ms
    )

    # Written under a temporary name and moved into place at the end, so
    # a run that dies never leaves a file that looks complete.
    partial_path = out_path + '.partial'
    rows = []
    with open(partial_path, 'w', newline='', encoding='utf-8') as out:
        writer = csv.DictWriter(
            out, fieldnames=header + list(ENRICHED_COLUMNS), restval=''
        )
        writer.writeheader()
        sources = [exporter.moderation_rows(pairs)]
        if include_merges:
            sources.append(exporter.merge_rows(limit))
        for source in sources:
            for row in source:
                writer.writerow(row)
                rows.append({
                    column: row[column]
                    for column in ('source', 'status', 'item_country')
                    + ENRICHED_COLUMNS
                })
    os.replace(partial_path, out_path)

    summary_text = format_summary(
        summarize(rows),
        exporter.missing_match_ids,
        exporter.merges_without_history,
    )
    write_readme(
        readme_path_for(out_path), out_path, pairs_path, include_merges,
        summary_text,
    )
    return summary_text


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('must be at least 1')
    return number


def non_negative_float(value):
    number = float(value)
    if number < 0:
        raise argparse.ArgumentTypeError('must not be negative')
    return number


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description=(
            'Write an enriched copy of a labeled-pair CSV. Read-only; '
            'queries run in small batches with a pause between them. '
            'If a run fails, run it again.'
        ),
    )
    parser.add_argument(
        '--pairs', required=True,
        help='The labeled-pair CSV to enrich, e.g. pairs_geo.csv.',
    )
    parser.add_argument(
        '--out', required=True,
        help=(
            'Where to write the enriched CSV; must be outside any git '
            'checkout. A README is written beside it (<name>.README.md).'
        ),
    )
    parser.add_argument(
        '--include-merges', action=argparse.BooleanOptionalAction,
        default=True,
        help='Add one confirmed pair per MERGE alias (default: on).',
    )
    parser.add_argument(
        '--limit', type=positive_int, default=None,
        help=(
            'Export at most this many input rows, and at most this many '
            'merge rows. For trial runs.'
        ),
    )
    parser.add_argument(
        '--batch-size', type=positive_int, default=500,
        help='Pairs or aliases looked up per query (default: 500).',
    )
    parser.add_argument(
        '--sleep', type=non_negative_float, default=1.0,
        help='Seconds to pause between batches (default: 1).',
    )
    parser.add_argument(
        '--statement-timeout', type=positive_int, default=60000,
        help=(
            'Milliseconds a batch query may run before the database '
            'cancels it (default: 60000). On a timeout, run again with a '
            'smaller --batch-size.'
        ),
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    out_path = os.path.abspath(args.out)
    try:
        # Checked before connecting, so a bad path costs no database work.
        check_paths(args.pairs, out_path)
        read_pairs(args.pairs, limit=1)
    except InputError as error:
        print(f'error: {error}', file=sys.stderr)
        return 2

    connection = connect()
    try:
        summary_text = export(
            connection,
            args.pairs,
            out_path,
            include_merges=args.include_merges,
            limit=args.limit,
            batch_size=args.batch_size,
            sleep_seconds=args.sleep,
            statement_timeout_ms=args.statement_timeout,
            log=lambda message: print(message, flush=True),
        )
    finally:
        connection.close()

    print()
    print(summary_text)
    print()
    print(f'Wrote {out_path} and {readme_path_for(out_path)}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
