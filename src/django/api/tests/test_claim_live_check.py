import json
from datetime import timedelta
from unittest.mock import patch

from botocore.exceptions import ConnectionClosedError, ReadTimeoutError
from rest_framework import status
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from django.contrib.gis.geos import Point
from django.core import mail
from django.db import connection
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from api.constants import (
    FacilityClaimLiveCheckStatuses,
    FacilityClaimReviewNoteTypes,
    FacilityClaimStatuses,
)
from api.models import (
    Contributor,
    Facility,
    FacilityClaim,
    FacilityClaimAttachments,
    FacilityClaimLiveCheck,
    FacilityClaimReviewNote,
    FacilityList,
    FacilityListItem,
    FacilityMatch,
    Source,
    User,
)
from api.services import claim_live_check_service, claim_live_review_trigger
from api.services.claim_live_check_fixes import (
    CHECK_ADDRESS,
    CHECK_AFFILIATION,
    CHECK_DOCUMENTS,
    CHECK_MANAGER,
    CHECK_NAME,
    FIX_COMPANY_ADDRESS_DOCUMENT,
    FIX_COMPANY_NAME_DOCUMENT,
    FIX_NAME_AND_COMPANY_DOCUMENT,
    FIX_UNREADABLE_DOCUMENT,
    FIX_UPLOAD_DOCUMENT,
    FIX_TEXTS,
    FIXES,
    failed_checks,
    fixes_for_review,
    is_free_mail,
)
from api.services.claim_live_check_service import (
    CLAIM_LIVE_CHECK_SWITCH,
    LATE_RESULT_WINDOW,
    LIVE_CHECK_STATUS_MARKER,
    MAX_LIVE_CHECK_ATTEMPTS,
    LIVE_CHECK_TIMEOUT_SECONDS,
    MAX_LIVE_CHECKS_PER_CLAIM,
    STUB_DELAY_SECONDS,
    read_live_check_status,
)
from api.services.claim_live_review_trigger import trigger_live_review
from api.services.facility_claim_status_service import (
    AUTOMATED_REVIEW_MARKER,
)

BOT_EMAIL = 'claims.pipeline@example.org'
PASSWORD = 'example123'
FUNCTION = 'claims-review-function'
WORK_EMAIL = 'claimant@factory.example.com'

CHECKING = FacilityClaimLiveCheckStatuses.CHECKING
PASSED = FacilityClaimLiveCheckStatuses.PASSED
NOT_PASSED = FacilityClaimLiveCheckStatuses.NOT_PASSED
UNAVAILABLE = FacilityClaimLiveCheckStatuses.UNAVAILABLE

# Test values only. The real thresholds live with the pipeline and
# reach this app inside each review block.
THRESHOLD = 0.5
PASS_SCORE = 0.9
FAIL_SCORE = 0.1


def review_block(failed=(), **overrides):
    '''A review block shaped like the pipeline's, failing `failed`.'''
    checks = (
        CHECK_ADDRESS,
        CHECK_NAME,
        CHECK_DOCUMENTS,
        CHECK_AFFILIATION,
        CHECK_MANAGER,
    )
    block = {
        'v': 1,
        'kind': 'automated_review',
        'decision': 'NOT_VALIDATED' if failed else 'VALIDATED',
        'confidence_scores': {
            check: FAIL_SCORE if check in failed else PASS_SCORE
            for check in checks
        },
        'threshold_config_snapshot': {
            'score_thresholds': {check: THRESHOLD for check in checks},
        },
        'skipped_dimensions': {},
        'reasoning': {
            check: 'Model reasoning that must not reach a claimant.'
            for check in failed
        },
    }
    block.update(overrides)
    return block


def review_note(block):
    return 'Automated Claim Review\n\n{}\n{}'.format(
        AUTOMATED_REVIEW_MARKER, json.dumps(block)
    )


class ClaimLiveCheckFixesTest(SimpleTestCase):
    '''The mapping from the pipeline's review to the preset fixes.'''

    def fixes(self, failed, email=WORK_EMAIL, has_attachments=True):
        return fixes_for_review(
            review_block(failed), email, has_attachments
        )

    def test_free_mail_addresses_are_recognised(self):
        self.assertTrue(is_free_mail('someone@gmail.com'))
        self.assertTrue(is_free_mail(' Someone@163.COM '))
        self.assertFalse(is_free_mail(WORK_EMAIL))
        self.assertFalse(is_free_mail(''))
        self.assertFalse(is_free_mail(None))
        self.assertFalse(is_free_mail('gmail.com@factory.example.com'))

    def test_affiliation_failed_with_free_mail_has_no_fix_yet(self):
        self.assertEqual(
            self.fixes([CHECK_AFFILIATION], email='someone@gmail.com'),
            [],
        )

    def test_affiliation_failed_with_work_email_asks_for_who_document(self):
        self.assertEqual(
            self.fixes([CHECK_AFFILIATION]),
            [FIX_NAME_AND_COMPANY_DOCUMENT],
        )

    def test_manager_failed_asks_for_who_document(self):
        self.assertEqual(
            self.fixes([CHECK_MANAGER]),
            [FIX_NAME_AND_COMPANY_DOCUMENT],
        )

    def test_name_failed_asks_for_company_name_document(self):
        self.assertEqual(
            self.fixes([CHECK_NAME]), [FIX_COMPANY_NAME_DOCUMENT]
        )

    def test_address_failed_asks_for_company_address_document(self):
        self.assertEqual(
            self.fixes([CHECK_ADDRESS]), [FIX_COMPANY_ADDRESS_DOCUMENT]
        )

    def test_documents_failed_with_attachments_says_unreadable(self):
        self.assertEqual(
            self.fixes([CHECK_DOCUMENTS]), [FIX_UNREADABLE_DOCUMENT]
        )

    def test_documents_failed_without_attachments_asks_for_upload(self):
        self.assertEqual(
            self.fixes([CHECK_DOCUMENTS], has_attachments=False),
            [FIX_UPLOAD_DOCUMENT],
        )

    def test_held_claim_without_attachments_is_asked_for_upload(self):
        self.assertEqual(
            self.fixes([CHECK_ADDRESS], has_attachments=False),
            [FIX_UPLOAD_DOCUMENT, FIX_COMPANY_ADDRESS_DOCUMENT],
        )

    def test_several_failures_come_in_display_order_and_capped(self):
        fixes = self.fixes(
            [
                CHECK_ADDRESS,
                CHECK_NAME,
                CHECK_DOCUMENTS,
                CHECK_AFFILIATION,
                CHECK_MANAGER,
            ],
            email='someone@gmail.com',
        )
        self.assertEqual(fixes, [
            FIX_UNREADABLE_DOCUMENT,
            FIX_NAME_AND_COMPANY_DOCUMENT,
            FIX_COMPANY_NAME_DOCUMENT,
            FIX_COMPANY_ADDRESS_DOCUMENT,
        ])

    def test_every_fix_has_its_preset_line(self):
        self.assertEqual(set(FIX_TEXTS), set(FIXES))

    def test_no_failed_check_gives_no_fixes(self):
        self.assertEqual(self.fixes([]), [])
        self.assertEqual(self.fixes([], has_attachments=False), [])

    def test_skipped_check_does_not_fail(self):
        block = review_block(
            [CHECK_ADDRESS],
            skipped_dimensions={CHECK_ADDRESS: 'skip rule'},
        )
        self.assertEqual(failed_checks(block), set())

    def test_reason_alone_marks_a_check_failed(self):
        block = review_block()
        block['threshold_config_snapshot'] = {}
        block['reasoning'] = {CHECK_NAME: 'Different legal entity.'}
        self.assertEqual(failed_checks(block), {CHECK_NAME})

    def test_score_under_threshold_alone_marks_a_check_failed(self):
        block = review_block([CHECK_NAME], reasoning={})
        self.assertEqual(failed_checks(block), {CHECK_NAME})

    def test_malformed_block_fails_nothing(self):
        for block in (
            {},
            {'confidence_scores': 'high', 'reasoning': ['x']},
            {
                'confidence_scores': {CHECK_NAME: 'low'},
                'threshold_config_snapshot': {
                    'score_thresholds': {CHECK_NAME: None},
                },
                'skipped_dimensions': 'none',
            },
        ):
            self.assertEqual(failed_checks(block), set())
            self.assertEqual(fixes_for_review(block, WORK_EMAIL, True), [])


class ClaimLiveReviewTriggerTest(SimpleTestCase):
    '''The one call the app makes to the pipeline.'''

    def setUp(self):
        # The client is kept for the life of the process, so each test
        # starts without one and leaves none behind.
        patcher = patch.object(claim_live_review_trigger, '_client', None)
        patcher.start()
        self.addCleanup(patcher.stop)

    @override_settings(CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION)
    @patch.object(claim_live_review_trigger, 'boto3')
    def test_client_is_built_once_and_reused(self, boto3):
        boto3.client.return_value.invoke.return_value = {'StatusCode': 202}

        self.assertTrue(trigger_live_review(42, 7))
        self.assertTrue(trigger_live_review(43, 8))

        self.assertEqual(boto3.client.call_count, 1)
        self.assertEqual(boto3.client.return_value.invoke.call_count, 2)

    @override_settings(CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION)
    @patch.object(claim_live_review_trigger, 'boto3')
    def test_accepted_invocation_is_asynchronous_and_carries_claim_id(
        self, boto3
    ):
        invoke = boto3.client.return_value.invoke
        invoke.return_value = {'StatusCode': 202}

        self.assertTrue(trigger_live_review(42, 7))

        self.assertEqual(boto3.client.call_args.args, ('lambda',))
        kwargs = invoke.call_args.kwargs
        self.assertEqual(kwargs['FunctionName'], FUNCTION)
        self.assertEqual(kwargs['InvocationType'], 'Event')
        self.assertEqual(json.loads(kwargs['Payload']), {
            'claim_id': 42,
            'check_id': 7,
            'parallel_llm_queries': True,
            'parallel_attachments': True,
            'skip_plot_refresh': True,
        })

    @override_settings(
        CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION,
        CLAIMS_LIVE_REVIEW_REGION='us-west-2',
    )
    @patch.object(claim_live_review_trigger, 'boto3')
    def test_invocation_goes_to_the_pipelines_region(self, boto3):
        boto3.client.return_value.invoke.return_value = {'StatusCode': 202}

        self.assertTrue(trigger_live_review(42, 7))

        self.assertEqual(
            boto3.client.call_args.kwargs['region_name'], 'us-west-2'
        )

    @override_settings(CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION)
    @patch.object(claim_live_review_trigger, 'boto3')
    def test_unaccepted_invocation_is_not_triggered(self, boto3):
        boto3.client.return_value.invoke.return_value = {'StatusCode': 500}
        self.assertFalse(trigger_live_review(42, 7))

    @override_settings(CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION)
    @patch.object(claim_live_review_trigger, 'boto3')
    def test_failed_invocation_never_raises(self, boto3):
        boto3.client.return_value.invoke.side_effect = RuntimeError('down')
        self.assertFalse(trigger_live_review(42, 7))

    @override_settings(CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION)
    @patch.object(claim_live_review_trigger, 'boto3')
    def test_closed_connection_is_tried_once_more(self, boto3):
        # The kept connection sat idle and the endpoint closed it.
        invoke = boto3.client.return_value.invoke
        invoke.side_effect = [
            ConnectionClosedError(endpoint_url='https://lambda.test'),
            {'StatusCode': 202},
        ]

        self.assertTrue(trigger_live_review(42, 7))

        self.assertEqual(invoke.call_count, 2)
        self.assertEqual(
            invoke.call_args_list[0].kwargs, invoke.call_args_list[1].kwargs
        )
        self.assertEqual(
            json.loads(invoke.call_args.kwargs['Payload'])['check_id'], 7
        )

    @override_settings(CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION)
    @patch.object(claim_live_review_trigger, 'boto3')
    def test_connection_closed_twice_is_not_triggered(self, boto3):
        invoke = boto3.client.return_value.invoke
        invoke.side_effect = ConnectionClosedError(
            endpoint_url='https://lambda.test'
        )

        self.assertFalse(trigger_live_review(42, 7))

        self.assertEqual(invoke.call_count, 2)

    @override_settings(CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION)
    @patch.object(claim_live_review_trigger, 'boto3')
    def test_timeout_is_not_tried_again(self, boto3):
        # A second attempt after a timeout would double the claimant's
        # wait.
        invoke = boto3.client.return_value.invoke
        invoke.side_effect = ReadTimeoutError(
            endpoint_url='https://lambda.test'
        )

        self.assertFalse(trigger_live_review(42, 7))

        self.assertEqual(invoke.call_count, 1)


@override_settings(
    CLAIMS_AUTOMATION_ACCOUNT_EMAIL=BOT_EMAIL,
    CLAIMS_LIVE_REVIEW_FUNCTION=FUNCTION,
    CLAIMS_LIVE_REVIEW_DEV_STUB='',
)
@override_switch('claim_a_facility', active=True)
@override_switch(CLAIM_LIVE_CHECK_SWITCH, active=True)
class ClaimLiveCheckTestBase(APITestCase):
    def setUp(self):
        self.claimant = self.create_user(WORK_EMAIL)
        self.contributor = Contributor.objects.create(
            name='Claimant Contributor', admin=self.claimant
        )
        self.other_user = self.create_user('other@example.com')
        Contributor.objects.create(
            name='Other Contributor', admin=self.other_user
        )
        self.moderator = User.objects.create_superuser(
            email='moderator@example.com', password=PASSWORD
        )
        self.bot = User.objects.create_superuser(
            email=BOT_EMAIL, password=PASSWORD
        )

        self.facility = self.create_facility()
        self.claim = FacilityClaim.objects.create(
            facility=self.facility,
            contributor=self.contributor,
            contact_person='Name',
            job_title='Title',
        )
        self.url = f'/api/facility-claims/{self.claim.id}/live-check/'

        trigger_patch = patch.object(
            claim_live_check_service,
            'trigger_live_review',
            return_value=True,
        )
        self.trigger = trigger_patch.start()
        self.addCleanup(trigger_patch.stop)

        self.login(self.claimant)

    def create_user(self, email):
        user = User.objects.create(email=email)
        user.set_password(PASSWORD)
        user.save()
        return user

    def create_facility(self):
        facility_list = FacilityList.objects.create(
            header='header', file_name='one', name='one'
        )
        source = Source.objects.create(
            facility_list=facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=self.contributor,
        )
        list_item = FacilityListItem.objects.create(
            name='Name',
            address='Address',
            country_code='US',
            sector=['Apparel'],
            source=source,
            row_index=1,
            status=FacilityListItem.CONFIRMED_MATCH,
        )
        facility = Facility.objects.create(
            name='Name',
            address='Address',
            country_code='US',
            location=Point(0, 0),
            created_from=list_item,
        )
        FacilityMatch.objects.create(
            status=FacilityMatch.CONFIRMED,
            facility=facility,
            results='',
            facility_list_item=list_item,
        )
        return facility

    def login(self, user):
        self.client.logout()
        self.client.login(email=user.email, password=PASSWORD)

    def start(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.json()

    def poll(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.json()

    def checks(self):
        return FacilityClaimLiveCheck.objects.filter(claim=self.claim)

    def age_checks(self, seconds):
        '''Make every check of the claim `seconds` older.'''
        for check in self.checks():
            FacilityClaimLiveCheck.objects.filter(pk=check.pk).update(
                created_at=check.created_at - timedelta(seconds=seconds)
            )

    def post_review(self, block, author=None):
        return FacilityClaimReviewNote.objects.create(
            claim=self.claim,
            author=author or self.bot,
            note=review_note(block),
            note_type=FacilityClaimReviewNoteTypes.INTERNAL,
        )

    def approve(self):
        self.claim.status = FacilityClaimStatuses.APPROVED
        self.claim.save()

    def claimant_edits(self):
        self.claim.claimant_updated_at = timezone.now()
        self.claim.save()


class ClaimLiveCheckAccessTest(ClaimLiveCheckTestBase):
    def test_switch_off_returns_404_and_starts_nothing(self):
        with override_switch(CLAIM_LIVE_CHECK_SWITCH, active=False):
            self.assertEqual(
                self.client.post(self.url).status_code,
                status.HTTP_404_NOT_FOUND,
            )
            self.assertEqual(
                self.client.get(self.url).status_code,
                status.HTTP_404_NOT_FOUND,
            )
        self.assertFalse(self.checks().exists())
        self.trigger.assert_not_called()

    def test_claim_a_facility_switch_off_returns_404(self):
        with override_switch('claim_a_facility', active=False):
            self.assertEqual(
                self.client.post(self.url).status_code,
                status.HTTP_404_NOT_FOUND,
            )

    def test_anonymous_user_cannot_start_or_read_a_check(self):
        self.client.logout()
        for response in (self.client.post(self.url),
                         self.client.get(self.url)):
            self.assertIn(response.status_code, (
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            ))
        self.assertFalse(self.checks().exists())

    def test_another_claimant_cannot_start_or_read_a_check(self):
        self.start()
        self.trigger.reset_mock()
        self.login(self.other_user)
        self.assertEqual(
            self.client.post(self.url).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(self.url).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.trigger.assert_not_called()

    def test_moderator_who_does_not_own_the_claim_gets_404(self):
        self.login(self.moderator)
        self.assertEqual(
            self.client.get(self.url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_unknown_claim_returns_404(self):
        response = self.client.post('/api/facility-claims/0/live-check/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_response_carries_only_status_fixes_and_checks_left(self):
        self.start()
        self.post_review(review_block([CHECK_ADDRESS]))
        self.claim.ai_decision_reason = 'Moderator-only reason.'
        self.claim.save()

        state = self.poll()

        self.assertEqual(
            set(state), {'status', 'fixes', 'checks_left'}
        )
        body = json.dumps(state)
        self.assertNotIn('reasoning', body)
        self.assertNotIn('Moderator-only', body)
        self.assertNotIn(str(FAIL_SCORE), body)


class ClaimLiveCheckOutcomeTest(ClaimLiveCheckTestBase):
    def test_start_asks_the_pipeline_and_returns_checking(self):
        state = self.start()

        self.assertEqual(state, {
            'status': CHECKING,
            'fixes': [],
            'checks_left': MAX_LIVE_CHECKS_PER_CLAIM - 1,
        })
        self.trigger.assert_called_once_with(
            self.claim.id, self.checks().get().id
        )
        self.assertEqual(self.poll()['status'], CHECKING)

    def test_start_leaves_the_claim_untouched(self):
        before = FacilityClaim.objects.values().get(pk=self.claim.pk)
        self.start()
        self.poll()
        after = FacilityClaim.objects.values().get(pk=self.claim.pk)
        self.assertEqual(before, after)

    def test_approved_claim_passes(self):
        self.start()
        self.approve()

        state = self.poll()

        self.assertEqual(state['status'], PASSED)
        self.assertEqual(state['fixes'], [])
        self.assertEqual(state['checks_left'], 0)
        self.assertEqual(self.checks().get().status, PASSED)

    def test_held_claim_does_not_pass_and_lists_fixes(self):
        self.start()
        self.post_review(review_block([CHECK_ADDRESS, CHECK_AFFILIATION]))

        state = self.poll()

        self.assertEqual(state['status'], NOT_PASSED)
        self.assertEqual(state['fixes'], [
            FIX_UPLOAD_DOCUMENT,
            FIX_NAME_AND_COMPANY_DOCUMENT,
            FIX_COMPANY_ADDRESS_DOCUMENT,
        ])
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.status, FacilityClaimStatuses.PENDING)

    def test_fixes_use_the_claimants_email_and_attachments(self):
        self.claimant.email = 'claimant@gmail.com'
        self.claimant.save()
        self.login(self.claimant)
        FacilityClaimAttachments.objects.create(
            claim=self.claim,
            file_name='badge.png',
            claim_attachment='badge.png',
        )
        self.start()
        self.post_review(review_block([CHECK_DOCUMENTS, CHECK_AFFILIATION]))

        self.assertEqual(self.poll()['fixes'], [FIX_UNREADABLE_DOCUMENT])

    def test_held_only_for_a_personal_email_is_unavailable(self):
        self.claimant.email = 'claimant@gmail.com'
        self.claimant.save()
        self.login(self.claimant)
        FacilityClaimAttachments.objects.create(
            claim=self.claim,
            file_name='badge.png',
            claim_attachment='badge.png',
        )
        self.start()
        self.post_review(review_block([CHECK_AFFILIATION]))

        state = self.poll()

        self.assertEqual(state['status'], UNAVAILABLE)
        self.assertEqual(state['fixes'], [])

    def test_review_asked_for_by_this_check_settles_it(self):
        self.start()
        self.post_review(
            review_block([CHECK_ADDRESS], check_id=self.checks().get().id)
        )

        self.assertEqual(self.poll()['status'], NOT_PASSED)

    def test_settled_check_is_not_settled_again(self):
        self.start()
        self.post_review(review_block([CHECK_ADDRESS]))
        first = self.poll()
        self.post_review(review_block([CHECK_NAME]))

        self.assertEqual(self.poll(), first)

    def test_validated_review_keeps_checking_until_the_approval(self):
        self.start()
        self.post_review(review_block())

        self.assertEqual(self.poll()['status'], CHECKING)

        self.approve()
        self.assertEqual(self.poll()['status'], PASSED)

    def test_validated_review_without_approval_times_out(self):
        self.start()
        self.post_review(review_block())
        self.age_checks(LIVE_CHECK_TIMEOUT_SECONDS)

        self.assertEqual(self.poll()['status'], UNAVAILABLE)

    def test_review_by_anyone_but_the_pipeline_is_ignored(self):
        self.start()
        self.post_review(
            review_block([CHECK_ADDRESS]), author=self.moderator
        )

        self.assertEqual(self.poll()['status'], CHECKING)

    def test_review_posted_before_the_check_is_ignored(self):
        note = self.post_review(review_block([CHECK_ADDRESS]))
        FacilityClaimReviewNote.objects.filter(pk=note.pk).update(
            created_at=timezone.now() - timedelta(hours=1)
        )
        self.start()

        self.assertEqual(self.poll()['status'], CHECKING)

    def test_note_without_a_readable_block_is_ignored(self):
        self.start()
        FacilityClaimReviewNote.objects.create(
            claim=self.claim,
            author=self.bot,
            note='{}\nnot json'.format(AUTOMATED_REVIEW_MARKER),
        )

        self.assertEqual(self.poll()['status'], CHECKING)

    def test_held_for_an_unknown_reason_is_unavailable(self):
        self.start()
        self.post_review(
            review_block(decision='NOT_VALIDATED', reasoning={})
        )

        state = self.poll()

        self.assertEqual(state['status'], UNAVAILABLE)
        self.assertEqual(state['fixes'], [])

    def test_denied_claim_is_unavailable(self):
        self.start()
        self.claim.status = FacilityClaimStatuses.DENIED
        self.claim.save()

        self.assertEqual(self.poll()['status'], UNAVAILABLE)

    def test_check_with_no_answer_times_out(self):
        self.start()
        self.age_checks(LIVE_CHECK_TIMEOUT_SECONDS - 5)
        self.assertEqual(self.poll()['status'], CHECKING)

        self.age_checks(5)
        self.assertEqual(self.poll()['status'], UNAVAILABLE)
        self.assertEqual(self.checks().get().status, UNAVAILABLE)

    def test_read_before_any_check_is_unavailable(self):
        self.assertEqual(self.poll(), {
            'status': UNAVAILABLE,
            'fixes': [],
            'checks_left': MAX_LIVE_CHECKS_PER_CLAIM,
        })


class ClaimLiveCheckFailOpenTest(ClaimLiveCheckTestBase):
    @override_settings(CLAIMS_LIVE_REVIEW_FUNCTION='')
    def test_not_configured_is_unavailable_and_records_nothing(self):
        state = self.start()

        self.assertEqual(state, {
            'status': UNAVAILABLE,
            'fixes': [],
            'checks_left': MAX_LIVE_CHECKS_PER_CLAIM,
        })
        self.assertFalse(self.checks().exists())
        self.trigger.assert_not_called()

    def test_failed_trigger_is_unavailable(self):
        self.trigger.return_value = False

        state = self.start()

        self.assertEqual(state['status'], UNAVAILABLE)
        self.assertEqual(self.checks().get().status, UNAVAILABLE)
        self.assertEqual(self.poll()['status'], UNAVAILABLE)

    def test_unavailable_check_can_be_tried_again(self):
        self.trigger.return_value = False
        self.start()
        self.trigger.return_value = True

        self.assertEqual(self.start()['status'], CHECKING)
        self.assertEqual(self.checks().count(), 2)

    def test_failed_trigger_does_not_use_up_a_check(self):
        self.trigger.return_value = False
        for _ in range(MAX_LIVE_CHECKS_PER_CLAIM):
            state = self.start()
            self.assertEqual(state['status'], UNAVAILABLE)
            self.assertEqual(
                state['checks_left'], MAX_LIVE_CHECKS_PER_CLAIM
            )
        self.trigger.return_value = True

        state = self.start()

        self.assertEqual(state['status'], CHECKING)
        self.assertEqual(
            state['checks_left'], MAX_LIVE_CHECKS_PER_CLAIM - 1
        )

    def test_unexpected_error_on_start_is_answered_as_unavailable(self):
        with patch(
            'api.views.facility.facility_claim_view_set.start_live_check',
            side_effect=RuntimeError('boom'),
        ):
            response = self.client.post(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {
            'status': UNAVAILABLE,
            'fixes': [],
            'checks_left': 0,
        })
        self.assertFalse(self.checks().exists())
        self.trigger.assert_not_called()

    def test_review_is_requested_only_after_the_check_is_recorded(self):
        seen = []
        # The test itself runs in a transaction, so the row is visible
        # to the trigger either way. The view's atomic block shows as
        # one more savepoint while it is open, which is what tells a
        # request made after the block from one made inside it.
        savepoints = len(connection.savepoint_ids)
        self.trigger.side_effect = (
            lambda claim_id, check_id: (
                seen.append(
                    (self.checks().count(), len(connection.savepoint_ids))
                ) or True
            )
        )

        self.assertEqual(self.start()['status'], CHECKING)

        self.assertEqual(seen, [(1, savepoints)])

    def test_unexpected_error_on_read_is_answered_as_unavailable(self):
        self.start()
        with patch(
            'api.views.facility.facility_claim_view_set'
            '.get_live_check_state',
            side_effect=RuntimeError('boom'),
        ):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['status'], UNAVAILABLE)


class ClaimLiveCheckLimitTest(ClaimLiveCheckTestBase):
    def answer_not_passed(self):
        self.post_review(review_block([CHECK_ADDRESS]))
        self.assertEqual(self.poll()['status'], NOT_PASSED)

    def test_second_start_while_checking_does_not_start_another(self):
        self.start()
        state = self.start()

        self.assertEqual(state['status'], CHECKING)
        self.assertEqual(self.checks().count(), 1)
        self.trigger.assert_called_once()

    def test_unchanged_claim_is_not_checked_again(self):
        self.start()
        self.answer_not_passed()

        state = self.start()

        self.assertEqual(state['status'], NOT_PASSED)
        self.assertEqual(self.checks().count(), 1)
        self.trigger.assert_called_once()

    def test_edited_claim_can_be_checked_again(self):
        self.start()
        self.answer_not_passed()
        self.claimant_edits()

        state = self.start()

        self.assertEqual(state['status'], CHECKING)
        self.assertEqual(state['fixes'], [])
        self.assertEqual(
            state['checks_left'], MAX_LIVE_CHECKS_PER_CLAIM - 2
        )
        self.assertEqual(self.trigger.call_count, 2)

    def test_claim_gets_at_most_three_checks(self):
        for _ in range(MAX_LIVE_CHECKS_PER_CLAIM):
            self.assertEqual(self.start()['status'], CHECKING)
            self.answer_not_passed()
            self.claimant_edits()
        self.trigger.reset_mock()

        state = self.start()

        # The claim was edited after its last check, so that check's
        # fixes are not shown again, and there is no check left to run.
        self.assertEqual(state['status'], UNAVAILABLE)
        self.assertEqual(state['fixes'], [])
        self.assertEqual(state['checks_left'], 0)
        self.assertEqual(self.checks().count(), MAX_LIVE_CHECKS_PER_CLAIM)
        self.trigger.assert_not_called()

    def test_last_check_still_shows_its_fixes_until_the_claim_changes(self):
        for number in range(MAX_LIVE_CHECKS_PER_CLAIM):
            if number:
                self.claimant_edits()
            self.assertEqual(self.start()['status'], CHECKING)
            self.answer_not_passed()

        state = self.start()

        self.assertEqual(state['status'], NOT_PASSED)
        self.assertTrue(state['fixes'])
        self.assertEqual(state['checks_left'], 0)

    def test_decided_claim_is_not_checked(self):
        self.approve()

        state = self.start()

        self.assertEqual(state['status'], UNAVAILABLE)
        self.assertFalse(self.checks().exists())
        self.trigger.assert_not_called()


@override_settings(DEBUG=True, CLAIMS_LIVE_REVIEW_FUNCTION='')
class ClaimLiveCheckDevStubTest(ClaimLiveCheckTestBase):
    def start_and_wait(self):
        self.assertEqual(self.start()['status'], CHECKING)
        self.assertEqual(self.poll()['status'], CHECKING)
        self.age_checks(STUB_DELAY_SECONDS)

    @override_settings(CLAIMS_LIVE_REVIEW_DEV_STUB='pass')
    def test_stubbed_pass_answers_without_calling_or_approving(self):
        self.start_and_wait()

        self.assertEqual(self.poll()['status'], PASSED)
        self.trigger.assert_not_called()
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.status, FacilityClaimStatuses.PENDING)

    @override_settings(
        CLAIMS_LIVE_REVIEW_DEV_STUB=(
            'not_pass:company_address_document, upload_document,made_up'
        )
    )
    def test_stubbed_not_pass_shows_the_chosen_fixes(self):
        self.start_and_wait()

        state = self.poll()

        self.assertEqual(state['status'], NOT_PASSED)
        self.assertEqual(
            state['fixes'],
            [FIX_UPLOAD_DOCUMENT, FIX_COMPANY_ADDRESS_DOCUMENT],
        )

    @override_settings(CLAIMS_LIVE_REVIEW_DEV_STUB='not_pass:work_email')
    def test_stubbed_fix_that_is_not_offered_is_not_shown(self):
        self.start_and_wait()
        self.assertEqual(self.poll()['fixes'], [FIX_UPLOAD_DOCUMENT])

    @override_settings(CLAIMS_LIVE_REVIEW_DEV_STUB='not_pass')
    def test_stubbed_not_pass_without_fixes_shows_one(self):
        self.start_and_wait()
        self.assertEqual(self.poll()['fixes'], [FIX_UPLOAD_DOCUMENT])

    @override_settings(CLAIMS_LIVE_REVIEW_DEV_STUB='timeout')
    def test_stubbed_timeout_never_answers(self):
        self.start_and_wait()
        self.assertEqual(self.poll()['status'], CHECKING)

        self.age_checks(LIVE_CHECK_TIMEOUT_SECONDS)
        self.assertEqual(self.poll()['status'], UNAVAILABLE)

    @override_settings(DEBUG=False, CLAIMS_LIVE_REVIEW_DEV_STUB='pass')
    def test_stub_does_nothing_with_debug_off(self):
        self.assertEqual(self.start()['status'], UNAVAILABLE)
        self.assertFalse(self.checks().exists())


class ClaimLiveCheckCreateClaimResponseTest(ClaimLiveCheckTestBase):
    '''The claim form learns the new claim's id only with the switch on.'''

    def setUp(self):
        super().setUp()
        self.claim.delete()
        self.create_url = f'/api/facilities/{self.facility.id}/claim/'
        self.data = {
            'your_name': 'Name',
            'your_title': 'Title',
            'your_business_website': '',
            'business_website': '',
            'business_linkedin_profile':
                'https://www.linkedin.com/company/example',
            'sectors': 'Apparel',
        }

    def create_claim(self):
        response = self.client.post(self.create_url, self.data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.json()

    def test_switch_on_returns_the_claim_id(self):
        body = self.create_claim()

        claim = FacilityClaim.objects.get(facility=self.facility)
        self.assertEqual(body['claim_id'], claim.id)
        self.assertEqual(body['pending'], [self.facility.id])
        self.trigger.assert_not_called()

    def test_switch_off_response_is_unchanged(self):
        with override_switch(CLAIM_LIVE_CHECK_SWITCH, active=False):
            body = self.create_claim()

        self.assertEqual(set(body), {'approved', 'pending'})


NOT_PASSED_SUBJECT = 'Your claim on Open Supply Hub needs one more step'
APPROVED_SUBJECT = (
    'Your request to claim a profile on Open Supply Hub has been approved!'
)


class ClaimLiveCheckCurrentFixesTest(ClaimLiveCheckTestBase):
    '''
    The pending claim edit page reads the newest check when it opens.
    Fixes are returned only while they are about the claim as it is.
    '''

    def not_passed(self):
        self.start()
        self.post_review(review_block([CHECK_ADDRESS, CHECK_AFFILIATION]))
        return self.poll()

    def test_fixes_are_not_returned_after_the_claimant_edits(self):
        self.not_passed()

        response = self.client.patch(
            f'/api/facility-claims/{self.claim.id}/pending/',
            {'your_title': 'Plant manager'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        state = self.poll()

        self.assertEqual(state['status'], UNAVAILABLE)
        self.assertEqual(state['fixes'], [])
        self.assertEqual(
            state['checks_left'], MAX_LIVE_CHECKS_PER_CLAIM - 1
        )
        # The check itself is kept as it ended.
        check = self.checks().get()
        self.assertEqual(check.status, NOT_PASSED)
        self.assertTrue(check.fixes)

    def test_save_that_changes_nothing_keeps_the_fixes(self):
        first = self.not_passed()

        response = self.client.patch(
            f'/api/facility-claims/{self.claim.id}/pending/',
            {'your_title': self.claim.job_title},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.assertEqual(self.poll(), first)

    def test_moderator_change_does_not_hide_the_fixes(self):
        first = self.not_passed()

        # Anything that is not a claimant edit only moves updated_at.
        self.claim.refresh_from_db()
        self.claim.save()

        self.assertEqual(self.poll(), first)

    def test_new_check_after_an_edit_shows_its_own_fixes(self):
        self.not_passed()
        self.claimant_edits()
        self.assertEqual(self.poll()['fixes'], [])

        self.assertEqual(self.start()['status'], CHECKING)
        self.post_review(review_block([CHECK_NAME]))
        state = self.poll()

        self.assertEqual(state['status'], NOT_PASSED)
        self.assertEqual(
            state['fixes'],
            [FIX_UPLOAD_DOCUMENT, FIX_COMPANY_NAME_DOCUMENT],
        )


class ClaimLiveCheckEmailTest(ClaimLiveCheckTestBase):
    '''Every check that does not pass is emailed to the claimant, once.'''

    def setUp(self):
        super().setUp()
        self.note_url = f'/api/facility-claims/{self.claim.id}/note/'
        mail.outbox = []

    def pipeline_posts(self, block, user=None):
        '''The review note arrives through the API, as it really does.'''
        self.login(user or self.bot)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.note_url, {'note': review_note(block)}
            )
        self.login(self.claimant)
        return response

    def pipeline_approves(self):
        self.login(self.bot)
        response = self.client.post(
            f'/api/facility-claims/{self.claim.id}/approve/'
        )
        self.login(self.claimant)
        return response

    def test_claimant_is_emailed_the_fixes_and_a_way_back(self):
        self.start()

        response = self.pipeline_posts(
            review_block([CHECK_ADDRESS, CHECK_AFFILIATION])
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [WORK_EMAIL])
        self.assertEqual(email.subject, NOT_PASSED_SUBJECT)
        link = '/claimed/pending/{}?fix={}&check=1'.format(
            self.claim.id, FIX_UPLOAD_DOCUMENT
        )
        html = email.alternatives[0][0]
        for fix in (
            FIX_UPLOAD_DOCUMENT,
            FIX_NAME_AND_COMPANY_DOCUMENT,
            FIX_COMPANY_ADDRESS_DOCUMENT,
        ):
            self.assertIn(FIX_TEXTS[fix], email.body)
            self.assertIn(FIX_TEXTS[fix], html)
        self.assertIn(link, email.body)
        self.assertIn(link.replace('&', '&amp;'), html)
        self.assertIn('The claim did not pass the automatic check.',
                      email.body)
        for content in (email.body, html):
            self.assertIn('Fix these 3 things:', content)
            self.assertNotIn('Fix this:', content)
            self.assertIn('which can take much longer.', content)
        self.assertIn(
            'You can also leave the claim as it is. A person will review '
            'it, which can take much longer.',
            email.body,
        )
        self.assertIn(self.facility.name, email.body)
        self.assertIn('The OS Hub Claims Team', email.body)

        check = self.checks().get()
        self.assertEqual(check.status, NOT_PASSED)
        self.assertIsNotNone(check.emailed_at)
        self.assertEqual(self.poll()['status'], NOT_PASSED)

    def test_email_carries_no_score_or_model_text(self):
        self.start()

        self.pipeline_posts(review_block([CHECK_ADDRESS]))

        email = mail.outbox[0]
        for content in (email.body, email.alternatives[0][0]):
            self.assertNotIn('Model reasoning', content)
            self.assertNotIn(str(FAIL_SCORE), content)
            self.assertNotIn(str(THRESHOLD), content)

    def test_one_fix_is_worded_in_the_singular(self):
        FacilityClaimAttachments.objects.create(
            claim=self.claim, file_name='proof.pdf'
        )
        self.start()

        self.pipeline_posts(review_block([CHECK_NAME]))

        email = mail.outbox[0]
        for content in (email.body, email.alternatives[0][0]):
            self.assertIn('Fix this:', content)
            self.assertNotIn('Fix these', content)
            self.assertIn(FIX_TEXTS[FIX_COMPANY_NAME_DOCUMENT], content)

    def test_check_settled_by_a_read_is_emailed_once(self):
        self.start()
        # The note is on the claim but was not recorded when it was
        # posted, so the claimant's next read is what settles the check.
        self.post_review(review_block([CHECK_ADDRESS]))

        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.poll()['status'], NOT_PASSED)
            self.poll()
        self.pipeline_posts(review_block([CHECK_NAME]))

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [WORK_EMAIL])
        self.assertEqual(email.subject, NOT_PASSED_SUBJECT)
        self.assertIn(FIX_TEXTS[FIX_COMPANY_ADDRESS_DOCUMENT], email.body)
        self.assertIn(
            '/claimed/pending/{}?fix={}&check=1'.format(
                self.claim.id, FIX_UPLOAD_DOCUMENT
            ),
            email.body,
        )
        self.assertIsNotNone(self.checks().get().emailed_at)

    def test_failed_email_does_not_fail_the_read(self):
        self.start()
        self.post_review(review_block([CHECK_ADDRESS]))

        with patch('api.mail.send_mail', side_effect=RuntimeError('smtp')):
            with self.captureOnCommitCallbacks(execute=True):
                state = self.poll()

        self.assertEqual(state['status'], NOT_PASSED)
        self.assertTrue(state['fixes'])
        self.assertEqual(mail.outbox, [])

    def test_error_while_recording_the_email_does_not_fail_the_read(self):
        self.start()
        self.post_review(review_block([CHECK_ADDRESS]))

        with patch.object(
            claim_live_check_service,
            '_email_result',
            side_effect=RuntimeError('boom'),
        ):
            state = self.poll()

        self.assertEqual(state['status'], NOT_PASSED)
        self.assertTrue(state['fixes'])

    @override_settings(
        DEBUG=True,
        CLAIMS_LIVE_REVIEW_FUNCTION='',
        CLAIMS_LIVE_REVIEW_DEV_STUB='not_pass:company_name_document',
    )
    def test_stubbed_not_pass_is_emailed_once(self):
        self.assertEqual(self.start()['status'], CHECKING)
        self.age_checks(STUB_DELAY_SECONDS)

        with self.captureOnCommitCallbacks(execute=True):
            state = self.poll()
            self.poll()

        self.assertEqual(state['status'], NOT_PASSED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(
            FIX_TEXTS[FIX_COMPANY_NAME_DOCUMENT], mail.outbox[0].body
        )

    def test_one_check_is_emailed_at_most_once(self):
        self.start()

        self.pipeline_posts(review_block([CHECK_ADDRESS]))
        self.pipeline_posts(review_block([CHECK_NAME]))
        self.poll()

        self.assertEqual(len(mail.outbox), 1)

    def test_last_allowed_check_links_back_without_another_check(self):
        for _ in range(MAX_LIVE_CHECKS_PER_CLAIM - 1):
            self.start()
            self.post_review(review_block([CHECK_ADDRESS]))
            self.poll()
            self.claimant_edits()
        self.start()

        self.pipeline_posts(review_block([CHECK_ADDRESS]))

        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        self.assertIn('?fix={}'.format(FIX_UPLOAD_DOCUMENT), body)
        self.assertNotIn('check=1', body)

    def test_switch_off_sends_nothing(self):
        self.start()

        with override_switch(CLAIM_LIVE_CHECK_SWITCH, active=False):
            response = self.pipeline_posts(review_block([CHECK_ADDRESS]))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.checks().get().status, CHECKING)

    def test_claim_without_a_live_check_sends_nothing(self):
        self.pipeline_posts(review_block([CHECK_ADDRESS]))

        self.assertEqual(mail.outbox, [])
        self.assertFalse(self.checks().exists())

    def time_out_on_the_page(self):
        '''The page waited its minute and was told "not available".'''
        self.start()
        self.age_checks(LIVE_CHECK_TIMEOUT_SECONDS)
        self.assertEqual(self.poll()['status'], UNAVAILABLE)

    def test_timed_out_check_with_no_result_sends_nothing(self):
        self.time_out_on_the_page()

        self.assertEqual(mail.outbox, [])
        self.assertIsNone(self.checks().get().emailed_at)

    def test_late_not_pass_after_timeout_sends_exactly_one_email(self):
        self.time_out_on_the_page()

        self.pipeline_posts(review_block([CHECK_ADDRESS]))
        self.pipeline_posts(review_block([CHECK_NAME]))

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [WORK_EMAIL])
        self.assertEqual(email.subject, NOT_PASSED_SUBJECT)
        self.assertIn(FIX_TEXTS[FIX_COMPANY_ADDRESS_DOCUMENT], email.body)
        self.assertNotIn(FIX_TEXTS[FIX_COMPANY_NAME_DOCUMENT], email.body)
        self.assertIn(
            '/claimed/pending/{}?fix='.format(self.claim.id), email.body
        )
        check = self.checks().get()
        self.assertEqual(check.status, NOT_PASSED)
        self.assertIsNotNone(check.emailed_at)
        # Coming back from the email shows the result, and an edit
        # earns a fresh check.
        self.assertEqual(self.poll()['status'], NOT_PASSED)
        self.claimant_edits()
        self.assertEqual(self.start()['status'], CHECKING)

    def test_held_for_an_unknown_reason_settled_by_a_read_is_emailed_once(
        self,
    ):
        self.start()
        # As above, the note was not recorded when it was posted, so
        # the claimant's next read settles the check.
        self.post_review(
            review_block(decision='NOT_VALIDATED', reasoning={})
        )

        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.poll()['status'], UNAVAILABLE)
            self.poll()

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.subject, NOT_PASSED_SUBJECT)
        self.assertIn(
            'A person will review your claim, which can take much '
            'longer.',
            email.body,
        )
        self.assertNotIn('Fix this:', email.body)
        self.assertIsNotNone(self.checks().get().emailed_at)

    def test_check_whose_review_was_never_requested_sends_nothing(self):
        self.trigger.return_value = False
        self.assertEqual(self.start()['status'], UNAVAILABLE)

        # The pipeline's scheduled run reviews the claim later.
        self.pipeline_posts(review_block([CHECK_ADDRESS]))

        self.assertEqual(mail.outbox, [])
        check = self.checks().get()
        self.assertEqual(check.status, UNAVAILABLE)
        self.assertIsNone(check.emailed_at)

    @override_settings(
        DEBUG=True,
        CLAIMS_LIVE_REVIEW_FUNCTION='',
        CLAIMS_LIVE_REVIEW_DEV_STUB='late_not_pass:company_name_document',
    )
    def test_dev_stub_can_show_not_available_and_send_the_email(self):
        self.assertEqual(self.start()['status'], CHECKING)
        self.age_checks(STUB_DELAY_SECONDS)

        with self.captureOnCommitCallbacks(execute=True):
            state = self.poll()
            self.poll()

        self.assertEqual(state['status'], UNAVAILABLE)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, NOT_PASSED_SUBJECT)
        self.assertIn(
            FIX_TEXTS[FIX_COMPANY_NAME_DOCUMENT], mail.outbox[0].body
        )
        self.assertIn('localhost:6543/claimed/pending/', mail.outbox[0].body)
        self.trigger.assert_not_called()

    def test_plain_text_email_does_not_escape_the_location_name(self):
        Facility.objects.filter(pk=self.facility.pk).update(
            name="Smith & Sons' Mill"
        )
        self.start()

        self.pipeline_posts(review_block([CHECK_ADDRESS]))

        email = mail.outbox[0]
        self.assertIn("Smith & Sons' Mill", email.body)
        self.assertNotIn('&amp;', email.body)
        self.assertNotIn('&#x27;', email.body)
        self.assertIn('Smith &amp; Sons', email.alternatives[0][0])

    def test_held_for_an_unknown_reason_emails_a_neutral_line(self):
        self.start()

        self.pipeline_posts(
            review_block(decision='NOT_VALIDATED', reasoning={})
        )

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.subject, NOT_PASSED_SUBJECT)
        html = email.alternatives[0][0]
        for content in (email.body, html):
            self.assertIn(
                'A person will review your claim, which can take much '
                'longer.',
                content,
            )
            self.assertNotIn('Fix this:', content)
            self.assertNotIn('Fix these', content)
        self.assertIn(
            '/claimed/pending/{}'.format(self.claim.id), email.body
        )
        self.assertNotIn('?fix=', email.body)
        check = self.checks().get()
        self.assertEqual(check.status, UNAVAILABLE)
        self.assertIsNotNone(check.emailed_at)

    def test_lookalike_note_from_a_moderator_sends_nothing(self):
        self.start()

        self.pipeline_posts(
            review_block([CHECK_ADDRESS]), user=self.moderator
        )

        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.checks().get().status, CHECKING)

    @override_settings(DEBUG=True, CLAIMS_LIVE_REVIEW_DEV_STUB='pass')
    def test_dev_stub_sends_nothing(self):
        self.start()

        self.pipeline_posts(review_block([CHECK_ADDRESS]))

        self.assertEqual(mail.outbox, [])

    def test_failed_email_does_not_fail_the_note(self):
        self.start()

        with patch('api.mail.send_mail', side_effect=RuntimeError('smtp')):
            response = self.pipeline_posts(review_block([CHECK_ADDRESS]))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            FacilityClaimReviewNote.objects.filter(claim=self.claim).count(),
            1,
        )
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.checks().get().status, NOT_PASSED)

    def test_email_waits_for_the_note_to_commit(self):
        self.start()
        self.login(self.bot)

        with self.captureOnCommitCallbacks() as callbacks:
            self.client.post(
                self.note_url,
                {'note': review_note(review_block([CHECK_ADDRESS]))},
            )

        # Nothing was sent inside the request: a note that is rolled
        # back takes its email with it.
        self.assertEqual(mail.outbox, [])
        self.assertEqual(len(callbacks), 1)

    def test_page_that_says_it_timed_out_is_emailed_a_late_result(self):
        self.start()
        self.poll()

        response = self.client.post(self.url, {'timed_out': True})

        self.assertEqual(response.json()['status'], UNAVAILABLE)
        self.assertEqual(self.checks().count(), 1)
        self.trigger.assert_called_once()

        self.pipeline_posts(review_block([CHECK_ADDRESS]))

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.checks().get().status, NOT_PASSED)

    def test_timed_out_call_returns_a_result_that_is_already_there(self):
        self.start()
        self.post_review(review_block([CHECK_ADDRESS]))

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.url, {'timed_out': True})

        self.assertEqual(response.json()['status'], NOT_PASSED)
        self.assertEqual(len(mail.outbox), 1)

    def test_timed_out_call_without_a_check_starts_nothing(self):
        response = self.client.post(self.url, {'timed_out': True})

        self.assertEqual(response.json()['status'], UNAVAILABLE)
        self.assertFalse(self.checks().exists())
        self.trigger.assert_not_called()

    def test_result_for_an_older_check_does_not_answer_a_newer_one(self):
        self.time_out_on_the_page()
        first = self.checks().get()
        self.claimant_edits()
        self.assertEqual(self.start()['status'], CHECKING)
        second = self.checks().exclude(pk=first.pk).get()

        # The first check's review was still running and reports now,
        # about the claim as it was before the edit.
        self.pipeline_posts(review_block([CHECK_ADDRESS], check_id=first.id))

        self.assertEqual(mail.outbox, [])
        state = self.poll()
        self.assertEqual(state['status'], CHECKING)
        self.assertEqual(state['fixes'], [])
        for check in (first, second):
            check.refresh_from_db()
            self.assertEqual(check.fixes, [])
            self.assertIsNone(check.emailed_at)
        self.assertEqual(first.status, UNAVAILABLE)
        self.assertEqual(second.status, CHECKING)

        # The second check's own review still answers it.
        self.pipeline_posts(review_block([CHECK_NAME], check_id=second.id))

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(
            FIX_TEXTS[FIX_COMPANY_NAME_DOCUMENT], mail.outbox[0].body
        )
        second.refresh_from_db()
        self.assertEqual(second.status, NOT_PASSED)

    def test_held_only_for_a_personal_email_emails_a_neutral_line(self):
        self.claimant.email = 'claimant@gmail.com'
        self.claimant.save()
        self.login(self.claimant)
        FacilityClaimAttachments.objects.create(
            claim=self.claim,
            file_name='badge.png',
            claim_attachment='badge.png',
        )
        self.start()

        self.pipeline_posts(review_block([CHECK_AFFILIATION]))

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(
            'A person will review your claim, which can take much longer.',
            mail.outbox[0].body,
        )
        self.assertNotIn('Fix this:', mail.outbox[0].body)
        self.assertEqual(self.checks().get().status, UNAVAILABLE)

    def test_result_after_the_late_window_sends_nothing(self):
        self.time_out_on_the_page()
        self.age_checks(LATE_RESULT_WINDOW.total_seconds())

        self.pipeline_posts(review_block([CHECK_ADDRESS]))

        self.assertEqual(mail.outbox, [])
        check = self.checks().get()
        self.assertEqual(check.status, UNAVAILABLE)
        self.assertIsNone(check.emailed_at)

    def test_read_after_the_late_window_does_not_settle_from_the_note(self):
        self.start()
        self.age_checks(LATE_RESULT_WINDOW.total_seconds() + 60)
        # The note was not recorded when it was posted, so only the
        # claimant's next read could act on it.
        self.post_review(review_block([CHECK_ADDRESS]))

        with self.captureOnCommitCallbacks(execute=True):
            state = self.poll()

        self.assertEqual(state['status'], UNAVAILABLE)
        self.assertEqual(state['fixes'], [])
        self.assertEqual(mail.outbox, [])
        self.assertIsNone(self.checks().get().emailed_at)

    def test_pass_sends_only_the_existing_approval_email(self):
        self.start()

        self.pipeline_posts(review_block())
        self.assertEqual(mail.outbox, [])

        response = self.pipeline_approves()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # The claimant in this fixture also contributed the location,
        # so the usual notice to contributors reaches them too.
        subjects = [
            email.subject for email in mail.outbox
            if email.to == [WORK_EMAIL]
        ]
        self.assertEqual(subjects.count(APPROVED_SUBJECT), 1)
        self.assertNotIn(NOT_PASSED_SUBJECT, subjects)
        self.assertEqual(self.poll()['status'], PASSED)
        self.assertIsNone(self.checks().get().emailed_at)


NO_RESULT_SUBJECT = 'Your claim on Open Supply Hub is waiting for review'


def status_note(check_id, reason='review_in_progress', **overrides):
    '''The pipeline's "this live check has no result" note (OSDEV-3911).'''
    block = {
        'v': 1,
        'kind': 'live_check_status',
        'check_id': check_id,
        'outcome': 'no_result',
        'reason': reason,
    }
    block.update(overrides)
    return (
        'Automated review: the live check the claimant asked for ended '
        'without a result (another run is reviewing this claim right '
        'now). The claim is unchanged.\n\n{}\n{}'.format(
            LIVE_CHECK_STATUS_MARKER, json.dumps(block)
        )
    )


class ClaimLiveCheckStatusNoteTest(SimpleTestCase):
    def test_reads_the_check_and_the_reason(self):
        self.assertEqual(
            {'check_id': 7, 'reason': 'failed'},
            read_live_check_status(status_note(7, 'failed')),
        )

    def test_only_whitespace_may_follow_the_block(self):
        # The same rule as the review block: the block is the last
        # thing in the note.
        self.assertEqual(
            {'check_id': 7, 'reason': 'failed'},
            read_live_check_status(status_note(7, 'failed') + '\n \n'),
        )
        self.assertIsNone(
            read_live_check_status(status_note(7, 'failed') + '\n\nMore.')
        )

    def test_anything_else_is_not_a_status_note(self):
        not_status_notes = (
            None,
            'An ordinary note.',
            review_note(review_block([CHECK_ADDRESS])),
            LIVE_CHECK_STATUS_MARKER,
            LIVE_CHECK_STATUS_MARKER + '\n{not json',
            LIVE_CHECK_STATUS_MARKER + '\n[1, 2]',
            status_note(7, v=2),
            status_note(7, kind='automated_review'),
            status_note(7, outcome='passed'),
            status_note('7'),
            status_note(True),
            status_note(7.0),
            status_note(None),
            status_note(7, reason=''),
            status_note(7, reason=None),
        )
        for note in not_status_notes:
            with self.subTest(note=note):
                self.assertIsNone(read_live_check_status(note))


class ClaimLiveCheckNoResultTest(ClaimLiveCheckTestBase):
    '''
    The pipeline says a live check ended without a result (OSDEV-3911):
    it skipped the claim, the review failed, or it validated the claim
    without approving it.
    '''

    def setUp(self):
        super().setUp()
        self.note_url = f'/api/facility-claims/{self.claim.id}/note/'
        mail.outbox = []

    def pipeline_posts(self, note, user=None):
        self.login(user or self.bot)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.note_url, {'note': note})
        self.login(self.claimant)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response

    def check(self):
        return self.checks().order_by('-id').first()

    def test_waiting_page_is_told_at_once_and_nothing_is_emailed(self):
        self.start()

        self.pipeline_posts(status_note(self.check().id))

        self.assertEqual(
            {
                'status': UNAVAILABLE,
                'fixes': [],
                'checks_left': MAX_LIVE_CHECKS_PER_CLAIM,
                'no_result': True,
            },
            self.poll(),
        )
        check = self.check()
        self.assertEqual('review_in_progress', check.no_result_reason)
        self.assertIsNone(check.emailed_at)
        self.assertEqual(0, len(mail.outbox))

    def test_other_answers_do_not_carry_the_no_result_flag(self):
        state = self.start()
        self.assertNotIn('no_result', state)

        self.post_review(review_block([CHECK_ADDRESS]))
        self.assertNotIn('no_result', self.poll())

    def test_page_that_gave_up_is_emailed_that_a_person_will_review(self):
        self.start()
        self.client.post(self.url, {'timed_out': True}, format='json')

        self.pipeline_posts(status_note(self.check().id, 'failed'))

        self.assertEqual(1, len(mail.outbox))
        email = mail.outbox[0]
        html = email.alternatives[0][0]
        self.assertEqual([WORK_EMAIL], email.to)
        self.assertEqual(NO_RESULT_SUBJECT, email.subject)
        for content in (email.body, html):
            self.assertIn(
                'We could not finish the automatic check of your claim.',
                content,
            )
            self.assertIn('A person will review your claim', content)
            self.assertNotIn('did not pass', content)
            self.assertNotIn('Fix this', content)
        check = self.check()
        self.assertEqual('failed', check.no_result_reason)
        self.assertIsNotNone(check.emailed_at)

    def test_second_status_note_sends_no_second_email(self):
        self.start()
        self.client.post(self.url, {'timed_out': True}, format='json')
        check_id = self.check().id

        self.pipeline_posts(status_note(check_id, 'failed'))
        self.pipeline_posts(status_note(check_id, 'review_in_progress'))

        self.assertEqual(1, len(mail.outbox))
        self.assertEqual('failed', self.check().no_result_reason)

    def test_skipped_check_does_not_use_up_a_check(self):
        for reason in (
            'review_in_progress',
            'already_reviewed',
            'status_unknown',
            'moderator_notes',
        ):
            with self.subTest(reason=reason):
                self.checks().delete()
                self.start()
                self.pipeline_posts(status_note(self.check().id, reason))

                self.assertEqual(
                    MAX_LIVE_CHECKS_PER_CLAIM, self.poll()['checks_left']
                )

    def test_review_that_ran_and_gave_no_result_uses_up_a_check(self):
        for reason in ('failed', 'not_approved', 'something_new'):
            with self.subTest(reason=reason):
                self.checks().delete()
                self.start()
                self.pipeline_posts(status_note(self.check().id, reason))

                state = self.poll()
                self.assertTrue(state['no_result'])
                self.assertEqual(
                    MAX_LIVE_CHECKS_PER_CLAIM - 1, state['checks_left']
                )

    def test_claimant_can_check_again_after_a_skip_without_editing(self):
        self.start()
        self.pipeline_posts(status_note(self.check().id))

        state = self.start()

        self.assertEqual(CHECKING, state['status'])
        self.assertNotIn('no_result', state)
        self.assertEqual(2, self.checks().count())
        self.assertEqual(2, self.trigger.call_count)

    def test_skipped_checks_cannot_be_repeated_without_end(self):
        for _ in range(MAX_LIVE_CHECK_ATTEMPTS):
            self.assertEqual(CHECKING, self.start()['status'])
            self.pipeline_posts(status_note(self.check().id))

        state = self.start()

        self.assertEqual(0, state['checks_left'])
        self.assertEqual(MAX_LIVE_CHECK_ATTEMPTS, self.checks().count())
        self.assertEqual(MAX_LIVE_CHECK_ATTEMPTS, self.trigger.call_count)

    def test_status_note_for_another_check_is_ignored(self):
        self.start()

        self.pipeline_posts(status_note(self.check().id + 1))

        self.assertEqual(CHECKING, self.poll()['status'])
        self.assertEqual('', self.check().no_result_reason)

    def test_status_note_for_an_older_check_is_ignored(self):
        self.start()
        first = self.check().id
        self.client.post(self.url, {'timed_out': True}, format='json')
        self.start()
        self.assertNotEqual(first, self.check().id)

        self.pipeline_posts(status_note(first, 'failed'))

        self.assertEqual(CHECKING, self.poll()['status'])
        self.assertEqual(0, len(mail.outbox))
        self.assertEqual(
            ['', ''],
            list(self.checks().values_list('no_result_reason', flat=True)),
        )

    def test_status_note_from_anyone_else_is_ignored(self):
        self.start()

        self.pipeline_posts(
            status_note(self.check().id), user=self.moderator
        )

        self.assertEqual(CHECKING, self.poll()['status'])
        self.assertEqual('', self.check().no_result_reason)

    def test_status_note_does_not_change_a_check_that_has_its_answer(self):
        self.start()
        self.post_review(review_block([CHECK_ADDRESS]))
        self.assertEqual(NOT_PASSED, self.poll()['status'])

        self.pipeline_posts(status_note(self.check().id, 'failed'))

        state = self.poll()
        self.assertEqual(NOT_PASSED, state['status'])
        self.assertNotIn('no_result', state)
        self.assertEqual('', self.check().no_result_reason)

    def test_status_note_long_after_the_check_is_ignored(self):
        self.start()
        self.client.post(self.url, {'timed_out': True}, format='json')
        self.age_checks(LATE_RESULT_WINDOW.total_seconds() + 60)

        self.pipeline_posts(status_note(self.check().id, 'failed'))

        self.assertEqual(0, len(mail.outbox))
        self.assertEqual('', self.check().no_result_reason)

    def test_review_that_arrives_after_a_no_result_is_still_emailed(self):
        # The nightly run reviews a claim whose live check was skipped.
        # The page told the claimant a person would review it; the
        # fixes still reach them by email.
        self.start()
        self.pipeline_posts(status_note(self.check().id))
        self.assertEqual(0, len(mail.outbox))

        self.pipeline_posts(review_note(review_block([CHECK_ADDRESS])))

        self.assertEqual(1, len(mail.outbox))
        self.assertEqual(NOT_PASSED_SUBJECT, mail.outbox[0].subject)

    def test_review_after_a_no_result_replaces_it_and_uses_a_check(self):
        self.start()
        self.pipeline_posts(status_note(self.check().id))
        self.assertEqual(
            MAX_LIVE_CHECKS_PER_CLAIM, self.poll()['checks_left']
        )

        self.pipeline_posts(review_note(review_block([CHECK_ADDRESS])))

        state = self.poll()
        self.assertEqual(NOT_PASSED, state['status'])
        self.assertNotIn('no_result', state)
        self.assertEqual(
            MAX_LIVE_CHECKS_PER_CLAIM - 1, state['checks_left']
        )
        self.assertEqual('', self.check().no_result_reason)

    def test_read_with_a_stale_copy_keeps_the_no_result(self):
        # A read loads the check as CHECKING, then the pipeline's note
        # says no result is coming before the read settles it as timed
        # out. The read must not overwrite what the note recorded.
        self.start()
        self.age_checks(LIVE_CHECK_TIMEOUT_SECONDS + 1)
        stale = self.check()
        self.assertEqual(CHECKING, stale.status)
        self.pipeline_posts(status_note(stale.id))
        recorded = self.check()
        self.assertTrue(recorded.no_result_reason)

        claim_live_check_service._resolve(None, self.claim, stale)

        check = self.check()
        self.assertEqual(recorded.no_result_reason, check.no_result_reason)
        self.assertEqual(UNAVAILABLE, check.status)
        self.assertEqual(recorded.no_result_reason, stale.no_result_reason)
        state = self.poll()
        self.assertTrue(state['no_result'])
        self.assertEqual(MAX_LIVE_CHECKS_PER_CLAIM, state['checks_left'])

    def test_read_with_a_stale_copy_keeps_an_emailed_result(self):
        self.start()
        self.age_checks(LIVE_CHECK_TIMEOUT_SECONDS + 1)
        stale = self.check()
        self.pipeline_posts(review_note(review_block([CHECK_ADDRESS])))
        self.assertEqual(NOT_PASSED, self.check().status)

        claim_live_check_service._resolve(None, self.claim, stale)

        check = self.check()
        self.assertEqual(NOT_PASSED, check.status)
        self.assertTrue(check.fixes)
        self.assertEqual(1, len(mail.outbox))

    def test_closed_page_past_its_minute_is_emailed_the_no_result(self):
        # The page was closed, so it never said it gave up and the
        # check is still waiting when the note arrives.
        self.start()
        self.age_checks(LIVE_CHECK_TIMEOUT_SECONDS)

        self.pipeline_posts(status_note(self.check().id))

        self.assertEqual(1, len(mail.outbox))
        email = mail.outbox[0]
        self.assertEqual(NO_RESULT_SUBJECT, email.subject)
        html = email.alternatives[0][0]
        self.assertIn(NO_RESULT_SUBJECT, html)
        self.assertNotIn('needs one more step', html)
        self.assertIsNotNone(self.check().emailed_at)

    def test_failed_sends_are_not_capped_with_the_attempts(self):
        self.trigger.return_value = False
        for _ in range(MAX_LIVE_CHECK_ATTEMPTS):
            self.assertEqual(UNAVAILABLE, self.start()['status'])
        self.trigger.return_value = True

        state = self.start()

        self.assertEqual(CHECKING, state['status'])
        self.assertEqual(
            MAX_LIVE_CHECKS_PER_CLAIM - 1, state['checks_left']
        )

    def test_status_note_is_not_recorded_as_an_ai_decision(self):
        self.start()

        with self.assertNoLogs(
            'api.services.facility_claim_status_service', level='WARNING'
        ):
            self.pipeline_posts(status_note(self.check().id))

        self.claim.refresh_from_db()
        self.assertIsNone(self.claim.ai_decision)

    def test_switch_off_ignores_the_status_note(self):
        self.start()
        check_id = self.check().id

        with override_switch(CLAIM_LIVE_CHECK_SWITCH, active=False):
            self.pipeline_posts(status_note(check_id))

        self.assertEqual('', self.check().no_result_reason)
