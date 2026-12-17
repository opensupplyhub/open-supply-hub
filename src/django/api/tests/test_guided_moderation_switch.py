from django.urls import reverse
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from api.list_automation.feature import SWITCH as GUIDED_MODERATION_SWITCH
from api.models import Contributor, FacilityList, Source, User

# Every endpoint guided moderation adds, as (url name, method). The point
# of the switch is that none of them exists while it is off, so the list
# has to be exhaustive: a new endpoint that is not here is a hole in the
# gate that no test would notice.
GATED = (
    ('facility-list-guided-moderation', 'get'),
    ('facility-list-guided-moderation-add-tag', 'post'),
    ('facility-list-guided-moderation-remove-tag', 'post'),
    ('facility-list-guided-moderation-feedback-email', 'get'),
    ('facility-list-guided-moderation-approve', 'post'),
    ('facility-list-guided-moderation-reject', 'post'),
    ('facility-list-list-automation-handoff', 'post'),
    ('facility-list-row-review-queue', 'get'),
    ('facility-list-keep-row-waiting', 'post'),
    ('facility-list-held-rows', 'get'),
    ('facility-list-request-row-review', 'post'),
)


class GuidedModerationSwitchTest(APITestCase):
    """
    The feature ships behind `enable_guided_moderation`, off by default.

    While it is off every endpoint under it answers 404 rather than 403,
    so that a feature nobody has turned on is not discoverable by the
    shape of its refusals. These tests sign in as a superuser, who would
    otherwise be allowed everywhere, so a 404 here can only come from the
    switch.
    """

    def setUp(self):
        self.password = 'superuser'
        self.superuser = User.objects.create_superuser(
            'switch-superuser@example.com', self.password
        )
        self.facility_list = FacilityList.objects.create(
            header='country,name,address',
            file_name='list.csv',
            name='Switched Off List',
        )
        contributor_user = User.objects.create(
            email='switch-contributor@example.com'
        )
        contributor = Contributor.objects.create(
            admin=contributor_user,
            name='Switch Contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        Source.objects.create(
            facility_list=self.facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=contributor,
        )
        self.client.login(
            email=self.superuser.email, password=self.password
        )

    def call(self, name, method):
        url = reverse(name, args=[self.facility_list.pk])
        return getattr(self.client, method)(url, {}, format='json')

    def test_every_endpoint_is_absent_while_the_switch_is_off(self):
        for name, method in GATED:
            with self.subTest(endpoint=name):
                self.assertEqual(self.call(name, method).status_code, 404)

    def test_the_report_is_absent_while_the_switch_is_off(self):
        # The report is the one endpoint that is not per-list.
        response = self.client.get(reverse('list-automation-report'))

        self.assertEqual(response.status_code, 404)

    @override_switch(GUIDED_MODERATION_SWITCH, active=True)
    def test_turning_the_switch_on_makes_them_reachable(self):
        # Without this the test above would pass just as well against an
        # endpoint that is broken, or misspelled in GATED, or that 404s
        # for a reason of its own. Nothing here asserts a 200: the bodies
        # are empty, so a 400 is the honest answer for most of them. What
        # matters is that the answer stops being the gate's 404.
        for name, method in GATED:
            with self.subTest(endpoint=name):
                self.assertNotEqual(
                    self.call(name, method).status_code, 404
                )
