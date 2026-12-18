'''
Who sees an in-progress list, and who is meant not to.

IN_PROGRESS splits a question APPROVED used to answer alone, and the split
is only safe if every reader of "approved" was asked which half it meant.
Outside the moderator's own queue the answer is the same everywhere: the
rows an in-progress list released are on Open Supply Hub, so a contributor
or an API caller asking for approved lists means to be shown it. The queue
is the one place the difference is the point.

Each test here stands for one reader that equated APPROVED with published.
'''

from django.core.cache import caches
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APITestCase

from api.list_automation.report import build_report
from api.models import Contributor, FacilityList, Source, User
from api.serializers.facility.facility_list_query_params_serializer import (
    FacilityListQueryParamsSerializer,
)


class InProgressReaderTestBase:
    '''One contributor with an in-progress list and a pending one.'''

    def setUp(self):
        super().setUp()
        caches['view_cache'].clear()

        self.user = User.objects.create(email='reader@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='Reader Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.in_progress = self.list_named(
            'In Progress List', FacilityList.IN_PROGRESS
        )
        self.pending = self.list_named('Pending List', FacilityList.PENDING)

    def list_named(self, name, list_status):
        facility_list = FacilityList.objects.create(
            name=name,
            header='country,name,address',
            file_name=f'{list_status.lower()}.csv',
            status=list_status,
        )
        Source.objects.create(
            contributor=self.contributor,
            facility_list=facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
        )
        return facility_list


class ContributorFacingReadersTest(InProgressReaderTestBase, APITestCase):
    def setUp(self):
        super().setUp()
        # These endpoints are behind authentication; which lists they show
        # is the question here, not who may ask.
        viewer = User.objects.create(email='viewer@example.com')
        viewer.set_password('viewer-pass-12345')
        viewer.save()
        self.client.login(
            email='viewer@example.com', password='viewer-pass-12345'
        )

    def names_at(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.data
        results = (
            body['results'] if isinstance(body, dict) else body
        )
        # The two contributor endpoints answer with (id, name) pairs and
        # the profile page with objects; the question is the same either way.
        return [
            row['name'] if isinstance(row, dict) else row[1]
            for row in results
        ]

    def test_the_profile_page_shows_an_in_progress_list(self):
        names = self.names_at(
            f'/user-profile/{self.user.pk}/facility-lists/'
        )

        self.assertIn('In Progress List', names)
        self.assertNotIn('Pending List', names)

    def test_the_contributor_lists_api_shows_an_in_progress_list(self):
        names = self.names_at(
            f'/api/contributor-lists/?contributors={self.contributor.pk}'
        )

        self.assertIn('In Progress List', names)
        self.assertNotIn('Pending List', names)

    def test_the_ordered_contributor_lists_api_shows_it_too(self):
        names = self.names_at(
            f'/api/contributor-lists-sorted/'
            f'?contributors={self.contributor.pk}'
        )

        self.assertIn('In Progress List', names)
        self.assertNotIn('Pending List', names)


class ModeratorQueueReadersTest(InProgressReaderTestBase, TestCase):
    def test_the_dashboard_accepts_in_progress_as_a_filter(self):
        '''Its own value, not folded into APPROVED.'''
        serializer = FacilityListQueryParamsSerializer(
            data={'status': FacilityList.IN_PROGRESS}
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_the_automation_report_counts_an_in_progress_list(self):
        '''
        Counting APPROVED alone would miss every list automatic approval
        held a row back on, which is most of the ones it decided.
        '''
        self.in_progress.status_change_reason = (
            'Approved automatically: 1 row(s) are waiting for the '
            'contributor.'
        )
        self.in_progress.save(update_fields=['status_change_reason'])

        decisions = build_report().decisions

        self.assertEqual(decisions['approved_automatically'], 1)
        self.assertEqual(decisions['approved_by_a_moderator'], 0)
