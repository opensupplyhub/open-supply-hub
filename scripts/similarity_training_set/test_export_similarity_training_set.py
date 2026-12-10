"""Tests for export_similarity_training_set.py.

Run with run_tests.sh in this directory, which runs them in the Django
container against the local development database. To run them by hand
somewhere with psycopg2 and that database's POSTGRES_* variables:

    python -m unittest test_export_similarity_training_set -v

The export queries run against a scratch schema holding only the columns
they read, filled with fixtures and dropped afterwards. One test also
plans both queries against the real tables, so a renamed or removed
column fails here rather than in production.

These are not part of the Django test suite, so CI does not run them.
"""
import csv
import json
import os
import shutil
import tempfile
import unittest

import psycopg2

import export_similarity_training_set as export

SCHEMA = f'similarity_training_set_test_{os.getpid()}'

# Only the columns the export reads, with the real tables' names and types.
SCHEMA_SQL = """
CREATE TABLE api_source (
    id serial PRIMARY KEY,
    is_active boolean NOT NULL,
    is_public boolean NOT NULL
);
CREATE TABLE api_facilitylistitem (
    id serial PRIMARY KEY,
    source_id integer NOT NULL,
    name varchar(300) NOT NULL,
    clean_name varchar(2000) NOT NULL,
    clean_address varchar(2000) NOT NULL,
    facility_id varchar(32),
    processing_results jsonb NOT NULL
);
CREATE TABLE api_facility (
    id varchar(32) PRIMARY KEY,
    name varchar(300) NOT NULL,
    address varchar(300) NOT NULL,
    country_code varchar(2) NOT NULL,
    location geometry(Point, 4326) NOT NULL,
    created_from_id integer NOT NULL,
    has_inexact_coordinates boolean NOT NULL
);
CREATE TABLE api_facilitymatch (
    id serial PRIMARY KEY,
    facility_list_item_id integer NOT NULL,
    facility_id varchar(32) NOT NULL,
    status varchar(9) NOT NULL,
    is_active boolean NOT NULL
);
CREATE TABLE api_extendedfield (
    id serial PRIMARY KEY,
    field_name varchar(200) NOT NULL,
    value jsonb NOT NULL,
    facility_id varchar(32),
    facility_list_item_id integer
);
CREATE TABLE api_facilityalias (
    os_id varchar(32) PRIMARY KEY,
    facility_id varchar(32),
    reason varchar(14) NOT NULL
);
CREATE TABLE api_historicalfacility (
    history_id serial PRIMARY KEY,
    id varchar(32) NOT NULL,
    name varchar(300) NOT NULL,
    address varchar(300) NOT NULL,
    country_code varchar(2) NOT NULL,
    location geometry(Point, 4326) NOT NULL,
    created_from_id integer NOT NULL,
    history_date timestamptz NOT NULL
);
"""


def geocoded(location_type, partial_match=False):
    result = {'geometry': {'location_type': location_type}}
    if partial_match:
        result['partial_match'] = True
    return {
        'action': 'geocode',
        'error': False,
        'skipped_geocoder': False,
        'data': {'status': 'OK', 'results': [result]},
    }


SKIPPED_GEOCODER = {
    'action': 'geocode', 'error': False, 'skipped_geocoder': True,
}
FAILED_GEOCODE = {
    'action': 'geocode', 'error': True, 'message': 'geocoder unavailable',
}


def admin_connection():
    # PGHOST and the DB_* variables are how the export is pointed at
    # another database. These tests write fixtures, so they only use the
    # container's own one.
    overrides = [
        name for name in ('PGHOST',) + export.CONNECTION_OVERRIDES
        if os.environ.get(name)
    ]
    if overrides:
        raise RuntimeError(
            f'{", ".join(overrides)} set. Unset them: the tests run '
            'against the local development database only.'
        )
    connection = psycopg2.connect(**export.connection_settings())
    connection.autocommit = True
    return connection


def setUpModule():
    with admin_connection() as connection, connection.cursor() as cursor:
        cursor.execute(f'CREATE SCHEMA {SCHEMA}')
        cursor.execute(f'SET search_path = {SCHEMA}, public')
        cursor.execute(SCHEMA_SQL)


def tearDownModule():
    connection = admin_connection()
    with connection.cursor() as cursor:
        cursor.execute(f'DROP SCHEMA IF EXISTS {SCHEMA} CASCADE')
    connection.close()


class GeoPrecisionTest(unittest.TestCase):
    def test_contributor_supplied_coordinates(self):
        self.assertEqual(
            export.CONTRIBUTOR,
            export.geo_precision({'skipped_geocoder': True}),
        )

    def test_location_type_of_the_first_result(self):
        self.assertEqual(
            'ROOFTOP',
            export.geo_precision({
                'skipped_geocoder': False, 'location_type': 'ROOFTOP',
            }),
        )

    def test_partial_match_is_suffixed(self):
        self.assertEqual(
            'APPROXIMATE_PARTIAL',
            export.geo_precision({
                'skipped_geocoder': False,
                'location_type': 'APPROXIMATE',
                'partial_match': True,
            }),
        )

    def test_unknown_without_a_location_type(self):
        self.assertEqual(export.UNKNOWN, export.geo_precision(None))
        self.assertEqual(export.UNKNOWN, export.geo_precision({}))
        self.assertEqual(
            export.UNKNOWN,
            export.geo_precision({
                'skipped_geocoder': False, 'location_type': None,
            }),
        )


class ConnectionSettingsTest(unittest.TestCase):
    def test_uses_the_django_container_variables(self):
        self.assertEqual(
            {'host': 'database', 'dbname': 'oshub'},
            export.connection_settings(
                {'POSTGRES_HOST': 'database', 'POSTGRES_DB': 'oshub'}
            ),
        )

    def test_filled_in_settings_replace_the_environment(self):
        self.assertEqual(
            {'dsn': 'host=elsewhere dbname=prod', 'user': 'reader',
             'password': 'secret'},
            export.connection_settings({
                'POSTGRES_HOST': 'database', 'POSTGRES_DB': 'oshub',
                'POSTGRES_USER': 'django',
                'DB_CONNECTION': 'host=elsewhere dbname=prod',
                'DB_USER': 'reader', 'DB_PASSWORD': 'secret',
            }),
        )

    def test_user_and_password_alone_keep_the_environment_host(self):
        self.assertEqual(
            {'host': 'database', 'user': 'reader', 'password': 'secret'},
            export.connection_settings({
                'POSTGRES_HOST': 'database', 'POSTGRES_USER': 'django',
                'DB_CONNECTION': '', 'DB_USER': 'reader',
                'DB_PASSWORD': 'secret',
            }),
        )

    def test_libpq_variables_take_precedence(self):
        # Left out, so libpq reads PGHOST itself.
        self.assertEqual(
            {'dbname': 'oshub'},
            export.connection_settings(
                {'POSTGRES_HOST': 'database', 'PGHOST': 'elsewhere',
                 'POSTGRES_DB': 'oshub'}
            ),
        )


class GitCheckoutGuardTest(unittest.TestCase):
    def test_a_path_in_a_git_checkout_is_refused(self):
        with tempfile.TemporaryDirectory() as checkout:
            os.mkdir(os.path.join(checkout, '.git'))
            nested = os.path.join(checkout, 'data', 'deeper')
            os.makedirs(nested)
            pairs = os.path.join(checkout, 'pairs.csv')
            open(pairs, 'w').close()
            with self.assertRaisesRegex(export.InputError, 'git checkout'):
                export.check_paths(pairs, os.path.join(nested, 'out.csv'))

    def test_a_temp_folder_is_allowed(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(
                export.is_inside_git_checkout(os.path.join(folder, 'x.csv'))
            )


class QueriesMatchTheRealTablesTest(unittest.TestCase):
    """Plan both queries against the Django tables, without running them."""

    def test_queries_plan_against_the_real_schema(self):
        connection = export.connect()
        try:
            with connection.cursor() as cursor:
                cursor.execute('EXPLAIN ' + export.MODERATION_SQL, [[0]])
                cursor.execute('EXPLAIN ' + export.MERGE_SQL, ['', 1])
        finally:
            connection.close()


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.admin = admin_connection()
        self.cursor = self.admin.cursor()
        self.cursor.execute(f'SET search_path = {SCHEMA}, public')
        self.cursor.execute(
            'TRUNCATE api_source, api_facilitylistitem, api_facility, '
            'api_facilitymatch, api_extendedfield, api_facilityalias, '
            'api_historicalfacility RESTART IDENTITY'
        )

        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.out_path = os.path.join(self.folder, 'pairs_geo_v1.csv')

        self.source = self.insert(
            'api_source', is_active=True, is_public=True
        )

        self.facility_item = self.item(
            'Created From Name', [geocoded('ROOFTOP', partial_match=True)]
        )
        self.facility = self.make_facility(
            'US0000000000001', 'Facility Name', self.facility_item,
            lng=-75.0, lat=40.0, inexact=True,
        )
        self.match(self.facility_item, self.facility, 'AUTOMATIC')
        self.native_name(self.facility_item, self.facility, 'Facility Native')

        # The labeled pair: an item confirmed onto the facility. Its
        # latest GEOCODE entry is the contributor-supplied one.
        self.confirmed_item = self.item(
            'Confirmed Item', [geocoded('ROOFTOP'), SKIPPED_GEOCODER]
        )
        self.confirmed_match = self.match(
            self.confirmed_item, self.facility, 'CONFIRMED'
        )
        # Wrapped like non-list writers store it.
        self.native_name(
            self.confirmed_item, self.facility, {'raw_value': 'Item Native'}
        )

        self.alias_item = self.item('Alias Name', [])
        self.match(self.alias_item, self.facility, 'AUTOMATIC')

        # A second labeled pair: a rejected item, never on the facility.
        self.rejected_item = self.item('Rejected Item', [FAILED_GEOCODE])
        self.rejected_match = self.match(
            self.rejected_item, self.facility, 'REJECTED',
            set_item_facility=False,
        )

    def tearDown(self):
        self.cursor.close()
        self.admin.close()

    # --- fixtures ------------------------------------------------------

    def insert(self, table, **values):
        columns = ', '.join(values)
        placeholders = ', '.join(['%s'] * len(values))
        self.cursor.execute(
            f'INSERT INTO {table} ({columns}) VALUES ({placeholders}) '
            f'RETURNING *',
            list(values.values()),
        )
        return self.cursor.fetchone()[0]

    def item(self, name, processing_results, facility_id=None):
        return self.insert(
            'api_facilitylistitem',
            source_id=self.source,
            name=name,
            clean_name=name.lower(),
            clean_address=f'{name} address'.lower(),
            facility_id=facility_id,
            processing_results=json.dumps(processing_results),
        )

    def make_facility(self, os_id, name, created_from, lng, lat,
                      inexact=False):
        self.cursor.execute(
            'INSERT INTO api_facility (id, name, address, country_code, '
            'location, created_from_id, has_inexact_coordinates) '
            'VALUES (%s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), '
            '4326), %s, %s)',
            [os_id, name, f'{name} Address', 'US', lng, lat, created_from,
             inexact],
        )
        return os_id

    def match(self, item, facility, status, set_item_facility=True):
        match_id = self.insert(
            'api_facilitymatch',
            facility_list_item_id=item,
            facility_id=facility,
            status=status,
            is_active=True,
        )
        if set_item_facility:
            self.cursor.execute(
                'UPDATE api_facilitylistitem SET facility_id = %s '
                'WHERE id = %s', [facility, item],
            )
        return match_id

    def native_name(self, item, facility, value):
        self.insert(
            'api_extendedfield',
            field_name='native_language_name',
            value=json.dumps(value),
            facility_id=facility,
            facility_list_item_id=item,
        )

    def merge(self, merged, target):
        """What the Django merge endpoint leaves behind."""
        self.cursor.execute(
            'INSERT INTO api_historicalfacility (id, name, address, '
            'country_code, location, created_from_id, history_date) '
            "SELECT id, name, address, country_code, location, "
            "created_from_id, now() FROM api_facility WHERE id = %s",
            [merged],
        )
        marker = json.dumps([{
            'action': 'merge_facility', 'merged_os_id': merged,
        }])
        self.cursor.execute(
            'UPDATE api_facilitylistitem '
            'SET facility_id = %s, processing_results = '
            'processing_results || %s::jsonb WHERE facility_id = %s',
            [target, marker, merged],
        )
        self.cursor.execute(
            "UPDATE api_facilitymatch SET facility_id = %s, status = "
            "CASE WHEN status IN ('PENDING', 'REJECTED') THEN status "
            "ELSE 'MERGED' END WHERE facility_id = %s",
            [target, merged],
        )
        self.cursor.execute(
            'UPDATE api_extendedfield SET facility_id = %s '
            'WHERE facility_id = %s', [target, merged],
        )
        self.insert(
            'api_facilityalias', os_id=merged, facility_id=target,
            reason='MERGE',
        )
        self.cursor.execute('DELETE FROM api_facility WHERE id = %s',
                            [merged])

    # --- running the export --------------------------------------------

    def write_pairs(self, match_ids):
        path = os.path.join(self.folder, 'pairs_geo.csv')
        with open(path, 'w', newline='') as pairs_file:
            writer = csv.DictWriter(pairs_file, fieldnames=export.PAIR_COLUMNS)
            writer.writeheader()
            for match_id in match_ids:
                writer.writerow(
                    {column: 'input' for column in export.PAIR_COLUMNS}
                    | {'match_id': match_id, 'status': 'LABEL'}
                )
        return path

    def run_export(self, match_ids, **options):
        connection = export.connect()
        with connection.cursor() as cursor:
            cursor.execute(f'SET search_path = {SCHEMA}, public')
        connection.commit()
        log = []
        try:
            summary = export.export(
                connection,
                self.write_pairs(match_ids),
                self.out_path,
                batch_size=1,
                sleep_seconds=0,
                log=log.append,
                **options,
            )
        finally:
            connection.close()
        with open(self.out_path, newline='') as out:
            return list(csv.DictReader(out)), summary

    # --- tests ---------------------------------------------------------

    def test_moderation_rows_carry_the_enriched_columns(self):
        rows, _ = self.run_export(
            [self.confirmed_match, self.rejected_match],
            include_merges=False,
        )

        self.assertEqual(2, len(rows))
        confirmed, rejected = rows

        # Input columns are kept as they were.
        self.assertEqual(str(self.confirmed_match), confirmed['match_id'])
        self.assertEqual('LABEL', confirmed['status'])
        self.assertEqual('input', confirmed['fac_name'])

        self.assertEqual('moderation', confirmed['source'])
        self.assertEqual(
            str(self.confirmed_item), confirmed['item_list_item_id']
        )
        self.assertEqual(self.facility, confirmed['facility_id'])
        self.assertEqual('', confirmed['merged_os_id'])
        self.assertEqual('Confirmed Item', confirmed['item_raw_name'])
        self.assertEqual('Created From Name', confirmed['fac_raw_name'])
        self.assertEqual(
            ['Item Native'], json.loads(confirmed['item_native_names'])
        )
        # The item's own name and native name are left off the facility
        # side, which they were copied onto by the match itself.
        self.assertEqual(
            ['Facility Native'], json.loads(confirmed['fac_native_names'])
        )
        self.assertEqual(
            ['Alias Name', 'Created From Name'],
            json.loads(confirmed['fac_alias_names']),
        )
        # The latest GEOCODE entry wins.
        self.assertEqual(export.CONTRIBUTOR, confirmed['item_geo_precision'])
        self.assertEqual('ROOFTOP_PARTIAL', confirmed['fac_geo_precision'])
        self.assertEqual('true', confirmed['fac_has_inexact_coordinates'])

        self.assertEqual('[]', rejected['item_native_names'])
        self.assertEqual(export.UNKNOWN, rejected['item_geo_precision'])
        self.assertEqual(
            ['Facility Native', 'Item Native'],
            json.loads(rejected['fac_native_names']),
        )
        self.assertEqual(
            ['Alias Name', 'Confirmed Item', 'Created From Name'],
            json.loads(rejected['fac_alias_names']),
        )

    def test_missing_match_ids_are_skipped_and_reported(self):
        missing_id = self.rejected_match + 1000
        rows, summary = self.run_export(
            [self.confirmed_match, missing_id], include_merges=False
        )

        self.assertEqual(
            [str(self.confirmed_match)], [r['match_id'] for r in rows]
        )
        self.assertIn('no longer in the database: 1', summary)
        self.assertIn(str(missing_id), summary)

    def test_merge_pairs_the_merged_facility_with_the_survivor(self):
        merged_item = self.item(
            'Merged Created From', [geocoded('GEOMETRIC_CENTER')]
        )
        merged = self.make_facility(
            'US0000000000002', 'Merged Facility Name', merged_item,
            lng=-74.0, lat=41.0,
        )
        self.match(merged_item, merged, 'AUTOMATIC')
        self.native_name(merged_item, merged, 'Merged Native')
        self.merge(merged, self.facility)

        # An alias with no facility history cannot be paired.
        self.insert(
            'api_facilityalias', os_id='ZZ0000000000000',
            facility_id=self.facility, reason='MERGE',
        )

        rows, summary = self.run_export([self.confirmed_match])

        merge_rows = [r for r in rows if r['source'] == 'merge']
        self.assertEqual(1, len(merge_rows))
        row = merge_rows[0]

        self.assertEqual('', row['match_id'])
        self.assertEqual('CONFIRMED', row['status'])
        self.assertEqual('', row['confidence'])
        self.assertEqual(merged, row['merged_os_id'])
        self.assertEqual(self.facility, row['facility_id'])
        self.assertEqual(str(merged_item), row['item_list_item_id'])

        self.assertEqual('Merged Facility Name', row['item_name'])
        self.assertEqual('Merged Facility Name Address', row['item_address'])
        self.assertEqual('US', row['item_country'])
        self.assertAlmostEqual(41.0, float(row['item_lat']))
        self.assertAlmostEqual(-74.0, float(row['item_lng']))
        self.assertEqual('merged created from', row['item_clean_name'])
        self.assertEqual('Merged Created From', row['item_raw_name'])
        self.assertEqual('Facility Name', row['fac_name'])
        self.assertAlmostEqual(40.0, float(row['fac_lat']))

        self.assertEqual(
            ['Merged Native'], json.loads(row['item_native_names'])
        )
        self.assertEqual('GEOMETRIC_CENTER', row['item_geo_precision'])
        # What the merge moved onto the survivor is left off its side.
        self.assertNotIn('Merged Native', json.loads(row['fac_native_names']))
        self.assertNotIn(
            'Merged Created From', json.loads(row['fac_alias_names'])
        )
        self.assertIn('Item Native', json.loads(row['fac_native_names']))

        self.assertIn(
            'Skipped MERGE aliases with no facility history: 1', summary
        )

    def test_limit_caps_moderation_and_merge_rows(self):
        for number in (2, 3):
            created_from = self.item(f'Merged {number}', [])
            merged = self.make_facility(
                f'US000000000000{number}', f'Merged {number}', created_from,
                lng=0, lat=0,
            )
            self.match(created_from, merged, 'AUTOMATIC')
            self.merge(merged, self.facility)

        rows, _ = self.run_export(
            [self.confirmed_match, self.rejected_match], limit=1,
        )
        self.assertEqual(
            [('moderation', str(self.confirmed_match)), ('merge', '')],
            [(r['source'], r['match_id']) for r in rows],
        )

    def test_the_export_cannot_write_to_the_database(self):
        connection = export.connect()
        try:
            with self.assertRaises(psycopg2.errors.ReadOnlySqlTransaction):
                export.fetch(
                    connection,
                    f'DELETE FROM {SCHEMA}.api_source RETURNING id', [], 1000,
                )
        finally:
            connection.close()

    def test_writes_a_readme_beside_the_output(self):
        self.run_export([self.confirmed_match], include_merges=False)

        readme = os.path.join(self.folder, 'pairs_geo_v1.README.md')
        with open(readme) as readme_file:
            text = readme_file.read()
        self.assertIn('as it was when the export ran', text)
        self.assertIn('Rows written: 1', text)
        self.assertFalse(os.path.exists(self.out_path + '.partial'))

    def test_refuses_input_without_the_pair_columns(self):
        path = os.path.join(self.folder, 'bad.csv')
        with open(path, 'w') as bad:
            bad.write('match_id,status\n1,CONFIRMED\n')

        connection = export.connect()
        try:
            with self.assertRaisesRegex(export.InputError, 'missing'):
                export.export(connection, path, self.out_path, log=print)
        finally:
            connection.close()
        self.assertFalse(os.path.exists(self.out_path))


if __name__ == '__main__':
    unittest.main()
