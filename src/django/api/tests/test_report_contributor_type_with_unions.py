from datetime import datetime, timezone

from api.models import (
    Contributor,
    Facility,
    FacilityList,
    FacilityListItem,
    FacilityMatch,
    Source,
    User,
)
from api.reports import run_report
from django.contrib.gis.geos import Point
from django.test import TestCase

NEW_REPORT = 'contributor_type_by_percent_with_unions'
OLD_REPORT = 'contributor_type_by_percent'

# Back-dated so the contributors land in one past month.
CREATED_AT = datetime(2024, 1, 15, tzinfo=timezone.utc)


class ContributorTypeWithUnionsReportTest(TestCase):
    """The contributor type report with a Union column (OSDEV-3889).

    The report counts contributors that have at least one match that is not
    rejected or pending. It leaves out contributors whose admin has an
    openapparel.org or opensupplyhub.org email, except Unions, which are
    counted even with an opensupplyhub.org admin. The original report is
    left as it was, so it must still leave staff Unions out.
    """

    def setUp(self):
        """Create six contributors, each with one facility match, so every
        rule of the report has a row that proves it."""
        self.next_row_index = 0
        # Counted by the new report.
        self._create_contributor(
            'union-staff@opensupplyhub.org',
            Contributor.UNION_CONTRIB_TYPE,
        )
        self._create_contributor(
            'union-outside@example.com',
            Contributor.UNION_CONTRIB_TYPE,
        )
        self._create_contributor(
            'other-outside@example.com',
            Contributor.OTHER_CONTRIB_TYPE,
        )
        # Left out by both reports.
        self._create_contributor(
            'other-staff@opensupplyhub.org',
            Contributor.OTHER_CONTRIB_TYPE,
        )
        self._create_contributor(
            'union-legacy@openapparel.org',
            Contributor.UNION_CONTRIB_TYPE,
        )
        self._create_contributor(
            'union-rejected@example.com',
            Contributor.UNION_CONTRIB_TYPE,
            match_status=FacilityMatch.REJECTED,
        )

    def _create_contributor(
        self,
        email,
        contrib_type,
        match_status=FacilityMatch.CONFIRMED,
    ):
        """Create a contributor administered by `email`, with one list
        source, one list item, one facility and one match, all back-dated
        to the same month."""
        self.next_row_index += 1
        user = User.objects.create(email=email)
        contributor = Contributor.objects.create(
            admin=user,
            name='Contributor {}'.format(self.next_row_index),
            contrib_type=contrib_type,
        )
        facility_list = FacilityList.objects.create(
            header='header',
            file_name='file{}'.format(self.next_row_index),
            name='List {}'.format(self.next_row_index),
        )
        source = Source.objects.create(
            facility_list=facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            create=True,
            contributor=contributor,
        )
        item = FacilityListItem.objects.create(
            name='Item {}'.format(self.next_row_index),
            address='Address',
            country_code='US',
            sector=['Apparel'],
            row_index=self.next_row_index,
            geocoded_point=Point(0, 0),
            status=FacilityListItem.CONFIRMED_MATCH,
            source=source,
        )
        facility = Facility.objects.create(
            name='Facility {}'.format(self.next_row_index),
            address='Address',
            country_code='US',
            location=Point(0, 0),
            created_from=item,
        )
        match = FacilityMatch.objects.create(
            status=match_status,
            facility=facility,
            facility_list_item=item,
            confidence=0.9,
            results={},
        )
        item.facility = facility
        item.save()
        Source.objects.filter(pk=source.pk).update(created_at=CREATED_AT)
        FacilityMatch.objects.filter(pk=match.pk).update(
            created_at=CREATED_AT
        )

    @staticmethod
    def _latest_row(name):
        """Run the report and return its newest month as a dict keyed by
        column name."""
        report = run_report(name)
        return dict(zip(report['columns'], report['rows'][0]))

    def test_union_column_sits_before_other(self):
        """The Union column is there, between the last named type and
        Other, as in the ticket."""
        columns = run_report(NEW_REPORT)['columns']

        self.assertIn('Union', columns)
        self.assertEqual(
            columns.index('Union') + 1, columns.index('Other')
        )
        self.assertEqual(
            columns[columns.index('Union') - 1],
            'Academic / Researcher / Journalist / Student',
        )

    def test_counts_unions_and_leaves_out_other_staff(self):
        """Three of the six contributors count: the Union with a staff
        email, the Union outside the organization and the ordinary Other.
        The staff Other, the openapparel.org Union and the Union with only
        a rejected match do not."""
        row = self._latest_row(NEW_REPORT)

        self.assertEqual(int(row['total_contributors']), 3)
        self.assertEqual(row['Union'], '66.67%')
        self.assertEqual(row['Other'], '33.33%')

    def test_original_report_still_leaves_staff_unions_out(self):
        """The original report is unchanged: it has no Union column and
        drops the staff Union, so it counts two contributors. The Union
        outside the organization is still in its total, with no column of
        its own, so Other is 50% and the columns add up to less than 100%.
        """
        report = run_report(OLD_REPORT)
        row = dict(zip(report['columns'], report['rows'][0]))

        self.assertNotIn('Union', report['columns'])
        self.assertEqual(int(row['total_contributors']), 2)
        self.assertEqual(row['Other'], '50.00%')
