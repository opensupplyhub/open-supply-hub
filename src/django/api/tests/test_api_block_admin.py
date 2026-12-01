from datetime import timedelta

from api.admin import admin_site
from api.models import ApiBlock, ApiLimit, Contributor, User
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

# Admin templates resolve static URLs through the manifest storage, which
# needs a collectstatic run the test suite does not do. Render them with
# the plain storage instead.
TEST_STORAGES = {
    **settings.STORAGES,
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}


@override_settings(STORAGES=TEST_STORAGES)
class ApiBlockAdminTest(TestCase):
    """Django admin treatment of API blocks (OSDEV-3368).

    A contributor with no ApiLimit is blocked by design -- deleting the
    limit is the documented way to switch API access off. The problem this
    covers is that the resulting block was not visible anywhere a moderator
    could reach, so there was no way to see why an account was blocked or
    to clear it.
    """

    def setUp(self):
        self.superuser = User.objects.create_superuser(
            email='super@example.com', password='example123'
        )
        self.client.force_login(self.superuser)

        self.user = User.objects.create(email='blocked@example.com')
        self.contributor = Contributor.objects.create(
            admin=self.user,
            name='blocked contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        self.api_block = ApiBlock.objects.create(
            contributor=self.contributor,
            until=timezone.now() + timedelta(days=30),
            active=True,
            limit=1,
            actual=1,
        )

    def test_api_block_is_registered_in_admin(self):
        self.assertIn(ApiBlock, admin_site._registry)

    def test_changelist_lists_the_block(self):
        response = self.client.get(
            reverse('admin:api_apiblock_changelist')
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'blocked contributor')

    def test_changelist_can_be_filtered_to_active_blocks(self):
        inactive_user = User.objects.create(email='cleared@example.com')
        inactive_contributor = Contributor.objects.create(
            admin=inactive_user,
            name='cleared contributor',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE,
        )
        ApiBlock.objects.create(
            contributor=inactive_contributor,
            until=timezone.now() + timedelta(days=30),
            active=False,
            limit=1,
            actual=1,
        )

        response = self.client.get(
            reverse('admin:api_apiblock_changelist'), {'active__exact': '1'}
        )

        self.assertContains(response, 'blocked contributor')
        self.assertNotContains(response, 'cleared contributor')

    def test_change_view_warns_that_clearing_active_alone_does_not_hold(self):
        response = self.client.get(
            reverse('admin:api_apiblock_change', args=[self.api_block.pk])
        )

        self.assertEqual(response.status_code, 200)
        # The hourly sweep re-blocks a contributor that still has no
        # ApiLimit, so the form has to say the limit comes first.
        self.assertContains(response, 'Add the API limit first')

    def test_change_view_warns_that_deleting_the_block_does_not_hold(self):
        response = self.client.get(
            reverse('admin:api_apiblock_change', args=[self.api_block.pk])
        )

        # Deleting is offered per-object and as a bulk action, but the
        # sweep creates a fresh block, so the warning has to cover it.
        self.assertContains(response, 'neither is deleting the block')

    def test_limit_override_fields_use_the_moderator_vocabulary(self):
        response = self.client.get(
            reverse('admin:api_apiblock_change', args=[self.api_block.pk])
        )

        self.assertContains(response, 'Override limit')
        self.assertContains(response, 'Override set by')
        self.assertContains(response, 'Reason for override')
        # The grace_* naming is an implementation detail of the columns.
        self.assertNotContains(response, 'set the grace_limit')

    def test_contributor_is_read_only_on_an_existing_block(self):
        model_admin = admin_site._registry[ApiBlock]

        self.assertIn(
            'contributor',
            model_admin.get_readonly_fields(None, obj=self.api_block),
        )
        self.assertNotIn(
            'contributor', model_admin.get_readonly_fields(None, obj=None)
        )

    def __post_change(self, **overrides):
        payload = {
            'until_0': self.api_block.until.strftime('%Y-%m-%d'),
            'until_1': self.api_block.until.strftime('%H:%M:%S'),
            'limit': self.api_block.limit,
            'actual': self.api_block.actual,
            'grace_limit': '',
            'grace_reason': '',
        }
        payload.update(overrides)
        return self.client.post(
            reverse('admin:api_apiblock_change', args=[self.api_block.pk]),
            payload,
        )

    def test_block_can_be_cleared_from_the_admin(self):
        # Omitting the active checkbox is how the admin unticks it.
        response = self.__post_change()

        self.assertEqual(response.status_code, 302)
        self.api_block.refresh_from_db()
        self.assertFalse(self.api_block.active)

    def test_saving_does_not_require_choosing_a_grace_user(self):
        # grace_created_by is null but not blank on the model, so an
        # editable field would make it required and block every save.
        response = self.__post_change(active='on')

        self.assertEqual(response.status_code, 302)
        self.api_block.refresh_from_db()
        self.assertTrue(self.api_block.active)
        self.assertIsNone(self.api_block.grace_created_by)

    def test_an_override_cannot_be_granted_from_the_admin(self):
        # An override lapses with the block, so it postpones a block
        # rather than resolving one. The admin shows it but does not
        # offer it; the dashboard still grants one.
        response = self.__post_change(
            active='on', grace_limit=500, grace_reason='Agreed on a call.'
        )

        self.assertEqual(response.status_code, 302)
        self.api_block.refresh_from_db()
        self.assertIsNone(self.api_block.grace_limit)
        self.assertIsNone(self.api_block.grace_created_by)

    def test_an_override_granted_elsewhere_survives_a_save(self):
        # Read-only means untouched, not cleared: a moderator unticking
        # active must not wipe the audit trail of an override the
        # dashboard recorded.
        self.api_block.grace_limit = 500
        self.api_block.grace_created_by = self.superuser
        self.api_block.grace_reason = 'Agreed on a call.'
        self.api_block.save()

        response = self.__post_change(active='on')

        self.assertEqual(response.status_code, 302)
        self.api_block.refresh_from_db()
        self.assertEqual(self.api_block.grace_limit, 500)
        self.assertEqual(self.api_block.grace_created_by, self.superuser)
        self.assertEqual(self.api_block.grace_reason, 'Agreed on a call.')

    def __change_page(self):
        return self.client.get(
            reverse('admin:api_apiblock_change', args=[self.api_block.pk])
        )

    def test_the_page_says_when_the_contributor_has_no_api_limit(self):
        # The absence of an ApiLimit is what causes the block: that
        # contributor takes the free path, which has no threshold and
        # blocks on the first successful call.
        response = self.__change_page()

        self.assertContains(response, 'first successful call')
        self.assertContains(response, reverse('admin:api_apilimit_add'))

    def test_the_page_links_an_api_limit_that_exists(self):
        api_limit = ApiLimit.objects.create(
            contributor=self.contributor,
            period_limit=0,
            renewal_period=ApiLimit.MONTHLY,
        )

        response = self.__change_page()

        self.assertContains(
            response,
            reverse('admin:api_apilimit_change', args=[api_limit.pk]),
        )
        # 0 reads as "no calls allowed" but actually means exempt.
        self.assertContains(response, '0 means exempt')
        self.assertNotContains(response, 'first successful call')

    def test_the_page_calls_out_a_blank_renewal_period(self):
        # check_contributor_api_limit tests the renewal period before
        # the limit, so a blank one takes the free path and blocks
        # however large the limit is.
        ApiLimit.objects.create(
            contributor=self.contributor,
            period_limit=10000,
            renewal_period='',
        )

        response = self.__change_page()

        self.assertContains(response, 'no renewal period')
