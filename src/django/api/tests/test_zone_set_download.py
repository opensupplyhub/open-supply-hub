"""
Zone-set partner fields in the facility downloads (OSDEV-4070).

The download lists the columns of every active partner field that is
available in downloads, but filled them only from the contributed
`extended_fields` of the index row. A field fed by a zone set has no
such rows, so its columns were empty while the location page and the
v1 endpoint showed the values. These tests pin the download to the
page: same values, same contributor rule, same location filters, same
switch.
"""
import csv
import io
from unittest.mock import patch

from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from waffle.testutils import override_switch

from api.models import Contributor, User, ZoneSet
from api.models.facility.facility_index import FacilityIndex
from api.models.partner_field import PartnerField
from api.partner_fields.registry import ZONE_SETS_SWITCH
from api.serializers.facility.facility_download_serializer import (
    FacilityDownloadSerializer,
)
from api.serializers.facility.zone_set_download_helper import (
    ZoneSetDownloadHelper,
)
from api.services.masked_contributors import MaskedContributors
from api.tests.test_zone_set_provider import (
    EAST,
    OVERLAPPING_WEST,
    WEST,
    feature,
    make_facility,
    zone_pieces,
)

WARMING_SCHEMA = {
    'type': 'object',
    'required': ['days_above_32c', 'days_above_35c'],
    'properties': {
        'days_above_32c': {'type': 'string', 'title': 'Days above 32°C'},
        'days_above_35c': {'type': 'string', 'title': 'Days above 35°C'},
        'maps_link': {
            'type': 'string',
            'format': 'uri',
            'default': 'https://example.org/maps/',
        },
    },
}

WARMING_HEADERS = [
    'probable_futures_warming.days_above_32c',
    'probable_futures_warming.days_above_35c',
    'probable_futures_warming.maps_link',
]

# Sector the fixture facilities carry (see make_facility).
FACILITY_SECTOR = 'Apparel'


@override_switch(ZONE_SETS_SWITCH, active=True)
class ZoneSetDownloadTest(TestCase):
    """Download rows for facilities inside and outside a zone set."""

    def setUp(self):
        # The partner-field list cache outlives the test transaction;
        # clear it on both sides so neither this suite nor the next
        # sees the other's fields.
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create(email='warming@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Probable Futures',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.partner_field = PartnerField.objects.create(
            name='probable_futures_warming',
            type=PartnerField.OBJECT,
            label='Average days per year at global warming of:',
            source_by='<p>Probable Futures</p>',
            json_schema=WARMING_SCHEMA,
            available_in_data_downloads=True,
        )
        self.contributor.partner_fields.add(self.partner_field)
        self.zone_set = ZoneSet.objects.create(
            name='probable_futures_warming',
            partner_field=self.partner_field,
            value_property=None,
        )
        self.zone_set.replace_zones(zone_pieces(
            feature(WEST, {
                'days_above_32c': '236 | 246 | 260 | 274',
                'days_above_35c': '150 | 160 | 177 | 192',
            }),
            feature(EAST, {
                'days_above_32c': '10 | 12 | 15 | 19',
                'days_above_35c': '1 | 2 | 3 | 5',
            }),
            schema=WARMING_SCHEMA,
        ))
        self.inside_west = self._index(76.9, 28.6)
        self.inside_east = self._index(77.3, 28.6)
        self.outside = self._index(80.0, 20.0)

    def _index(self, lon, lat):
        facility = make_facility(self.contributor, lon, lat)
        return FacilityIndex.objects.get(id=facility.id)

    def _serializer(self, **kwargs):
        return FacilityDownloadSerializer(
            masked_contributors=MaskedContributors(), **kwargs
        )

    def _cells(self, serializer, facility, prefix='probable_futures_warming'):
        """The download cells of the field's columns, by header."""
        headers = serializer.get_headers()
        row = serializer.get_row(facility)
        self.assertEqual(len(headers), len(row))
        return {
            header: cell for header, cell in zip(headers, row)
            if header.startswith(prefix + '.') or header == prefix
        }

    # --- the bug ---------------------------------------------------

    def test_headers_list_the_schema_columns(self):
        headers = self._serializer().get_headers()
        for header in WARMING_HEADERS:
            self.assertIn(header, headers)

    def test_facility_inside_a_zone_gets_the_zone_values(self):
        """What the location page shows for this facility now reaches
        the download, with the schema default (the maps link) applied
        exactly as for a contributed object field."""
        cells = self._cells(self._serializer(), self.inside_west)
        self.assertEqual(cells, {
            'probable_futures_warming.days_above_32c':
                '236 | 246 | 260 | 274',
            'probable_futures_warming.days_above_35c':
                '150 | 160 | 177 | 192',
            'probable_futures_warming.maps_link':
                'https://example.org/maps/',
        })

    def test_each_facility_gets_its_own_zone(self):
        serializer = self._serializer()
        self.assertEqual(
            self._cells(serializer, self.inside_east)[
                'probable_futures_warming.days_above_32c'
            ],
            '10 | 12 | 15 | 19',
        )
        self.assertEqual(
            self._cells(serializer, self.inside_west)[
                'probable_futures_warming.days_above_32c'
            ],
            '236 | 246 | 260 | 274',
        )

    def test_overlapping_zones_resolve_to_the_first_feature(self):
        """A location covered by two zones of the set gets the value
        of the feature that comes first in the file, which is what the
        location page serves (ZoneSet.resolve_zone)."""
        self.zone_set.replace_zones(zone_pieces(
            feature(WEST, {
                'days_above_32c': '236 | 246 | 260 | 274',
                'days_above_35c': '150 | 160 | 177 | 192',
            }),
            feature(OVERLAPPING_WEST, {
                'days_above_32c': '999 | 999 | 999 | 999',
                'days_above_35c': '999 | 999 | 999 | 999',
            }),
            schema=WARMING_SCHEMA,
        ))
        inside_both = self._index(76.95, 28.65)
        cells = self._cells(self._serializer(), inside_both)
        self.assertEqual(
            cells['probable_futures_warming.days_above_32c'],
            '236 | 246 | 260 | 274',
        )

    def test_facility_outside_every_zone_gets_empty_cells(self):
        """Including the default-only column: a default must not make
        a facility with no data look like it has some."""
        cells = self._cells(self._serializer(), self.outside)
        self.assertEqual(
            cells, {header: '' for header in WARMING_HEADERS}
        )

    def test_a_contributed_value_and_a_zone_value_share_the_column(self):
        """A contributed entry for the same field (there is none in
        production, but the shapes allow it) joins with the zone's
        value the way two contributions do."""
        self.inside_west.extended_fields = [{
            'field_name': 'probable_futures_warming',
            'value': {'raw_values': {'days_above_32c': '1 | 1 | 1 | 1'}},
            'contributor': {'id': self.contributor.id},
        }]
        cells = self._cells(self._serializer(), self.inside_west)
        self.assertEqual(
            cells['probable_futures_warming.days_above_32c'],
            '1 | 1 | 1 | 1|236 | 246 | 260 | 274',
        )

    # --- the page's rules ------------------------------------------

    def test_switch_off_leaves_the_cells_empty(self):
        with override_switch(ZONE_SETS_SWITCH, active=False):
            cells = self._cells(self._serializer(), self.inside_west)
        self.assertEqual(
            cells, {header: '' for header in WARMING_HEADERS}
        )

    def test_inactive_zone_set_leaves_the_cells_empty(self):
        self.zone_set.active = False
        self.zone_set.save()
        cells = self._cells(self._serializer(), self.inside_west)
        self.assertEqual(
            cells, {header: '' for header in WARMING_HEADERS}
        )

    def test_field_nobody_holds_is_not_served(self):
        """The page hides a zone-set field no contributor holds; so
        does the download."""
        self.contributor.partner_fields.clear()
        cells = self._cells(self._serializer(), self.inside_west)
        self.assertEqual(
            cells, {header: '' for header in WARMING_HEADERS}
        )

    def test_field_not_available_in_downloads_has_no_columns(self):
        self.partner_field.available_in_data_downloads = False
        self.partner_field.save()
        cache.clear()
        headers = self._serializer().get_headers()
        for header in WARMING_HEADERS:
            self.assertNotIn(header, headers)

    def test_location_filters_apply(self):
        """A set with filters covers only the locations that match
        them, as on the page and in search."""
        self.zone_set.filters = {'sector': ['Mining']}
        self.zone_set.save()
        self.assertEqual(
            self._cells(self._serializer(), self.inside_west),
            {header: '' for header in WARMING_HEADERS},
        )

        self.zone_set.filters = {'sector': [FACILITY_SECTOR]}
        self.zone_set.save()
        self.assertEqual(
            self._cells(self._serializer(), self.inside_west)[
                'probable_futures_warming.days_above_32c'
            ],
            '236 | 246 | 260 | 274',
        )

    def test_string_field_zone_set_fills_its_single_column(self):
        string_field = PartnerField.objects.create(
            name='aqueduct_water_stress',
            type=PartnerField.STRING,
            label='Baseline water stress',
            available_in_data_downloads=True,
        )
        self.contributor.partner_fields.add(string_field)
        string_set = ZoneSet.objects.create(
            name='aqueduct_bws',
            partner_field=string_field,
            value_property='bws_label',
        )
        string_set.replace_zones(zone_pieces(
            feature(WEST, {'bws_label': 'Extremely High'}),
            feature(EAST, {'bws_label': 'Low'}),
        ))
        cache.clear()
        serializer = self._serializer()
        self.assertEqual(
            self._cells(serializer, self.inside_east, 'aqueduct_water_stress'),
            {'aqueduct_water_stress': 'Low'},
        )
        self.assertEqual(
            self._cells(serializer, self.outside, 'aqueduct_water_stress'),
            {'aqueduct_water_stress': ''},
        )

    def test_zone_with_no_usable_value_serves_nothing(self):
        """An object zone whose feature carried only blank optional
        values is "no data" on the page; the download must not turn
        it into a row holding just the schema default."""
        optional_schema = {
            'type': 'object',
            'properties': {
                'note': {'type': 'string'},
                'link': {'type': 'string', 'default': 'https://x.test/'},
            },
        }
        notes_field = PartnerField.objects.create(
            name='aqueduct_notes',
            type=PartnerField.OBJECT,
            label='Notes',
            json_schema=optional_schema,
            available_in_data_downloads=True,
        )
        self.contributor.partner_fields.add(notes_field)
        notes_set = ZoneSet.objects.create(
            name='aqueduct_notes',
            partner_field=notes_field,
            value_property=None,
        )
        notes_set.replace_zones(zone_pieces(
            feature(WEST, {'pfaf_id': 1, 'note': '  '}),
            feature(EAST, {'pfaf_id': 2, 'note': 'basin 2'}),
            schema=optional_schema,
        ))
        cache.clear()
        serializer = self._serializer()
        self.assertEqual(
            self._cells(serializer, self.inside_west, 'aqueduct_notes'),
            {'aqueduct_notes.note': '', 'aqueduct_notes.link': ''},
        )
        self.assertEqual(
            self._cells(serializer, self.inside_east, 'aqueduct_notes'),
            {
                'aqueduct_notes.note': 'basin 2',
                'aqueduct_notes.link': 'https://x.test/',
            },
        )

    # --- cost ------------------------------------------------------

    def _zone_queries(self, queries):
        return [q['sql'] for q in queries if 'api_zone' in q['sql']]

    def test_a_page_resolves_each_zone_set_in_one_query(self):
        """Prefetched, a page costs the zone-set lookup plus one
        covering-zone query per set (which returns the values too),
        however many rows it has; the rows then make no zone query at
        all."""
        serializer = self._serializer()
        page = [self.inside_west, self.inside_east, self.outside]

        with CaptureQueriesContext(connection) as queries:
            serializer.prefetch_zone_values(page)
        zone_queries = self._zone_queries(queries)
        self.assertEqual(len(zone_queries), 2, zone_queries)
        self.assertEqual(
            len([q for q in zone_queries if 'ST_Covers' in q]), 1,
            zone_queries,
        )

        with CaptureQueriesContext(connection) as queries:
            rows = [serializer.get_row(facility) for facility in page]
        self.assertEqual(self._zone_queries(queries), [])
        headers = serializer.get_headers()
        column = headers.index('probable_futures_warming.days_above_32c')
        self.assertEqual(
            [row[column] for row in rows],
            ['236 | 246 | 260 | 274', '10 | 12 | 15 | 19', ''],
        )

    def test_a_row_without_prefetch_resolves_itself(self):
        """A caller that builds one row at a time still gets the
        values, loading just that facility."""
        serializer = self._serializer()
        with CaptureQueriesContext(connection) as queries:
            cells = self._cells(serializer, self.inside_east)
        self.assertEqual(
            cells['probable_futures_warming.days_above_32c'],
            '10 | 12 | 15 | 19',
        )
        self.assertEqual(
            len([q for q in self._zone_queries(queries) if 'ST_Covers' in q]),
            1,
        )

    def test_prefetch_is_chunked(self):
        helper = ZoneSetDownloadHelper([self.partner_field])
        page = [self.inside_west, self.inside_east, self.outside]
        with patch.object(ZoneSetDownloadHelper, 'CHUNK_SIZE', 2):
            with CaptureQueriesContext(connection) as queries:
                helper.prefetch(page)
        self.assertEqual(
            len([q for q in self._zone_queries(queries) if 'ST_Covers' in q]),
            2,
        )
        self.assertEqual(
            helper.get_entries(self.inside_east),
            {'probable_futures_warming': [{
                'field_name': 'probable_futures_warming',
                'value': {'raw_values': {
                    'days_above_32c': '10 | 12 | 15 | 19',
                    'days_above_35c': '1 | 2 | 3 | 5',
                }},
            }]},
        )
        self.assertEqual(helper.get_entries(self.outside), {})

    def test_header_only_serializer_makes_no_zone_query(self):
        with CaptureQueriesContext(connection) as queries:
            self._serializer().get_headers()
        self.assertEqual(self._zone_queries(queries), [])

    # --- the bulk export -------------------------------------------

    def _export(self, facilities):
        """Run the export command's writer over `facilities` with a
        serializer built now (the command builds its own at import
        time, before this test's fields exist) and return the parsed
        CSV rows and the captured queries."""
        # Imported here: the module builds a serializer at import,
        # which queries the partner fields.
        from api.management.commands import export_csv

        buffer = io.StringIO()
        with patch.object(export_csv, 'serializer', self._serializer()):
            writer = export_csv.create_csv_writer(buffer)
            with CaptureQueriesContext(connection) as queries:
                export_csv.write_facilities(writer, facilities)
        rows = list(csv.reader(io.StringIO(buffer.getvalue(), newline='')))
        return rows, queries

    def test_export_command_writes_the_zone_values(self):
        rows, _ = self._export(
            [self.inside_west, self.inside_east, self.outside]
        )
        column = rows[0].index('probable_futures_warming.days_above_32c')
        self.assertEqual(
            [row[column] for row in rows[1:]],
            ['236 | 246 | 260 | 274', '10 | 12 | 15 | 19', ''],
        )

    def test_export_command_prefetches_each_batch(self):
        _, queries = self._export([self.inside_west, self.inside_east])
        self.assertEqual(
            len([q for q in self._zone_queries(queries) if 'ST_Covers' in q]),
            1,
        )

    def test_export_command_drops_the_previous_batch(self):
        """The command reuses one serializer for every batch, so the
        first batch's values must not be retained: a facility of the
        first batch sent again in the second is resolved again (a
        retained entry would be served from the cache, with no
        query), and the rows are still right."""
        from api.management.commands import export_csv

        buffer = io.StringIO()
        with patch.object(export_csv, 'serializer', self._serializer()):
            writer = export_csv.create_csv_writer(buffer)
            with CaptureQueriesContext(connection) as queries:
                export_csv.write_facilities(
                    writer, [self.inside_west, self.inside_east]
                )
                export_csv.write_facilities(writer, [self.inside_west])
        self.assertEqual(
            len([q for q in self._zone_queries(queries) if 'ST_Covers' in q]),
            2,
        )
        rows = list(csv.reader(io.StringIO(buffer.getvalue(), newline='')))
        column = rows[0].index('probable_futures_warming.days_above_32c')
        self.assertEqual(
            [row[column] for row in rows[1:]],
            ['236 | 246 | 260 | 274', '10 | 12 | 15 | 19',
             '236 | 246 | 260 | 274'],
        )


@override_switch(ZONE_SETS_SWITCH, active=True)
class ZoneSetDownloadWithoutZoneSetsTest(TestCase):
    """A download with no zone-set field behaves as before, even with
    the switch on: the serializer may look the zone sets up once, but
    no row makes a covering-zone query."""

    fixtures = ['facilities_index']

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_no_zone_set_means_no_covering_query(self):
        serializer = FacilityDownloadSerializer(
            masked_contributors=MaskedContributors()
        )
        facility = FacilityIndex.objects.get(id='1')
        facility.location = Point(0, 0, srid=4326)
        with CaptureQueriesContext(connection) as queries:
            serializer.get_row(facility)
        self.assertEqual(
            [q['sql'] for q in queries if 'ST_Covers' in q['sql']], []
        )
