import copy
import json
import os
import tempfile
from datetime import timedelta
from io import BytesIO, StringIO
from unittest.mock import MagicMock, patch

from django.contrib.gis.geos import Point
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from waffle.testutils import override_switch

from api.extended_fields import create_extendedfields_for_single_item
from api.helpers.helpers import clean
from api.models import (
    Contributor,
    ExtendedField,
    Facility,
    FacilityList,
    FacilityListItem,
    ListCleaningEvent,
    ListCleaningRun,
    ListCleaningSuggestion,
    Source,
    User,
)
from api.services.list_cleaning import (
    START_FAILED_ERROR,
    SWITCH_NAME,
    apply_run,
    build_payload,
    ingest_result,
    metrics_summary,
    record_decisions,
    refresh_run,
    start_run,
    sweep_run,
)
from api.services.list_cleaning.runners import RunFailed, environment_slug
from api.services.list_cleaning import service as cleaning_service
from api.services.list_cleaning.service import (
    DecisionError,
    build_fixed_csv,
    change_breakdown,
)
from api.serializers.facility.list_cleaning_serializer import serialize_run
from api.services.list_cleaning.stub import run_rules

SAMPLE_RESULT = {
    'file_pass': {
        'mode': 'file_pass', 'row_count': 3,
        'exact_duplicates': [{'keep': 2, 'remove': 4, 'match': 'exact'}],
        'repeated_names': [],
        'header_issues': [],
    },
    'records': [
        {
            'row': 2, 'status': 'auto_corrected',
            'changes': [
                {'field': 'country', 'value': 'VN',
                 'reason': 'country_code'},
                {'field': 'number_of_workers', 'value': '1200',
                 'reason': 'workers_format'},
                {'field': 'address',
                 'value': '36 Tay Thanh Street, Ho Chi Minh City',
                 'reason': 'country_in_address'},
            ],
            'issues': [
                {'code': 'address_too_few', 'severity': 'internal_note',
                 'field': 'address', 'note': 'For the moderator only.'},
            ],
        },
        {
            'row': 3, 'status': 'needs_your_action',
            'changes': [],
            'issues': [
                {'code': 'address_po_box', 'severity': 'must_fix',
                 'field': 'address',
                 'note': 'The address has no street.'},
            ],
        },
        {
            'row': 4, 'status': 'removed', 'changes': [], 'issues': [],
            'removed_reason': 'duplicate', 'duplicate_of': 2,
        },
    ],
    'usage': {'input_tokens': 10, 'output_tokens': 20, 'seconds': 1.5},
    'prompt_version': '01',
}


# What the auto-lists-cleaning state machine returns (OSDEV-3724): the
# prompt's record shape plus, per change or issue, which layer made it;
# per row, flags the model withdrew, suggestions the contract rejected
# and whether its batch ever came back; and per run, the batch counts.
SAMPLE_RESULT_V2 = {
    'list_id': '1',
    'execution': 'list-1-run-9',
    'file_pass': {
        'row_count': 3,
        'exact_duplicates': [{'keep': 2, 'remove': 4, 'match': 'exact'}],
        'repeated_names': [{'name': 'Fairview Knits', 'rows': [2, 3]}],
        'header_issues': [
            {'column': 'Country', 'expected': 'country', 'issue': 'case'},
        ],
    },
    'records': [
        {
            'row': 2, 'status': 'auto_corrected',
            'changes': [
                {'field': 'country', 'value': 'VN',
                 'reason': 'country_code', 'source': 'model'},
                {'field': 'address',
                 'value': '36 Tay Thanh Street, Ho Chi Minh City',
                 'reason': 'whitespace+spelling', 'source': 'rules+model',
                 'rules_value': '36 Tay Thanh Streeet, Ho Chi Minh City'},
            ],
            'issues': [
                {'code': 'repeated_names', 'severity': 'internal_note',
                 'field': 'name', 'note': 'The same name is on row 3.',
                 'source': 'rules'},
            ],
            'withdrawn': [
                {'code': 'unknown_country', 'field': 'country',
                 'resolved_by': 'country_code'},
            ],
            'rejected': [
                {'field': 'name', 'value': 'Other', 'reason': 'spelling',
                 'problem': 'more than one word changed'},
            ],
        },
        {
            'row': 3, 'status': 'needs_your_action',
            'changes': [],
            'issues': [
                {'code': 'pii', 'severity': 'must_fix', 'field': 'name',
                 'note': 'The name looks like a person.',
                 'source': 'rules'},
            ],
            'model_error': True,
        },
        {
            'row': 4, 'status': 'removed', 'changes': [], 'issues': [],
            'removed_reason': 'duplicate', 'duplicate_of': 2,
        },
    ],
    'usage': {'input_tokens': 100, 'output_tokens': 50,
              'cache_creation_input_tokens': 0,
              'cache_read_input_tokens': 0, 'seconds': 12.0},
    'prompt_version': '02',
    'batches': {'total': 2, 'failed': 1},
    'model_errors': 1,
    'degraded': True,
}


def _set_window(run, minutes_left):
    run.review_until = timezone.now() + timedelta(minutes=minutes_left)
    run.save(update_fields=['review_until'])


def _running_run(facility_list, minutes_left):
    """A run out in Step Functions, with the start-time deadline that
    caps how long the list waits for it."""
    return ListCleaningRun.objects.create(
        facility_list=facility_list, runner=ListCleaningRun.STEP_FUNCTIONS,
        status=ListCleaningRun.RUNNING, execution_arn='arn:exec',
        review_until=timezone.now() + timedelta(minutes=minutes_left))


@override_settings(LIST_CLEANING_RUNNER='stub')
@override_switch(SWITCH_NAME, active=True)
class ListCleaningFeedbackTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create(email='owner@example.com')
        self.user.set_password('pw')
        self.user.save()
        self.contributor = Contributor.objects.create(
            admin=self.user, name='Owner',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE)

        self.other_user = User.objects.create(email='other@example.com')
        Contributor.objects.create(
            admin=self.other_user, name='Other',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE)

        self.superuser = User.objects.create(
            email='admin@example.com', is_superuser=True, is_staff=True)
        Contributor.objects.create(
            admin=self.superuser, name='Admin',
            contrib_type=Contributor.OTHER_CONTRIB_TYPE)

        self.list = FacilityList.objects.create(
            header='country,name,address,number_of_workers',
            file_name='list.csv', name='List')
        self.source = Source.objects.create(
            source_type=Source.LIST, facility_list=self.list,
            contributor=self.contributor)
        rows = [
            ('Viet Nam', 'Thanh Cong Textile',
             '36 Tay Thanh Street, Ho Chi Minh City, Vietnam', '1,200'),
            ('Bangladesh', 'ABC Garments', 'PO Box 41, Dhaka', '500'),
            ('Viet Nam', 'Thanh Cong Textile',
             '36 Tay Thanh Street, Ho Chi Minh City, Vietnam', '1,200'),
        ]
        self.items = []
        for idx, (country, name, address, workers) in enumerate(rows):
            self.items.append(FacilityListItem.objects.create(
                source=self.source, row_index=idx,
                raw_data=f'"{country}","{name}","{address}","{workers}"',
                raw_json={'country': country, 'name': name,
                          'address': address,
                          'number_of_workers': workers},
                name=name, address=address, country_code='VN',
                clean_name=clean(name), clean_address=clean(address),
                sector=['Apparel'], status=FacilityListItem.PARSED))

    def url(self, suffix=''):
        return f'/api/facility-lists/{self.list.id}/cleaning/{suffix}'

    # -- trigger and storage ------------------------------------------

    @override_switch(SWITCH_NAME, active=False)
    def test_switch_off_starts_nothing(self):
        self.assertIsNone(start_run(self.list))
        self.assertEqual(ListCleaningRun.objects.count(), 0)

    @override_switch(SWITCH_NAME, active=True)
    def test_stub_run_completes_with_suggestions(self):
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.COMPLETE)
        self.assertEqual(run.runner, ListCleaningRun.STUB)
        codes = set(run.suggestions.values_list('code', flat=True))
        self.assertIn('country_code', codes)
        self.assertIn('address_po_box', codes)
        self.assertIn('duplicate', codes)

    def test_ingest_pre_accepts_silent_codes_but_never_protected_fields(
            self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT)
        ingest_result(run, SAMPLE_RESULT)
        by_field = {
            s.field: s for s in run.suggestions.filter(
                kind=ListCleaningSuggestion.CORRECTION)}
        self.assertEqual(by_field['country'].decision,
                         ListCleaningSuggestion.ACCEPTED)
        self.assertEqual(by_field['country'].original_value, 'Viet Nam')
        self.assertEqual(by_field['number_of_workers'].decision,
                         ListCleaningSuggestion.ACCEPTED)
        self.assertEqual(by_field['address'].decision,
                         ListCleaningSuggestion.PENDING)
        self.assertEqual(run.prompt_version, '01')
        self.assertEqual(run.file_pass['exact_duplicates'][0]['remove'], 4)

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='arn:aws:states:x',
                       ENVIRONMENT='Test')
    @patch('api.services.list_cleaning.runners.boto3')
    def test_step_functions_runner_starts_and_ingests(self, boto3):
        client = MagicMock()
        boto3.session.Session.return_value.client.return_value = client
        client.start_execution.return_value = {'executionArn': 'arn:exec'}
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.RUNNING)
        self.assertEqual(run.execution_arn, 'arn:exec')
        sent = client.start_execution.call_args.kwargs
        self.assertEqual(sent['stateMachineArn'], 'arn:aws:states:x')
        self.assertEqual(sent['name'],
                         f'test-list-{self.list.id}-run-{run.id}')
        payload = json.loads(sent['input'])
        self.assertEqual(payload['list_id'], str(self.list.id))
        self.assertEqual([r['row'] for r in payload['rows']], [2, 3, 4])

        client.describe_execution.return_value = {'status': 'RUNNING'}
        self.assertEqual(refresh_run(run).status, ListCleaningRun.RUNNING)

        client.describe_execution.return_value = {
            'status': 'SUCCEEDED', 'output': json.dumps(SAMPLE_RESULT)}
        self.assertEqual(refresh_run(run).status, ListCleaningRun.COMPLETE)
        self.assertEqual(run.suggestions.count(), 6)

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='arn:aws:states:x',
                       LIST_CLEANING_AWS_REGION='us-east-1',
                       LIST_CLEANING_AWS_PROFILE='local-profile')
    @patch('api.services.list_cleaning.runners.boto3')
    def test_step_functions_clients_use_the_named_profile(self, boto3):
        # docker-compose hands the container MinIO credentials in the
        # AWS_* variables, so the local profile must win over them.
        client = MagicMock()
        boto3.session.Session.return_value.client.return_value = client
        client.start_execution.return_value = {'executionArn': 'arn:exec'}
        start_run(self.list)
        boto3.session.Session.assert_called_with(
            profile_name='local-profile')
        _, kwargs = boto3.session.Session.return_value.client.call_args
        self.assertEqual(kwargs['region_name'], 'us-east-1')
        self.assertEqual(kwargs['config'].read_timeout, 20)
        self.assertEqual(kwargs['config'].retries, {'max_attempts': 2})

    def test_environment_slug_follows_django_env(self):
        # Several environments share one state machine, and Step
        # Functions refuses a repeated execution name on it for 90 days,
        # so the environment is part of every name and inbox key.
        with override_settings(ENVIRONMENT='Pre-prod'):
            self.assertEqual(environment_slug(), 'pre-prod')
        with override_settings(ENVIRONMENT='Local'):
            self.assertEqual(environment_slug(), 'local')
        with override_settings(ENVIRONMENT=''):
            self.assertEqual(environment_slug(), 'unknown')

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='arn:aws:states:x',
                       LIST_CLEANING_AWS_REGION='us-east-1',
                       LIST_CLEANING_ROLE_ARN='arn:aws:iam::1:role/caller',
                       LIST_CLEANING_RESULTS_BUCKET='auto-lists-results',
                       LIST_CLEANING_RESULTS_BUCKET_OWNER='123456789012',
                       ENVIRONMENT='Production')
    @patch('api.services.list_cleaning.runners._assumed',
           {'arn': None, 'credentials': None, 'session': None})
    @patch('api.services.list_cleaning.runners.INLINE_INPUT_LIMIT', 64)
    @patch('api.services.list_cleaning.runners.boto3')
    def test_step_functions_clients_assume_the_caller_role(self, boto3):
        # Staging and production are in another account than the state
        # machine, and Step Functions cannot grant StartExecution across
        # accounts: the app assumes the stack's caller role instead and
        # keeps the temporary credentials until shortly before expiry.
        # Only STS is called as the task role; Step Functions and both S3
        # calls (the inbox upload and the result read) go as the caller.
        own, assumed = MagicMock(name='own'), MagicMock(name='assumed')
        boto3.session.Session.side_effect = (
            lambda **kwargs: assumed if 'aws_session_token' in kwargs
            else own)
        sts, client = own.client.return_value, assumed.client.return_value
        credentials = {
            'AccessKeyId': 'AKIA', 'SecretAccessKey': 'secret',
            'SessionToken': 'token',
            'Expiration': timezone.now() + timedelta(hours=1)}
        sts.assume_role.return_value = {'Credentials': credentials}
        client.start_execution.return_value = {'executionArn': 'arn:exec'}
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.RUNNING, run.error)
        sts.assume_role.assert_called_once_with(
            RoleArn='arn:aws:iam::1:role/caller',
            RoleSessionName='oshub-production-list-cleaning')
        self.assertEqual(
            [call.args[0] for call in own.client.call_args_list], ['sts'])
        boto3.session.Session.assert_any_call(
            aws_access_key_id='AKIA', aws_secret_access_key='secret',
            aws_session_token='token')
        self.assertEqual(
            client.put_object.call_args.kwargs['Key'],
            f'inbox/production/{self.list.id}/run-{run.id}.json')
        self.assertEqual(
            client.start_execution.call_args.kwargs['name'],
            f'production-list-{self.list.id}-run-{run.id}')

        # The credentials, and the session built on them, are reused
        # across polls until they are close to expiry.
        client.describe_execution.return_value = {'status': 'RUNNING'}
        refresh_run(run)
        self.assertEqual(sts.assume_role.call_count, 1)
        self.assertEqual(boto3.session.Session.call_count, 2)

        credentials['Expiration'] = timezone.now() + timedelta(minutes=1)
        sts.assume_role.return_value = {'Credentials': {
            **credentials, 'Expiration': timezone.now() + timedelta(hours=1)}}
        refresh_run(run)
        self.assertEqual(sts.assume_role.call_count, 2)

        client.describe_execution.return_value = {
            'status': 'SUCCEEDED',
            'output': json.dumps({'result_s3': {
                'bucket': 'auto-lists-results', 'key': 'lists/x'}})}
        client.get_object.return_value = {
            'Body': BytesIO(json.dumps(SAMPLE_RESULT).encode('utf-8'))}
        self.assertEqual(refresh_run(run).status, ListCleaningRun.COMPLETE)
        self.assertEqual(client.get_object.call_args.kwargs['Key'],
                         'lists/x')
        self.assertEqual(
            [call.args[0] for call in own.client.call_args_list],
            ['sts', 'sts'])

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='arn:aws:states:x',
                       LIST_CLEANING_RESULTS_BUCKET='auto-lists-results',
                       LIST_CLEANING_RESULTS_BUCKET_OWNER='123456789012',
                       ENVIRONMENT='Test')
    @patch('api.services.list_cleaning.runners.INLINE_INPUT_LIMIT', 64)
    @patch('api.services.list_cleaning.runners.boto3')
    def test_large_list_goes_through_the_inbox(self, boto3):
        # The execution input is capped at 256 KB; past the limit the
        # rows go to the bucket's inbox and the execution gets a pointer.
        client = MagicMock()
        boto3.session.Session.return_value.client.return_value = client
        client.start_execution.return_value = {'executionArn': 'arn:exec'}
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.RUNNING, run.error)
        put = client.put_object.call_args.kwargs
        key = f'inbox/test/{self.list.id}/run-{run.id}.json'
        self.assertEqual(put['Bucket'], 'auto-lists-results')
        self.assertEqual(put['Key'], key)
        self.assertEqual(put['ExpectedBucketOwner'], '123456789012')
        self.assertEqual(len(json.loads(put['Body'])), 3)
        sent = json.loads(client.start_execution.call_args.kwargs['input'])
        self.assertEqual(sent, {
            'list_id': str(self.list.id),
            'rows_s3': {'bucket': 'auto-lists-results', 'key': key}})

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='arn:aws:states:x',
                       LIST_CLEANING_RESULTS_BUCKET='',
                       LIST_CLEANING_RESULTS_BUCKET_OWNER='')
    @patch('api.services.list_cleaning.runners.INLINE_INPUT_LIMIT', 64)
    @patch('api.services.list_cleaning.runners.boto3')
    def test_large_list_without_a_bucket_fails_the_run(self, boto3):
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        self.assertIn('LIST_CLEANING_RESULTS_BUCKET', run.error)
        self.assertFalse(
            boto3.session.Session.return_value.client.return_value
            .start_execution.called)

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='arn:aws:states:x',
                       LIST_CLEANING_RESULTS_BUCKET='auto-lists-results',
                       LIST_CLEANING_RESULTS_BUCKET_OWNER='123456789012')
    @patch('api.services.list_cleaning.runners.boto3')
    def test_result_is_read_from_the_configured_bucket(self, boto3):
        client = MagicMock()
        boto3.session.Session.return_value.client.return_value = client
        client.start_execution.return_value = {'executionArn': 'arn:exec'}
        run = start_run(self.list)

        # A pointer anywhere but the configured bucket is refused.
        client.describe_execution.return_value = {
            'status': 'SUCCEEDED',
            'output': json.dumps({'result_s3': {
                'bucket': 'someone-elses', 'key': 'lists/1/x/result.json'}})}
        run = refresh_run(run)
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        self.assertIn('someone-elses', run.error)
        self.assertFalse(client.get_object.called)

        run = start_run(self.list, force=True)
        client.describe_execution.return_value = {
            'status': 'SUCCEEDED',
            'output': json.dumps({'result_s3': {
                'bucket': 'auto-lists-results',
                'key': 'lists/1/x/result.json'}, 'degraded': True})}
        client.get_object.return_value = {
            'Body': BytesIO(json.dumps(SAMPLE_RESULT_V2).encode())}
        run = refresh_run(run)
        self.assertEqual(run.status, ListCleaningRun.COMPLETE, run.error)
        got = client.get_object.call_args.kwargs
        self.assertEqual(got['Bucket'], 'auto-lists-results')
        self.assertEqual(got['Key'], 'lists/1/x/result.json')
        self.assertEqual(got['ExpectedBucketOwner'], '123456789012')
        self.assertEqual(run.prompt_version, '02')

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='arn:aws:states:x')
    @patch('api.services.list_cleaning.runners.boto3')
    def test_execution_that_did_not_succeed_fails_the_run(self, boto3):
        client = MagicMock()
        boto3.session.Session.return_value.client.return_value = client
        client.start_execution.return_value = {'executionArn': 'arn:exec'}
        run = start_run(self.list)
        client.describe_execution.return_value = {
            'status': 'TIMED_OUT', 'error': 'States.Timeout',
            'cause': 'took too long'}
        run = refresh_run(run)
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        self.assertIn('TIMED_OUT', run.error)
        self.assertEqual(run.closed_reason, ListCleaningRun.FAILED_RUN)

    def test_ingests_the_state_machine_record_shape(self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.STEP_FUNCTIONS,
            review_until=timezone.now() + timedelta(minutes=60))
        with self.assertLogs('api.services.list_cleaning.service',
                             level='WARNING') as logs:
            ingest_result(run, SAMPLE_RESULT_V2)
        self.assertIn('rules-only for 1 rows', logs.output[0])
        self.assertIn('1 of 2 batches failed', logs.output[0])

        by_code = {(s.row_number, s.code): s for s in run.suggestions.all()}
        country = by_code[(2, 'country_code')]
        self.assertEqual(country.extra['source'], 'model')
        self.assertTrue(country.extra['auto'])
        # The flag the model resolved travels with the fix that resolved it.
        self.assertEqual(country.extra['withdrawn'],
                         [{'code': 'unknown_country', 'field': 'country'}])

        address = by_code[(2, 'whitespace+spelling')]
        self.assertEqual(address.extra['source'], 'rules+model')
        self.assertEqual(address.extra['rules_value'],
                         '36 Tay Thanh Streeet, Ho Chi Minh City')
        self.assertEqual(address.decision, ListCleaningSuggestion.PENDING)
        self.assertNotIn('withdrawn', address.extra)

        # Filed for the moderator by the pipeline, shown to the
        # contributor as worth a look here.
        repeated = by_code[(2, 'repeated_names')]
        self.assertEqual(repeated.severity, ListCleaningSuggestion.ADVISORY)
        # The flag says which group the row is in, so the review can
        # show the copies together and offer to keep one; the group's
        # rows are on the run's file_pass, once.
        self.assertEqual(repeated.extra, {
            'source': 'rules',
            'group': {'name': 'Fairview Knits', 'index': 0}})
        self.assertEqual(run.file_pass['repeated_names'],
                         [{'name': 'Fairview Knits', 'rows': [2, 3]}])

        pii = by_code[(3, 'pii')]
        self.assertEqual(pii.severity, ListCleaningSuggestion.MUST_FIX)
        self.assertTrue(pii.extra['model_error'])
        self.assertNotIn('model_error', country.extra)

        self.assertEqual(run.pipeline, {
            'execution': 'list-1-run-9',
            'batches_total': 2,
            'batches_failed': 1,
            'model_error_rows': [3],
            'degraded': True,
            'rejected': 1,
        })
        self.assertEqual(
            run.file_pass['header_issues'][0]['note'],
            'The column "Country" was read as "country"; the template '
            'spells it that way.')
        self.assertEqual(run.usage['seconds'], 12.0)

        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['run']['pipeline']['degraded'])
        self.assertEqual(response.data['run']['pipeline']['model_error_rows'],
                         [3])
        codes = {g['code']: g['severity'] for g in response.data['groups']}
        self.assertEqual(codes['repeated_names'], 'advisory')

    def test_stub_and_import_leave_pipeline_counts_empty(self):
        run = self._ingested_run()
        self.assertEqual(run.pipeline, {
            'execution': '', 'batches_total': 0, 'batches_failed': 0,
            'model_error_rows': [], 'degraded': False, 'rejected': 0})
        self.assertEqual(run.file_pass['header_issues'], [])

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='')
    @patch('api.services.list_cleaning.service.report_error_to_rollbar')
    def test_a_run_that_cannot_start_is_reported(self, rollbar):
        # A configuration gap would otherwise show only as the
        # contributor's fallback screen (OSDEV-3872).
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        rollbar.assert_called_once()
        # The message names the cause only, so Rollbar groups every run
        # that fails this way on one item; the ids are data.
        self.assertEqual(
            rollbar.call_args.kwargs['message'],
            '[List Cleaning] A run failed to start: '
            'LIST_CLEANING_STATE_MACHINE_ARN is not set')
        self.assertEqual(
            rollbar.call_args.kwargs['extra_data'],
            {'run_id': run.id, 'facility_list_id': self.list.id,
             'runner': 'stepfunctions'})

    @override_switch(SWITCH_NAME, active=True)
    @override_settings(LIST_CLEANING_RUNNER='stepfunctions',
                       LIST_CLEANING_STATE_MACHINE_ARN='')
    def test_runner_failure_is_recorded_not_raised(self):
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        self.assertIn('LIST_CLEANING_STATE_MACHINE_ARN', run.error)
        # A failed run has nothing to review, so it must not hold the
        # list for the review window: moderation and a restart go ahead.
        self.assertEqual(run.closed_reason, ListCleaningRun.FAILED_RUN)
        self.assertIsNotNone(run.closed_at)
        self.client.force_login(self.superuser)
        response = self.client.get(self.url())
        self.assertFalse(response.data['window_open'])
        response = self.client.post(
            f'/api/facility-lists/{self.list.id}/approve/',
            {'reason': 'x'}, format='json')
        self.assertNotEqual(response.status_code,
                            status.HTTP_400_BAD_REQUEST, response.data)
        self.list.refresh_from_db()
        self.list.status = FacilityList.PENDING
        self.list.save()
        with override_settings(LIST_CLEANING_RUNNER='stub'):
            response = self.client.post(
                self.url('start/'), {'runner': 'stub'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        self.assertEqual(response.data['run']['status'],
                         ListCleaningRun.COMPLETE)

    # -- API ----------------------------------------------------------

    def _ingested_run(self, minutes_left=60):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, SAMPLE_RESULT)
        if minutes_left != 60:
            # the window is set when the result arrives, so a run whose
            # window has lapsed is backdated after the ingest
            _set_window(run, minutes_left)
        return run

    def test_get_without_run(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data['run'])
        # The parse has written the header (and rows), so the dialog
        # waits for the run, not for the file to be read.
        self.assertEqual(response.data['parse'], 'done')
        self.assertEqual(response.data['parsing_errors'], [])

    # -- the parse, as seen by the dialog (OSDEV-4020) -------------------

    def test_get_reports_a_parse_still_pending(self):
        # The dialog opens as soon as the upload returns, before the
        # parse job has written anything: no header, no rows, no run.
        self.list.header = ''
        self.list.save(update_fields=['header'])
        FacilityListItem.objects.filter(source=self.source).delete()
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertIsNone(response.data['run'])
        self.assertEqual(response.data['parse'], 'pending')
        self.assertEqual(response.data['parsing_errors'], [])

    def test_get_reports_rows_without_a_header_as_parsed(self):
        self.list.header = ''
        self.list.save(update_fields=['header'])
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.data['parse'], 'done')

    def test_get_reports_a_failed_parse_with_its_errors(self):
        # A parse that rejects the file never starts a run; the errors
        # it saved are the ones the list page shows.
        errors = [{
            'message': 'Required Fields are missing: name, address, '
                       'country.',
            'field': 'non_field_errors',
            'type': 'RequiredFieldsMissingError',
        }]
        self.list.header = ''
        self.list.parsing_errors = errors
        self.list.save(update_fields=['header', 'parsing_errors'])
        FacilityListItem.objects.filter(source=self.source).delete()
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertIsNone(response.data['run'])
        self.assertEqual(response.data['parse'], 'failed')
        self.assertEqual(response.data['parsing_errors'], errors)

    def test_get_with_a_run_reports_the_parse_too(self):
        self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.data['run']['status'], 'COMPLETE')
        self.assertEqual(response.data['parse'], 'done')
        self.assertEqual(response.data['parsing_errors'], [])

    @override_switch(SWITCH_NAME, active=True)
    def test_list_level_parse_errors_start_no_run(self):
        from api.facility_actions.processing_facility_list import (
            ProcessingFacilityList,
        )
        from contricleaner.lib.dto.list_dto import ListDTO
        errors = [{'message': 'Required Fields are missing: name, '
                              'address, country.',
                   'field': 'non_field_errors',
                   'type': 'RequiredFieldsMissingError'}]
        self.list.header = ''
        self.list.save(update_fields=['header'])
        FacilityListItem.objects.filter(source=self.source).delete()
        with self.assertLogs('api.facility_actions.processing_facility_list',
                             level='ERROR'):
            ProcessingFacilityList({
                'facility_list': self.list,
                'contri_cleaner_processed_data': ListDTO(
                    rows=[], errors=errors),
                'parsing_started': str(timezone.now()),
            }).process_facility()
        self.list.refresh_from_db()
        self.assertEqual(self.list.parsing_errors, errors)
        self.assertFalse(self.list.cleaning_runs.exists())
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertIsNone(response.data['run'])
        self.assertEqual(response.data['parse'], 'failed')
        self.assertEqual(response.data['parsing_errors'], errors)

    def test_a_successful_parse_clears_errors_from_an_earlier_attempt(self):
        # An operator re-running the parse step on a list that failed
        # before: the old errors must not outlive the parse that
        # succeeded, or the dialog and the list page keep reporting a
        # failure over a list that has rows and a run.
        from api.facility_actions.processing_facility_list import (
            ProcessingFacilityList,
        )
        from contricleaner.lib.dto.list_dto import ListDTO
        from contricleaner.lib.dto.row_dto import RowDTO
        self.list.header = ''
        self.list.parsing_errors = [{
            'message': 'There was an error within your file.',
            'field': 'non_field_errors',
            'type': 'ParsingError'}]
        self.list.save(update_fields=['header', 'parsing_errors'])
        FacilityListItem.objects.filter(source=self.source).delete()
        raw = {'name': 'Mill A', 'address': '', 'country': 'US'}
        # A row-level error keeps the row out of geocoding; the parse
        # itself still succeeded at the list level.
        row = RowDTO(raw_json=raw, name='Mill A', clean_name='mill a',
                     address='', clean_address='', country_code='US',
                     sector=[], fields={}, errors=[{
                         'message': 'Address is required.',
                         'field': 'address', 'type': 'RequiredFieldError'}])
        with patch('api.services.list_cleaning.start_run',
                   return_value=None), \
                self.assertLogs(
                    'api.facility_actions.processing_facility_list',
                    level='ERROR'):
            ProcessingFacilityList({
                'facility_list': self.list,
                'contri_cleaner_processed_data': ListDTO(
                    rows=[row], errors=[]),
                'parsing_started': str(timezone.now()),
            }).process_facility()
        self.list.refresh_from_db()
        self.assertEqual(self.list.parsing_errors, [])
        self.assertEqual(self.list.header, 'name,address,country')
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.data['parse'], 'done')
        self.assertEqual(response.data['parsing_errors'], [])

    def test_contributor_sees_must_fix_and_notes_as_advisory(self):
        # The pipeline's moderator notes reach the contributor as
        # advisory flags they can fix or remove.
        self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        severities = [s['severity'] for row in response.data['rows']
                      for s in row['suggestions'] if s['kind'] == 'ISSUE']
        self.assertEqual(severities, ['advisory', 'must_fix'])
        self.assertEqual(response.data['summary']['rows_must_fix'], 1)
        self.assertEqual(response.data['summary']['corrections_total'], 3)
        self.assertEqual(response.data['summary']['removals'], 1)
        self.assertEqual(response.data['summary']['internal_notes'], 0)
        # the readiness tracker: two silent fixes done, the address fix
        # and the PO Box flag still waiting
        self.assertEqual(response.data['summary']['auto_fixes'], 3)
        self.assertEqual(
            response.data['summary']['fixes_to_review_total'], 1)
        self.assertEqual(
            response.data['summary']['fixes_to_review_decided'], 0)
        self.assertEqual(response.data['summary']['must_fix_total'], 1)

    def test_superuser_sees_the_same_flags(self):
        self._ingested_run()
        self.client.force_login(self.superuser)
        response = self.client.get(self.url())
        severities = sorted(s['severity'] for row in response.data['rows']
                            for s in row['suggestions']
                            if s['kind'] == 'ISSUE')
        self.assertEqual(severities, ['advisory', 'must_fix'])

    def test_a_note_can_be_fixed_or_removed(self):
        run = self._ingested_run()
        note = run.suggestions.get(code='address_too_few')
        self.assertEqual(note.severity, ListCleaningSuggestion.ADVISORY)
        self.client.force_login(self.user)
        response = self.client.post(
            self.url('decisions/'),
            {'decisions': [{'id': note.id, 'decision': 'EDITED',
                            'value': '36 Tay Thanh Street, Tan Phu, '
                                     'Ho Chi Minh City 700000'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        note.refresh_from_db()
        self.assertEqual(note.decision, ListCleaningSuggestion.EDITED)

    def test_other_contributor_gets_404(self):
        self._ingested_run()
        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(self.url()).status_code,
                         status.HTTP_404_NOT_FOUND)

    def test_decisions_are_recorded_per_suggestion_and_applied(self):
        run = self._ingested_run()
        corrections = {
            s.field: s for s in run.suggestions.filter(
                kind=ListCleaningSuggestion.CORRECTION)}
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        self.client.force_login(self.user)

        response = self.client.post(self.url('decisions/'), {
            'decisions': [
                {'id': corrections['country'].id, 'decision': 'REJECTED'},
                {'id': corrections['number_of_workers'].id,
                 'decision': 'EDITED', 'value': '1250'},
                {'id': corrections['address'].id, 'decision': 'ACCEPTED'},
                {'id': removal.id, 'decision': 'ACCEPTED'},
            ]}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        country = ListCleaningSuggestion.objects.get(
            pk=corrections['country'].id)
        self.assertEqual(country.decision, ListCleaningSuggestion.REJECTED)
        self.assertEqual(country.decided_by, self.user)
        # nothing touches the list until the one submission, the
        # automatic fixes included: the typed value, the accepted address
        # fix and the kept-original country all wait for it
        first = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(first.raw_json['number_of_workers'], '1,200')
        self.assertEqual(first.raw_json['country'], 'Viet Nam')
        self.assertEqual(response.data['summary']['corrections_unapplied'],
                         2)
        self.assertEqual(response.data['summary']['changes_unapplied'], 3)
        self.assertTrue(response.data['window_open'])

        response = self.client.post(self.url('submit/'), {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        self.assertEqual(response.data['applied'],
                         {'applied': 3, 'reverted': 0})
        self.assertFalse(response.data['window_open'])
        self.assertEqual(response.data['run']['closed_reason'], 'submitted')

        first.refresh_from_db()
        self.assertEqual(first.raw_json['country'], 'Viet Nam')
        self.assertEqual(first.raw_json['number_of_workers'], '1250')
        self.assertEqual(first.address,
                         '36 Tay Thanh Street, Ho Chi Minh City')
        # the original upload is still recoverable
        self.assertIn('Vietnam', first.raw_data)
        third = FacilityListItem.objects.get(pk=self.items[2].id)
        self.assertEqual(third.status, FacilityListItem.DUPLICATE)
        self.assertEqual(self.list.status, FacilityList.PENDING)
        # the list items page must still load after changes were applied
        response = self.client.get(
            f'/api/facility-lists/{self.list.id}/items/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 3)

        # submitted means submitted: no decision, submission or change
        # of mind is accepted afterwards
        for body in ({'decisions': [{'id': corrections['address'].id,
                                     'decision': 'REJECTED'}]},
                     {'groups': [{'key': 'CORRECTION:country_code:country',
                                  'decision': 'REJECTED'}]}):
            response = self.client.post(
                self.url('decisions/'), body, format='json')
            self.assertEqual(response.status_code,
                             status.HTTP_400_BAD_REQUEST)
            self.assertIn('already been submitted', str(response.data))
        self.assertEqual(
            self.client.post(self.url('submit/'), {}).status_code,
            status.HTTP_400_BAD_REQUEST)
        first.refresh_from_db()
        self.assertEqual(first.address,
                         '36 Tay Thanh Street, Ho Chi Minh City')
        # ...and the submission is on the record
        submitted = run.events.get(kind=ListCleaningEvent.SUBMITTED)
        self.assertFalse(submitted.meta['as_uploaded'])
        self.assertEqual(submitted.meta['applied'], 3)
        self.assertEqual(submitted.meta['rows_removed'], 1)
        self.assertEqual(submitted.meta['row_decisions'], 4)
        # automatic versus through review: the country fix (auto) was
        # turned off, the workers fix (auto) was retyped, the address fix
        # accepted; the duplicate removal is automatic
        self.assertEqual(submitted.meta['auto_offered'], 3)
        self.assertEqual(submitted.meta['auto_applied'], 1)
        self.assertEqual(submitted.meta['auto_turned_off'], 1)
        self.assertEqual(submitted.meta['fixes_offered'], 1)
        self.assertEqual(submitted.meta['fixes_accepted'], 1)
        self.assertEqual(submitted.meta['values_typed'], 1)
        self.assertEqual(submitted.meta['flags_offered'], 1)
        self.assertEqual(submitted.meta['flags_left_as_uploaded'], 1)
        self.assertEqual(submitted.meta['reviewed_changes'], 2)

    def test_flagged_row_cannot_be_accepted_but_can_be_fixed_or_removed(
            self):
        run = self._ingested_run()
        issue = run.suggestions.get(kind=ListCleaningSuggestion.ISSUE,
                                    severity='must_fix')
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': issue.id, 'decision': 'ACCEPTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # fix the flagged address in place, without re-uploading
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': issue.id, 'decision': 'EDITED',
                           'value': '41 Mirpur Road, Dhaka'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        self.assertEqual(response.data['summary']['must_fix_resolved'], 1)
        self.assertEqual(response.data['summary']['must_fix_pending'], 0)
        apply_run(run)
        second = FacilityListItem.objects.get(pk=self.items[1].id)
        self.assertEqual(second.address, '41 Mirpur Road, Dhaka')
        self.assertEqual(second.raw_json['address'], '41 Mirpur Road, Dhaka')

        # change of mind: drop the row instead
        self.client.post(self.url('decisions/'), {
            'decisions': [{'id': issue.id, 'decision': 'REMOVED'}]},
            format='json')
        counts = apply_run(run)
        second.refresh_from_db()
        self.assertEqual(second.status, FacilityListItem.ITEM_REMOVED)
        # the edit was undone and the row dropped
        self.assertEqual(second.address, 'PO Box 41, Dhaka')
        self.assertEqual(counts, {'applied': 1, 'reverted': 1})

        # and back again: leave the row as it was uploaded
        self.client.post(self.url('decisions/'), {
            'decisions': [{'id': issue.id, 'decision': 'REJECTED'}]},
            format='json')
        counts = apply_run(run)
        second.refresh_from_db()
        self.assertEqual(second.status, FacilityListItem.PARSED)
        self.assertEqual(counts, {'applied': 0, 'reverted': 1})

    def test_group_decisions_cover_every_row_of_that_error_type(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        groups = {g['key']: g for g in response.data['groups']}
        key = 'CORRECTION:country_code:country'
        self.assertIn(key, groups)
        self.assertEqual(groups[key]['count'], 1)
        self.assertEqual(groups[key]['accepted'], 1)  # silent code
        self.assertEqual(groups[key]['examples'][0]['corrected_value'],
                         'VN')
        # must-fix flags sort first so the contributor sees them first
        self.assertEqual(response.data['groups'][0]['kind'],
                         ListCleaningSuggestion.ISSUE)

        response = self.client.post(self.url('decisions/'), {
            'groups': [{'key': key, 'decision': 'REJECTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        country = run.suggestions.get(field='country')
        self.assertEqual(country.decision, ListCleaningSuggestion.REJECTED)
        self.assertEqual(country.decided_by, self.user)

        # A row the contributor decided on its own keeps that decision
        # when the rest of its error type is decided as a group.
        name_key = 'CORRECTION:country_in_address:address'
        self.assertIn(name_key, groups)
        name = run.suggestions.get(code='country_in_address')
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': name.id, 'decision': 'EDITED',
                           'value': 'Hand-typed name'}]}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        response = self.client.post(self.url('decisions/'), {
            'groups': [{'key': name_key, 'decision': 'REJECTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        name.refresh_from_db()
        self.assertEqual(name.decision, ListCleaningSuggestion.EDITED)
        self.assertEqual(name.decided_value, 'Hand-typed name')
        groups = {g['key']: g for g in response.data['groups']}
        self.assertEqual(groups[name_key]['by_row'], 1)
        self.assertEqual(groups[name_key]['edited'], 1)
        # ...but a group decision can be overridden by a later one.
        country.refresh_from_db()
        self.assertFalse(country.extra.get('by_row'))
        # A reset puts the row-by-row rows back to undecided, after which
        # the group buttons cover them again.
        response = self.client.post(self.url('decisions/'), {
            'groups': [{'key': name_key, 'reset': True},
                       {'key': name_key, 'decision': 'REJECTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        name.refresh_from_db()
        self.assertEqual(name.decision, ListCleaningSuggestion.REJECTED)
        self.assertEqual(name.decided_value, '')
        self.assertFalse(name.extra.get('by_row'))
        groups = {g['key']: g for g in response.data['groups']}
        self.assertEqual(groups[name_key]['by_row'], 0)

        for bad in ({'key': 'nope', 'decision': 'ACCEPTED'},
                    {'key': key, 'decision': 'EDITED'}):
            response = self.client.post(self.url('decisions/'), {
                'groups': [bad]}, format='json')
            self.assertEqual(response.status_code,
                             status.HTTP_400_BAD_REQUEST, bad)

    def test_fixed_list_download_puts_removed_rows_last_with_a_tag(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        self.client.post(self.url('decisions/'), {'decisions': [
            {'id': removal.id, 'decision': 'ACCEPTED'}]}, format='json')
        self.client.post(self.url('submit/'), {}, format='json')

        response = self.client.get(self.url('download/'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'text/csv')
        self.assertIn('-fixed.csv', response['Content-Disposition'])
        lines = response.content.decode('utf-8').splitlines()
        # every column is followed by the value as it was uploaded
        self.assertEqual(
            lines[0],
            'country,country (as uploaded),name,name (as uploaded),'
            'address,address (as uploaded),number_of_workers,'
            'number_of_workers (as uploaded),os_hub_cleaning')
        self.assertEqual(len(lines), 4)
        # the accepted worker-count fix is in the file beside the
        # uploaded value, the row order kept
        self.assertTrue(lines[1].startswith(
            'VN,Viet Nam,Thanh Cong Textile,Thanh Cong Textile,'))
        self.assertIn(',1200,"1,200",', lines[1])
        self.assertTrue(lines[2].startswith('Bangladesh,Bangladesh,'))
        self.assertTrue(lines[3].endswith(',removed: duplicate of row 2'))

    def test_decisions_blocked_once_list_is_not_pending(self):
        run = self._ingested_run()
        self.list.status = FacilityList.APPROVED
        self.list.save()
        suggestion = run.suggestions.filter(
            kind=ListCleaningSuggestion.CORRECTION).first()
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': suggestion.id, 'decision': 'ACCEPTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            self.client.post(self.url('submit/'), {}).status_code,
            status.HTTP_400_BAD_REQUEST)

    def test_summary_counts_rows_the_parser_could_not_read(self):
        # An unread row never produces a suggestion, so it cannot raise
        # changes_applied; the summary counts it on its own so the
        # download that tags it can still be offered.
        FacilityListItem.objects.create(
            source=self.source, row_index=3,
            raw_data='"Bangladesh","Broken row"', raw_json={},
            sector=[], status=FacilityListItem.ERROR_PARSING)
        self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['summary']['rows_total'], 4)
        self.assertEqual(response.data['summary']['rows_unread'], 1)
        self.assertEqual(response.data['summary']['rows_duplicate'], 0)
        self.assertEqual(response.data['summary']['changes_applied'], 0)

    def test_summary_counts_rows_the_parser_dropped_at_upload(self):
        # An exact repeat the parser dropped is tagged in the CSV even
        # when the window lapses with nothing applied, so the summary
        # counts it on its own.
        self.items[2].status = FacilityListItem.DUPLICATE
        self.items[2].save()
        self._ingested_run(minutes_left=-1)
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['run']['closed_reason'], 'lapsed')
        self.assertEqual(response.data['summary']['changes_applied'], 0)
        self.assertEqual(response.data['summary']['rows_duplicate'], 1)

    def test_lapsed_window_never_opened_sends_the_list_as_uploaded(self):
        run = self._ingested_run(minutes_left=-1)
        self.client.force_login(self.user)
        # noticed lazily on the next read, no scheduler needed
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['window_open'])
        self.assertEqual(response.data['seconds_left'], 0)
        self.assertEqual(response.data['run']['closed_reason'], 'lapsed')
        self.assertEqual(response.data['summary']['changes_applied'], 0)
        run.refresh_from_db()
        lapsed = run.events.get(kind=ListCleaningEvent.LAPSED)
        self.assertFalse(lapsed.meta['opened'])
        self.assertEqual(lapsed.meta['applied'], 0)
        # nothing was decided, so nothing was applied, not even the
        # silent fixes
        first = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(first.raw_json['number_of_workers'], '1,200')
        third = FacilityListItem.objects.get(pk=self.items[2].id)
        self.assertEqual(third.status, FacilityListItem.PARSED)
        # and nothing can be changed any more
        suggestion = run.suggestions.filter(
            kind=ListCleaningSuggestion.CORRECTION).first()
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': suggestion.id, 'decision': 'ACCEPTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('has closed', str(response.data))
        self.assertEqual(
            self.client.post(self.url('submit/'), {}).status_code,
            status.HTTP_400_BAD_REQUEST)

    def test_lapsed_window_after_opening_applies_what_was_decided(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        self.client.post(self.url('events/'), {'kind': 'opened'},
                         format='json')
        # the contributor removes the duplicate row and turns off one
        # automatic fix, then walks away without submitting
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        workers = run.suggestions.get(field='number_of_workers')
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': removal.id, 'decision': 'ACCEPTED'},
                          {'id': workers.id, 'decision': 'REJECTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        run.review_until = timezone.now() - timedelta(minutes=1)
        run.save(update_fields=['review_until'])

        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['window_open'])
        self.assertEqual(response.data['run']['closed_reason'], 'lapsed')
        # what was decided went on: the other automatic fix they saw and
        # the removal; the fix they turned off, the address fix (never
        # pre-accepted) and the flag did not
        self.assertEqual(response.data['summary']['changes_applied'], 2)
        first = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(first.raw_json['number_of_workers'], '1,200')
        self.assertEqual(first.raw_json['country'], 'VN')
        self.assertEqual(first.raw_json['address'],
                         self.items[0].raw_json['address'])
        third = FacilityListItem.objects.get(pk=self.items[2].id)
        self.assertEqual(third.status, FacilityListItem.DUPLICATE)
        run.refresh_from_db()
        self.assertIsNotNone(run.applied_at)
        self.assertIsNone(run.submitted_at)
        lapsed = run.events.get(kind=ListCleaningEvent.LAPSED)
        self.assertTrue(lapsed.meta['opened'])
        self.assertEqual(lapsed.meta['applied'], 2)
        # the duplicate removal is pre-accepted too, so it counts as
        # automatic beside the country fix
        self.assertEqual(lapsed.meta['auto_applied'], 2)
        self.assertEqual(lapsed.meta['auto_turned_off'], 1)
        # a second read finds it closed and applies nothing twice
        response = self.client.get(self.url())
        self.assertEqual(response.data['summary']['changes_applied'], 2)
        self.assertEqual(
            run.events.filter(kind=ListCleaningEvent.LAPSED).count(), 1)
        # and nothing can be changed any more
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': workers.id, 'decision': 'ACCEPTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('had been decided', str(response.data))

    def test_submit_as_uploaded_applies_nothing_but_closes(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.post(
            self.url('submit/'), {'as_uploaded': True}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        self.assertEqual(response.data['applied'],
                         {'applied': 0, 'reverted': 0})
        run.refresh_from_db()
        self.assertEqual(run.closed_reason, ListCleaningRun.SUBMITTED)
        self.assertIsNotNone(run.submitted_at)
        first = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(first.raw_json['number_of_workers'], '1,200')
        self.assertTrue(
            run.events.get(kind=ListCleaningEvent.SUBMITTED)
            .meta['as_uploaded'])

    # -- extended fields follow the corrected row ----------------------

    def _workers_field(self, item):
        return ExtendedField.objects.get(
            facility_list_item=item,
            field_name=ExtendedField.NUMBER_OF_WORKERS)

    def _parse_like_upload(self):
        """Give the fixture items what parse would have derived."""
        for item in self.items:
            create_extendedfields_for_single_item(item, item.raw_json)

    def test_submit_rederives_extended_fields_from_corrected_values(self):
        self._parse_like_upload()
        first = self.items[0]
        # already matched before the contributor finished reviewing
        facility = Facility.objects.create(
            name=first.name, address=first.address, country_code='VN',
            location=Point(0, 0), created_from=first)
        first.facility = facility
        first.status = FacilityListItem.MATCHED
        first.save()
        for field in ExtendedField.objects.filter(facility_list_item=first):
            field.facility = facility
            field.save()
        self.assertEqual(self._workers_field(first).value,
                         {'min': 1200, 'max': 1200})
        before = facility.updated_at

        run = self._ingested_run()
        workers = run.suggestions.get(
            field='number_of_workers', kind=ListCleaningSuggestion.CORRECTION)
        record_decisions(
            run,
            [{'id': workers.id, 'decision': ListCleaningSuggestion.EDITED,
              'value': '1250'}],
            self.user)
        self.client.force_login(self.user)
        response = self.client.post(self.url('submit/'), {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)

        field = self._workers_field(first)
        self.assertEqual(field.value, {'min': 1250, 'max': 1250})
        self.assertEqual(field.facility_id, facility.id)
        # bulk_create sends no post_save, so the signal that stamps
        # origin_source on the upload path never runs for these rows
        self.assertFalse(ExtendedField.objects.filter(
            facility_list_item__source=self.source,
            origin_source__isnull=True).exists())
        self.assertEqual(field.origin_source, 'os_hub')
        facility.refresh_from_db()
        self.assertGreater(facility.updated_at, before)
        first.refresh_from_db()
        self.assertEqual(first.sector, ['Unspecified'])

    def test_removed_row_loses_its_extended_fields(self):
        self._parse_like_upload()
        duplicate = self.items[2]
        self.assertTrue(ExtendedField.objects.filter(
            facility_list_item=duplicate).exists())
        self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.post(self.url('submit/'), {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        duplicate.refresh_from_db()
        self.assertEqual(duplicate.status, FacilityListItem.DUPLICATE)
        self.assertFalse(ExtendedField.objects.filter(
            facility_list_item=duplicate).exists())

    def test_submit_as_uploaded_leaves_extended_fields_alone(self):
        self._parse_like_upload()
        ids = set(ExtendedField.objects.values_list('id', flat=True))
        self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.post(
            self.url('submit/'), {'as_uploaded': True}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            set(ExtendedField.objects.values_list('id', flat=True)), ids)

    # -- review follow-ups ---------------------------------------------

    def test_clean_result_closes_the_window_at_once(self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, {'records': [], 'file_pass': {}})
        run.refresh_from_db()
        self.assertEqual(run.status, ListCleaningRun.COMPLETE)
        self.assertEqual(run.closed_reason, ListCleaningRun.CLEAN)
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertFalse(response.data['window_open'])
        # moderation is not held up by a review with nothing in it
        self.client.force_login(self.superuser)
        response = self.client.post(
            f'/api/facility-lists/{self.list.id}/approve/',
            {'reason': 'x'}, format='json')
        self.assertNotEqual(response.status_code,
                            status.HTTP_400_BAD_REQUEST, response.data)

    def test_a_note_alone_opens_the_review(self):
        # A pipeline note is now something the contributor can act on,
        # so a list whose only finding is a note still gets its review.
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, {'records': [{
            'row': 2, 'status': 'needs_your_action', 'changes': [],
            'issues': [{'code': 'address_too_few',
                        'severity': 'internal_note', 'field': 'address',
                        'note': 'Only a city, no street.'}],
        }], 'file_pass': {}})
        run.refresh_from_db()
        self.assertEqual(run.suggestions.count(), 1)
        self.assertIsNone(run.closed_at)
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertTrue(response.data['window_open'])
        self.assertEqual(
            [s['severity'] for s in response.data['rows'][0]['suggestions']],
            ['advisory'])

    def test_parser_duplicate_is_shown_but_cannot_be_put_back(self):
        # The parser dropped the exact repeat at upload, before the
        # pipeline ran; restoring it would only give two identical rows.
        self.items[2].status = FacilityListItem.DUPLICATE
        self.items[2].save()
        run = self._ingested_run()
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        self.assertTrue(removal.extra['parser_removed'])
        self.assertIn('removed automatically', removal.note)
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': removal.id, 'decision': 'REJECTED'}]},
            format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        self.assertIn('cannot be put back', str(response.data))
        # a group decision on the duplicate type leaves it alone
        response = self.client.post(self.url('decisions/'), {
            'groups': [{'key': 'REMOVAL:duplicate:row',
                        'decision': 'REJECTED'}]}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        removal.refresh_from_db()
        self.assertEqual(removal.decision, ListCleaningSuggestion.ACCEPTED)
        groups = {g['key']: g for g in response.data['groups']}
        self.assertEqual(groups['REMOVAL:duplicate:row']['fixed'], 1)
        response = self.client.post(self.url('submit/'), {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        self.items[2].refresh_from_db()
        self.assertEqual(self.items[2].status, FacilityListItem.DUPLICATE)
        self.assertIn('removed: duplicate of row 2', build_fixed_csv(run))

    # -- OSDEV-3935: the parser's duplicates and the pipeline's ----------
    # Rows 2 and 4 of the fixture are the same facility. The parser keeps
    # the first copy and drops the later one before any run starts.

    def _drop_row_4_at_parse(self):
        self.items[2].status = FacilityListItem.DUPLICATE
        self.items[2].save()

    def _ingest(self, records, exact_duplicates=None):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        result = copy.deepcopy(SAMPLE_RESULT)
        result['records'] = records
        if exact_duplicates is not None:
            result['file_pass']['exact_duplicates'] = exact_duplicates
        ingest_result(run, result)
        return run

    def test_payload_marks_the_rows_the_parser_dropped(self):
        self._drop_row_4_at_parse()
        by_row = {r['row']: r for r in build_payload(self.list)['rows']}
        self.assertEqual(by_row[4]['platform'],
                         {'removed_reason': 'duplicate', 'duplicate_of': 2})
        self.assertNotIn('platform', by_row[2])
        self.assertNotIn('platform', by_row[3])
        # set after the uploaded columns, like `row`
        self.assertEqual(list(by_row[4])[-2:], ['row', 'platform'])

    def test_parser_duplicates_use_the_parsers_own_key(self):
        # "Co-op" and "Coop" are one key to the parser (clean() deletes
        # hyphens), whatever the pipeline's key would say; a row in
        # DUPLICATE status that no earlier row matches has no pointer.
        self.items[0].name = 'Co-op Textile'
        self.items[0].clean_name = clean('Co-op Textile')
        self.items[0].save()
        self.items[2].name = 'Coop Textile'
        self.items[2].clean_name = clean('Coop Textile')
        self.items[2].status = FacilityListItem.DUPLICATE
        self.items[2].save()
        self.items[1].status = FacilityListItem.DUPLICATE
        self.items[1].save()
        items = FacilityListItem.objects.filter(
            source=self.source).order_by('row_index')
        self.assertEqual(cleaning_service.parser_duplicates(items),
                         {3: None, 4: 2})
        rows = build_payload(self.list)['rows']
        self.assertEqual(rows[1]['platform'],
                         {'removed_reason': 'duplicate', 'duplicate_of': None})

    def test_parser_duplicates_reproduces_what_the_parser_dropped(self):
        # The real upload path: ContriCleaner parses the file and
        # ProcessingFacilityList drops the exact repeats. Row 3 repeats
        # row 2 exactly; row 4 differs only by a hyphen, which the
        # parser's key deletes; row 6 repeats row 5; row 7 differs from
        # row 5 by a period, which the key keeps. Rows 3, 4 and 6 go.
        from api.facility_actions.processing_facility_list import (
            ProcessingFacilityList,
        )
        from contricleaner.lib.contri_cleaner import ContriCleaner
        from contricleaner.tests.os_id_lookup_mock import OSIDLookupMock
        from contricleaner.tests.sector_cache_mock import SectorCacheMock
        FacilityListItem.objects.filter(source=self.source).delete()
        uploaded = SimpleUploadedFile('list.csv', (
            'country,name,address,sector\n'
            'VN,Co-op Textile,36 Tay Thanh Street,Apparel\n'
            'VN,Co-op Textile,36 Tay Thanh Street,Apparel\n'
            'VN,Coop Textile,36 Tay Thanh Street,Apparel\n'
            'BD,ABC Garments Ltd.,41 Mirpur Road,Apparel\n'
            'BD,ABC Garments Ltd.,41 Mirpur Road,Apparel\n'
            'BD,ABC Garments Ltd,41 Mirpur Road,Apparel\n').encode())
        data = ContriCleaner(
            uploaded, SectorCacheMock(), OSIDLookupMock()).process_data()
        ProcessingFacilityList({
            'facility_list': self.list,
            'contri_cleaner_processed_data': data,
            'parsing_started': str(timezone.now())}).process_facility()
        items = list(FacilityListItem.objects.filter(
            source=self.source).order_by('row_index'))
        self.assertEqual(
            [i.status for i in items],
            [FacilityListItem.PARSED, FacilityListItem.DUPLICATE,
             FacilityListItem.DUPLICATE, FacilityListItem.PARSED,
             FacilityListItem.DUPLICATE, FacilityListItem.PARSED])
        self.assertTrue(all(i.clean_name and i.clean_address
                            for i in items))
        self.assertEqual(cleaning_service.parser_duplicates(items),
                         {3: 2, 4: 2, 6: 5})
        by_row = {r['row']: r for r in build_payload(self.list)['rows']}
        self.assertEqual(
            {n: r.get('platform', {}).get('duplicate_of')
             for n, r in by_row.items()},
            {2: None, 3: 2, 4: 2, 5: None, 6: 5, 7: None})

    def test_an_uploaded_column_called_platform_is_not_a_removal(self):
        # The marker is the payload's, set last like `row`: a kept row's
        # column of that name is a string the stub never reads as a
        # removal, a dropped row's is replaced by the marker, and the
        # stub leaves the name out of the header it checks.
        for item in self.items:
            item.raw_json = {**item.raw_json, 'platform': 'duplicate'}
            item.save(update_fields=['raw_json'])
        self._drop_row_4_at_parse()
        rows = build_payload(self.list)['rows']
        self.assertEqual(rows[0]['platform'], 'duplicate')
        self.assertEqual(rows[2]['platform'],
                         {'removed_reason': 'duplicate', 'duplicate_of': 2})
        result = run_rules({'rows': rows})
        by_row = {r['row']: r for r in result['records']}
        self.assertNotEqual(by_row[2]['status'], 'removed')
        self.assertNotEqual(by_row[3]['status'], 'removed')
        self.assertEqual((by_row[4]['status'], by_row[4]['source']),
                         ('removed', 'platform'))
        self.assertEqual(result['file_pass']['header_issues'], [])

    def test_two_rows_removed_in_favour_of_each_other_keep_the_first(self):
        # An incoherent result: row 2 removed as a repeat of row 3 and
        # row 3 as a repeat of row 2. Honouring both would lose every
        # copy. The first copy stays, as the parser would keep it, and
        # row 3 is removed in its favour; row 4, pointing at 2, keeps
        # its removal.
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[0].update(status='removed', removed_reason='duplicate',
                          duplicate_of=3)
        records[1].update(status='removed', removed_reason='duplicate',
                          duplicate_of=2)
        with self.assertLogs('api.services.list_cleaning.service',
                             level='WARNING') as logs:
            run = self._ingest(records, exact_duplicates=[
                {'keep': 3, 'remove': 2, 'match': 'exact'},
                {'keep': 2, 'remove': 3, 'match': 'exact'},
                {'keep': 2, 'remove': 4, 'match': 'exact'}])
        removals = {s.row_number: s for s in run.suggestions.filter(
            kind=ListCleaningSuggestion.REMOVAL)}
        self.assertEqual(set(removals), {3, 4})
        self.assertEqual(removals[3].extra['duplicate_of'], 2)
        self.assertIn('repeats row 2', removals[3].note)
        self.assertEqual(removals[4].extra['duplicate_of'], 2)
        self.assertEqual(run.file_pass['exact_duplicates'], [
            {'keep': 2, 'remove': 3, 'match': 'exact'},
            {'keep': 2, 'remove': 4, 'match': 'exact'}])
        self.assertTrue(any('Row 2:' in line and 'the row stays' in line
                            for line in logs.output))

    def test_a_row_removed_in_favour_of_a_blank_row_stays(self):
        # Row 2 removed as a repeat of row 3, which the result removes
        # as blank: no copy of row 2 would be left, so it stays. Row 4,
        # which the parser dropped as a copy of row 2, still points at
        # it, since row 2 stays.
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[0].update(status='removed', removed_reason='duplicate',
                          duplicate_of=3)
        records[1] = {'row': 3, 'status': 'removed', 'changes': [],
                      'issues': [], 'removed_reason': 'empty'}
        run = self._ingest(records, exact_duplicates=[
            {'keep': 3, 'remove': 2, 'match': 'exact'}])
        removals = {s.row_number: s for s in run.suggestions.filter(
            kind=ListCleaningSuggestion.REMOVAL)}
        self.assertEqual(set(removals), {3, 4})
        self.assertEqual(removals[3].code, 'empty')
        self.assertEqual(removals[4].extra['duplicate_of'], 2)
        self.assertEqual(run.file_pass['exact_duplicates'], [
            {'keep': 2, 'remove': 4, 'match': 'exact', 'source': 'platform'}])

    def test_a_dropped_row_is_never_another_dropped_rows_survivor(self):
        # The review corrected the kept row 2, so its key changed; rows 3
        # and 4, dropped as its copies, still carry the old key. On a
        # restart neither has a survivor: row 4 must not point at row 3.
        self.items[1].name = self.items[0].name
        self.items[1].clean_name = self.items[0].clean_name
        self.items[1].address = self.items[0].address
        self.items[1].clean_address = self.items[0].clean_address
        self.items[1].status = FacilityListItem.DUPLICATE
        self.items[1].save()
        self.items[2].status = FacilityListItem.DUPLICATE
        self.items[2].save()
        self.items[0].name = 'Thanh Cong Textile Joint Stock Co'
        self.items[0].clean_name = clean(self.items[0].name)
        self.items[0].save()
        items = FacilityListItem.objects.filter(
            source=self.source).order_by('row_index')
        self.assertEqual(cleaning_service.parser_duplicates(items),
                         {3: None, 4: None})

    def test_the_guard_protects_a_kept_row_that_moved_past_parsing(self):
        # A restart after matching sends the kept row 2 again, now
        # MATCHED. A pipeline not told what the parser dropped prefers
        # row 4; the guard must still keep row 2.
        self._drop_row_4_at_parse()
        self.items[0].status = FacilityListItem.MATCHED
        self.items[0].save()
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[0].update(status='removed', removed_reason='duplicate',
                          duplicate_of=4)
        records[2] = {'row': 4, 'status': 'unchanged', 'changes': [],
                      'issues': []}
        run = self._ingest(records, exact_duplicates=[
            {'keep': 4, 'remove': 2, 'match': 'exact'}])
        removals = {s.row_number: s for s in run.suggestions.filter(
            kind=ListCleaningSuggestion.REMOVAL)}
        self.assertEqual(set(removals), {4})
        self.assertEqual(removals[4].extra['duplicate_of'], 2)

    def test_an_echoed_platform_removal_is_shown_as_removed_at_upload(self):
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[2]['source'] = 'platform'
        run = self._ingest(records)
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        self.assertEqual(removal.row_number, 4)
        self.assertTrue(removal.extra['parser_removed'])
        self.assertEqual(removal.extra['source'], 'platform')
        self.assertEqual(removal.extra['duplicate_of'], 2)
        self.assertIn('removed automatically', removal.note)

    def test_a_pipeline_preferring_the_dropped_copy_cannot_remove_the_kept_one(
            self):
        # A pipeline not told what the parser kept prefers the fuller row
        # 4 and removes row 2. Row 4 is already gone: honouring that would
        # remove both copies. Row 2 stays with its corrections, and row 4
        # gets the removal the review can show.
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[0].update(status='removed', removed_reason='duplicate',
                          duplicate_of=4)
        records[2] = {'row': 4, 'status': 'unchanged', 'changes': [],
                      'issues': []}
        run = self._ingest(records, exact_duplicates=[
            {'keep': 4, 'remove': 2, 'match': 'exact'}])
        removals = {s.row_number: s for s in run.suggestions.filter(
            kind=ListCleaningSuggestion.REMOVAL)}
        self.assertEqual(set(removals), {4})
        self.assertTrue(removals[4].extra['parser_removed'])
        self.assertEqual(removals[4].extra['duplicate_of'], 2)
        self.assertEqual(removals[4].extra['source'], 'platform')
        self.assertTrue(run.suggestions.filter(
            row_number=2, kind=ListCleaningSuggestion.CORRECTION).exists())
        # the pair the guard refused is replaced by the platform's
        self.assertEqual(run.file_pass['exact_duplicates'], [
            {'keep': 2, 'remove': 4, 'match': 'exact', 'source': 'platform'}])
        self.client.force_login(self.user)
        response = self.client.post(self.url('submit/'), {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        for item in self.items:
            item.refresh_from_db()
        self.assertEqual([i.status for i in self.items],
                         [FacilityListItem.PARSED, FacilityListItem.PARSED,
                          FacilityListItem.DUPLICATE])
        lines = build_fixed_csv(run).splitlines()
        self.assertNotIn('removed', lines[1])
        self.assertTrue(lines[3].endswith(',removed: duplicate of row 2'))

    def test_flags_on_a_row_the_parser_dropped_are_not_kept(self):
        # A pipeline not told what the parser dropped judged row 4 as
        # live and sent a correction and a flag for it. The row is not in
        # the list, so neither is kept: its one suggestion is the removal.
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[2] = {
            'row': 4, 'status': 'needs_your_action',
            'changes': [{'field': 'number_of_workers', 'value': '1200',
                         'reason': 'workers_format'}],
            'issues': [{'code': 'address_too_few', 'severity': 'advisory',
                        'field': 'address', 'note': 'Too few parts.'}]}
        run = self._ingest(records)
        row_4 = list(run.suggestions.filter(row_number=4))
        self.assertEqual([s.kind for s in row_4],
                         [ListCleaningSuggestion.REMOVAL])
        self.assertEqual(row_4[0].extra['duplicate_of'], 2)
        self.assertTrue(row_4[0].extra['parser_removed'])

    def test_a_removal_pointing_at_a_dropped_row_falls_back_to_the_parsers(
            self):
        # Three copies: the parser kept 2 and dropped 4 and 5. A pipeline
        # not told so kept the fuller 4, removing 2 and 5 in its favour.
        # Row 2 stays (the guard), row 4 gets its removal added, and row
        # 5's removal points at 2, the copy the parser kept, not at the
        # dropped 4.
        self._drop_row_4_at_parse()
        FacilityListItem.objects.create(
            source=self.source, row_index=3,
            raw_data=self.items[0].raw_data, raw_json=self.items[0].raw_json,
            name=self.items[0].name, address=self.items[0].address,
            clean_name=self.items[0].clean_name,
            clean_address=self.items[0].clean_address,
            country_code='VN', sector=['Apparel'],
            status=FacilityListItem.DUPLICATE)
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[0].update(status='removed', removed_reason='duplicate',
                          duplicate_of=4)
        records[2] = {'row': 4, 'status': 'unchanged', 'changes': [],
                      'issues': []}
        records.append({'row': 5, 'status': 'removed', 'changes': [],
                        'issues': [], 'removed_reason': 'duplicate',
                        'duplicate_of': 4})
        run = self._ingest(records, exact_duplicates=[
            {'keep': 4, 'remove': 2, 'match': 'exact'},
            {'keep': 4, 'remove': 5, 'match': 'exact'}])
        removals = {s.row_number: s for s in run.suggestions.filter(
            kind=ListCleaningSuggestion.REMOVAL)}
        self.assertEqual(set(removals), {4, 5})
        for n in (4, 5):
            self.assertEqual(removals[n].extra['duplicate_of'], 2, n)
            self.assertEqual(removals[n].extra['source'], 'platform', n)
            self.assertTrue(removals[n].extra['parser_removed'], n)
        self.assertIn('repeats row 2', removals[5].note)
        self.assertEqual(run.file_pass['exact_duplicates'], [
            {'keep': 2, 'remove': 5, 'match': 'exact'},
            {'keep': 2, 'remove': 4, 'match': 'exact', 'source': 'platform'}])

    def test_a_pair_takes_its_kept_row_from_the_stored_removal(self):
        # The result paired the dropped row 4 with the live row 3 (its
        # own, broader key) but sent no record for it. The removal added
        # for row 4 points at row 2, the copy the parser kept, and the
        # stored pair says the same.
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])[:2]
        run = self._ingest(records, exact_duplicates=[
            {'keep': 3, 'remove': 4, 'match': 'exact'}])
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        self.assertEqual((removal.row_number, removal.extra['duplicate_of']),
                         (4, 2))
        self.assertEqual(run.file_pass['exact_duplicates'],
                         [{'keep': 2, 'remove': 4, 'match': 'exact'}])

    def test_a_platform_removal_follows_the_runs_removal_of_the_kept_row(
            self):
        # The run removes the copy the parser kept, row 2, in favour of
        # the fuller row 3, and sends nothing for the dropped row 4. Row
        # 4's removal points at the row that stays, 3, not at 2; its
        # pair says so too.
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])[:2]
        records[0].update(status='removed', removed_reason='duplicate',
                          duplicate_of=3)
        run = self._ingest(records, exact_duplicates=[
            {'keep': 3, 'remove': 2, 'match': 'exact'}])
        removals = {s.row_number: s for s in run.suggestions.filter(
            kind=ListCleaningSuggestion.REMOVAL)}
        self.assertEqual(set(removals), {2, 4})
        self.assertEqual(removals[4].extra['duplicate_of'], 3)
        self.assertIn('repeats row 3', removals[4].note)
        self.assertIn('removed automatically', removals[4].note)
        self.assertEqual(run.file_pass['exact_duplicates'], [
            {'keep': 3, 'remove': 2, 'match': 'exact'},
            {'keep': 3, 'remove': 4, 'match': 'exact', 'source': 'platform'}])
        lines = build_fixed_csv(run).splitlines()
        self.assertTrue(lines[3].endswith(',removed: duplicate of row 3'))

    def test_a_platform_removal_loses_its_pointer_when_the_kept_row_is_blank(
            self):
        # The run removes the copy the parser kept as a blank row, with
        # no survivor; the dropped copy's removal then has no pointer and
        # makes no pair.
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])[:2]
        records[0] = {'row': 2, 'status': 'removed', 'changes': [],
                      'issues': [], 'removed_reason': 'empty'}
        run = self._ingest(records, exact_duplicates=[])
        removal = run.suggestions.get(
            row_number=4, kind=ListCleaningSuggestion.REMOVAL)
        self.assertIsNone(removal.extra['duplicate_of'])
        self.assertIn('repeats another row', removal.note)
        self.assertEqual(run.file_pass['exact_duplicates'], [])

    def test_an_older_pipelines_removal_of_a_dropped_row_is_the_platforms(
            self):
        # A pipeline not told what the parser dropped found the pair
        # itself and calls the removal its rules'; stored, it is the
        # platform's, whichever layer repeated it.
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[2]['source'] = 'rules'
        run = self._ingest(records)
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        self.assertEqual(removal.row_number, 4)
        self.assertTrue(removal.extra['parser_removed'])
        self.assertEqual(removal.extra['source'], 'platform')

    def test_a_row_only_the_parser_caught_is_shown_and_tagged(self):
        # The pipeline did not see rows 2 and 4 as a pair at all.
        self._drop_row_4_at_parse()
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[2] = {'row': 4, 'status': 'unchanged', 'changes': [],
                      'issues': []}
        run = self._ingest(records, exact_duplicates=[])
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        self.assertEqual(
            (removal.row_number, removal.extra['duplicate_of'],
             removal.extra['source'], removal.decision),
            (4, 2, 'platform', ListCleaningSuggestion.ACCEPTED))
        self.assertTrue(removal.extra['parser_removed'])
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': removal.id, 'decision': 'REJECTED'}]},
            format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        lines = build_fixed_csv(run).splitlines()
        self.assertTrue(lines[3].endswith(',removed: duplicate of row 2'))
        self.assertNotIn('duplicate row', build_fixed_csv(run))

    def test_a_dropped_row_with_no_earlier_match_still_gets_a_removal(self):
        self.items[1].status = FacilityListItem.DUPLICATE
        self.items[1].save()
        records = copy.deepcopy(SAMPLE_RESULT['records'])
        records[1] = {'row': 3, 'status': 'unchanged', 'changes': [],
                      'issues': []}
        run = self._ingest(records)
        removal = run.suggestions.get(
            row_number=3, kind=ListCleaningSuggestion.REMOVAL)
        self.assertIsNone(removal.extra['duplicate_of'])
        self.assertTrue(removal.extra['parser_removed'])
        self.assertIn('repeats another row', removal.note)
        lines = build_fixed_csv(run).splitlines()
        self.assertTrue(lines[3].endswith(',removed: duplicate'), lines[3])

    def test_the_stub_honours_the_parsers_removals(self):
        same = {'country': 'VN', 'name': 'Same Name',
                'address': 'Industrial Zone 1'}
        result = run_rules({'rows': [
            {'row': 2, **same, 'parent_company': ''},
            {'row': 3, **same, 'parent_company': 'Holdings',
             'platform': {'removed_reason': 'duplicate',
                          'duplicate_of': 2}},
            {'row': 4, **same, 'parent_company': ''},
        ]})
        by_row = {r['row']: r for r in result['records']}
        self.assertEqual(by_row[3]['status'], 'removed')
        self.assertEqual(by_row[3]['source'], 'platform')
        self.assertEqual(by_row[3]['duplicate_of'], 2)
        self.assertEqual((by_row[3]['changes'], by_row[3]['issues']),
                         ([], []))
        self.assertNotEqual(by_row[2]['status'], 'removed')
        self.assertEqual(by_row[4]['removed_reason'], 'duplicate')
        self.assertEqual(by_row[4]['duplicate_of'], 2)
        self.assertEqual(by_row[4]['source'], 'rules')
        self.assertEqual(result['file_pass']['exact_duplicates'], [
            {'keep': 2, 'remove': 3, 'match': 'exact', 'source': 'platform'},
            {'keep': 2, 'remove': 4, 'match': 'exact'}])
        self.assertEqual(result['file_pass']['header_issues'], [])

    def test_the_stub_points_a_parser_removal_at_the_row_that_stays(self):
        # One facility four times. The parser kept 2 over 3 and 4 over 5
        # (4 differs from 2 only by punctuation, which the parser keeps).
        # The stub sees 2 and 4 as one facility and keeps the first, 2, so
        # the parser's removal of 5 must point at 2, not at the removed 4.
        base = {'country': 'VN', 'address': 'Industrial Zone 1'}
        result = run_rules({'rows': [
            {'row': 2, **base, 'name': 'Same Name Co., Ltd.'},
            {'row': 3, **base, 'name': 'Same Name Co., Ltd.',
             'platform': {'removed_reason': 'duplicate',
                          'duplicate_of': 2}},
            {'row': 4, **base, 'name': 'Same Name Co Ltd'},
            {'row': 5, **base, 'name': 'Same Name Co Ltd',
             'platform': {'removed_reason': 'duplicate',
                          'duplicate_of': 4}},
        ]})
        by_row = {r['row']: r for r in result['records']}
        self.assertNotEqual(by_row[2]['status'], 'removed')
        for n, source in ((3, 'platform'), (4, 'rules'), (5, 'platform')):
            self.assertEqual(by_row[n]['removed_reason'], 'duplicate', n)
            self.assertEqual(by_row[n]['duplicate_of'], 2, n)
            self.assertEqual(by_row[n]['source'], source, n)
        self.assertEqual(result['file_pass']['exact_duplicates'], [
            {'keep': 2, 'remove': 3, 'match': 'exact', 'source': 'platform'},
            {'keep': 2, 'remove': 4, 'match': 'exact'},
            {'keep': 2, 'remove': 5, 'match': 'exact', 'source': 'platform'}])

    def test_the_stub_drops_a_pointer_at_a_row_that_is_not_live(self):
        # As the state machine's rules layer does: a pointer at a row
        # not in the payload, at itself or at another dropped row is
        # no survivor, so the removal has none and makes no pair.
        base = {'country': 'VN', 'address': 'Industrial Zone 1'}
        result = run_rules({'rows': [
            {'row': 2, **base, 'name': 'Live Name'},
            {'row': 3, **base, 'name': 'Gone Name',
             'platform': {'removed_reason': 'duplicate',
                          'duplicate_of': 99}},
            {'row': 4, **base, 'name': 'Self Name',
             'platform': {'removed_reason': 'duplicate',
                          'duplicate_of': 4}},
            {'row': 5, **base, 'name': 'Other Name',
             'platform': {'removed_reason': 'duplicate',
                          'duplicate_of': 6}},
            {'row': 6, **base, 'name': 'Other Name',
             'platform': {'removed_reason': 'duplicate',
                          'duplicate_of': 2}},
        ]})
        by_row = {r['row']: r for r in result['records']}
        for n in (3, 4, 5):
            self.assertEqual(by_row[n]['status'], 'removed', n)
            self.assertEqual(by_row[n]['source'], 'platform', n)
            self.assertNotIn('duplicate_of', by_row[n], n)
        self.assertEqual(by_row[6]['duplicate_of'], 2)
        self.assertEqual(result['file_pass']['exact_duplicates'], [
            {'keep': 2, 'remove': 6, 'match': 'exact', 'source': 'platform'}])

    @override_switch(SWITCH_NAME, active=True)
    def test_a_stub_run_shows_the_parsers_duplicate_as_removed_at_upload(
            self):
        self._drop_row_4_at_parse()
        run = start_run(self.list)
        self.assertEqual(run.status, ListCleaningRun.COMPLETE)
        removals = {s.row_number: s for s in run.suggestions.filter(
            kind=ListCleaningSuggestion.REMOVAL)}
        self.assertEqual(set(removals), {4})
        self.assertTrue(removals[4].extra['parser_removed'])
        self.assertEqual(removals[4].extra['source'], 'platform')
        self.assertEqual(run.file_pass['exact_duplicates'], [
            {'keep': 2, 'remove': 4, 'match': 'exact', 'source': 'platform'}])

    def test_typed_country_updates_the_country_code(self):
        run = self._ingested_run()
        country = run.suggestions.get(field='country')
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': country.id, 'decision': 'EDITED',
                           'value': 'Narnia'}]}, format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        self.assertIn('not a country', str(response.data))
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': country.id, 'decision': 'EDITED',
                           'value': 'Cambodia'}]}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        response = self.client.post(self.url('submit/'), {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        first = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(first.raw_json['country'], 'Cambodia')
        self.assertEqual(first.country_code, 'KH')

    def test_malformed_decision_bodies_are_rejected(self):
        self._ingested_run()
        self.client.force_login(self.user)
        for body in ({'decisions': ['12']}, {'groups': ['x']},
                     {'decisions': [None]}):
            response = self.client.post(
                self.url('decisions/'), body, format='json')
            self.assertEqual(response.status_code,
                             status.HTTP_400_BAD_REQUEST, body)

    def test_undo_hands_the_row_back_and_replies_with_that_row_only(self):
        run = self._ingested_run()
        flag = run.suggestions.get(code='address_po_box')
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': flag.id, 'decision': 'REJECTED'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        flag.refresh_from_db()
        self.assertTrue(flag.extra['by_row'])
        # only the changed row comes back, with the summary in full
        self.assertTrue(response.data['rows_partial'])
        self.assertEqual([r['row_number'] for r in response.data['rows']],
                         [3])
        self.assertEqual(response.data['summary']['rows_pending_review'],
                         1)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': flag.id, 'decision': 'PENDING'}]},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        flag.refresh_from_db()
        self.assertEqual(flag.decision, ListCleaningSuggestion.PENDING)
        # undone, so the group buttons cover it again
        self.assertFalse(flag.extra['by_row'])
        self.assertEqual(response.data['summary']['rows_pending_review'],
                         2)
        # the full read is never partial
        response = self.client.get(self.url())
        self.assertFalse(response.data['rows_partial'])
        self.assertEqual(len(response.data['rows']), 3)

    def test_refresh_marks_a_broken_result_failed(self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.STEP_FUNCTIONS,
            status=ListCleaningRun.RUNNING,
            review_until=timezone.now() + timedelta(minutes=60))
        broken = {'records': [{'row': 'two', 'status': 'auto_corrected',
                               'changes': [{'field': 'country',
                                            'value': 'VN',
                                            'reason': 'country_code'}]}]}
        with patch('api.services.list_cleaning.service.get_runner') as g:
            g.return_value.fetch_result.return_value = broken
            refresh_run(run)
        run.refresh_from_db()
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        self.assertIn('Could not store', run.error)
        self.assertEqual(run.suggestions.count(), 0)

    def test_failure_does_not_undo_a_completed_run(self):
        run = self._ingested_run()
        from api.services.list_cleaning.service import _fail
        _fail(run, 'late failure from an overlapping refresh')
        run.refresh_from_db()
        self.assertEqual(run.status, ListCleaningRun.COMPLETE)
        self.assertEqual(run.error, '')

    def test_row_removal_waits_for_the_review_window(self):
        self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.post(
            f'/api/facility-lists/{self.list.id}/remove/',
            {'list_item_id': self.items[1].id}, format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        self.items[1].refresh_from_db()
        self.assertEqual(self.items[1].status, FacilityListItem.PARSED)

    def test_restart_refused_while_the_window_is_open(self):
        run = self._ingested_run()
        self.client.force_login(self.superuser)
        response = self.client.post(self.url('start/'), {}, format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        self.assertIn('still reviewing', str(response.data))
        self.assertEqual(self.list.cleaning_runs.first().id, run.id)

    @override_switch(SWITCH_NAME, active=False)
    def test_switch_off_blocks_review_writes(self):
        run = self._ingested_run()
        fix = run.suggestions.filter(
            kind=ListCleaningSuggestion.CORRECTION).first()
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': fix.id, 'decision': 'REJECTED'}]},
            format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        response = self.client.post(self.url('submit/'), {}, format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        run.refresh_from_db()
        self.assertIsNone(run.closed_at)

    def test_decisions_request_is_all_or_nothing(self):
        run = self._ingested_run()
        fix = run.suggestions.get(code='country_in_address')
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {
            'decisions': [{'id': fix.id, 'decision': 'REJECTED'}],
            'groups': [{'key': 'no:such:group', 'decision': 'ACCEPTED'}],
        }, format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        fix.refresh_from_db()
        self.assertEqual(fix.decision, ListCleaningSuggestion.PENDING)

    def test_fixed_csv_neutralises_formulas(self):
        self.items[1].raw_json['name'] = '=HYPERLINK("http://x")'
        self.items[1].raw_data = '"Bangladesh","=HYPERLINK(""http://x"")",' \
                                 '"PO Box 41, Dhaka","500"'
        self.items[1].save()
        run = self._ingested_run()
        body = build_fixed_csv(run)
        self.assertNotIn(',=HYPERLINK', body)
        self.assertIn("'=HYPERLINK", body)

    def test_download_filename_is_encoded(self):
        self.list.file_name = 'my "list"; rm.csv'
        self.list.save()
        self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.get(self.url('download/'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        disposition = response['Content-Disposition']
        # one filename parameter, with the quotes escaped inside it
        self.assertEqual(disposition.count('filename'), 1)
        self.assertIn('\\"list\\"', disposition)

    # -- moderator report input (OSDEV-3398) ----------------------------

    def test_contribot_download_keeps_every_row_in_place(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        removal = run.suggestions.get(kind=ListCleaningSuggestion.REMOVAL)
        self.client.post(self.url('decisions/'), {'decisions': [
            {'id': removal.id, 'decision': 'ACCEPTED'}]}, format='json')
        self.client.post(self.url('submit/'), {}, format='json')

        self.client.force_login(self.superuser)
        response = self.client.get(
            self.url('download/'), {'shape': 'contribot'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('-cleaned.csv', response['Content-Disposition'])
        lines = response.content.decode('utf-8').splitlines()
        # current values only, the tag column last
        self.assertEqual(
            lines[0], 'country,name,address,number_of_workers,os_hub_cleaning')
        self.assertEqual(len(lines), 4)
        self.assertEqual(
            lines[1],
            'VN,Thanh Cong Textile,'
            '"36 Tay Thanh Street, Ho Chi Minh City, Vietnam",1200,')
        self.assertTrue(lines[2].startswith('Bangladesh,ABC Garments,'))
        # the removed row stays where it was uploaded, so it is still
        # row 4 on the review screen and in the report
        self.assertTrue(lines[3].startswith('Viet Nam,Thanh Cong Textile,'))
        self.assertTrue(lines[3].endswith(',removed: duplicate of row 2'))

    def test_download_settles_a_lapsed_window_first(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        self.client.post(self.url('events/'), {'kind': 'opened'},
                         format='json')
        run.review_until = timezone.now() - timedelta(minutes=1)
        run.save(update_fields=['review_until'])
        # nothing has read the run since the window passed, so the
        # download is what notices the lapse: the pre-accepted automatic
        # fixes must be on the rows it writes
        self.client.force_login(self.superuser)
        response = self.client.get(
            self.url('download/'), {'shape': 'contribot'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        lines = response.content.decode('utf-8').splitlines()
        self.assertTrue(lines[1].startswith('VN,Thanh Cong Textile,'))
        self.assertTrue(lines[1].endswith(',1200,'))
        run.refresh_from_db()
        self.assertEqual(run.closed_reason, ListCleaningRun.LAPSED)

    def test_download_rejects_an_unknown_shape(self):
        self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.get(self.url('download/'), {'shape': 'x'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_download_answers_a_text_csv_accept_header(self):
        # ContriBot's client asks for text/csv; without a renderer for it
        # DRF's content negotiation answered 406 before the view ran
        self._ingested_run()
        self.client.force_login(self.superuser)
        response = self.client.get(
            self.url('download/'), {'shape': 'contribot'},
            HTTP_ACCEPT='text/csv')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertTrue(response.content.decode('utf-8').startswith(
            'country,name,address,'))
        # an error under that header still says what went wrong
        response = self.client.get(
            self.url('download/'), {'shape': 'x'}, HTTP_ACCEPT='text/csv')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('shape must be one of', response.content.decode())

    def test_ingest_keeps_the_pipeline_source(self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        result = json.loads(json.dumps(SAMPLE_RESULT))
        result['records'][0]['changes'][0]['source'] = 'rules'
        result['records'][0]['changes'][2]['source'] = 'rules+model'
        result['records'][1]['issues'][0]['source'] = 'model'
        result['records'][2]['source'] = 'rules'
        ingest_result(run, result)
        by_code = {s.code: (s.extra or {}).get('source', '')
                   for s in run.suggestions.all()}
        self.assertEqual(by_code['country_code'], 'rules')
        self.assertEqual(by_code['country_in_address'], 'rules+model')
        self.assertEqual(by_code['address_po_box'], 'model')
        self.assertEqual(by_code['duplicate'], 'rules')
        # earlier pipelines say nothing, and the report shows a blank
        self.assertEqual(by_code['workers_format'], '')
        self.client.force_login(self.superuser)
        sources = {s['code']: s['source']
                   for row in self.client.get(self.url()).data['rows']
                   for s in row['suggestions']}
        self.assertEqual(sources['address_po_box'], 'model')

    def test_superuser_payload_carries_the_closing_breakdown(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        # the contributor: no breakdown
        self.assertNotIn('breakdown', self.client.get(self.url()).data)
        fix = run.suggestions.get(code='country_in_address')
        flag = run.suggestions.get(code='address_po_box')
        self.client.post(self.url('decisions/'), {'decisions': [
            {'id': fix.id, 'decision': 'ACCEPTED'},
            {'id': flag.id, 'decision': 'EDITED',
             'value': '12 Mirpur Road, Dhaka'},
        ]}, format='json')
        self.client.post(self.url('submit/'), {}, format='json')

        self.client.force_login(self.superuser)
        data = self.client.get(self.url()).data
        self.assertEqual(data['run']['closed_reason'], 'submitted')
        breakdown = data['breakdown']
        self.assertEqual(breakdown['fixes_offered'], 1)
        self.assertEqual(breakdown['fixes_accepted'], 1)
        self.assertEqual(breakdown['values_typed'], 1)
        self.assertEqual(breakdown['flags_resolved'], 1)
        self.assertEqual(breakdown['flags_left_as_uploaded'], 0)
        # the two silent fixes and the automatic duplicate removal
        self.assertEqual(breakdown['auto_applied'], 3)
        self.assertEqual(breakdown['rows_removed_by_review'], 0)

    def test_breakdown_without_counts_in_the_event_is_counted_now(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        fix = run.suggestions.get(code='country_in_address')
        self.client.post(self.url('decisions/'), {'decisions': [
            {'id': fix.id, 'decision': 'ACCEPTED'}]}, format='json')
        self.client.post(self.url('submit/'), {}, format='json')
        # a closing event recorded before the counts were kept on it
        event = run.events.get(kind=ListCleaningEvent.SUBMITTED)
        event.meta = {'as_uploaded': False, 'applied': 3}
        event.save(update_fields=['meta'])

        self.client.force_login(self.superuser)
        breakdown = self.client.get(self.url()).data['breakdown']
        self.assertEqual(breakdown['fixes_offered'], 1)
        self.assertEqual(breakdown['fixes_accepted'], 1)

    def test_breakdown_before_the_window_closes_counts_nothing_applied(self):
        run = self._ingested_run()
        self.client.force_login(self.superuser)
        breakdown = self.client.get(self.url()).data['breakdown']
        self.assertEqual(breakdown['fixes_offered'], 1)
        self.assertEqual(breakdown['auto_applied'], 0)
        self.assertEqual(run.closed_at, None)

    def test_stub_duplicate_key_includes_country(self):
        result = run_rules({'rows': [
            {'row': 2, 'country': 'Viet Nam', 'name': 'Same Name',
             'address': 'Industrial Zone 1'},
            {'row': 3, 'country': 'Cambodia', 'name': 'Same Name',
             'address': 'Industrial Zone 1'},
        ]})
        self.assertEqual(result['file_pass']['exact_duplicates'], [])
        self.assertEqual(
            [r['status'] for r in result['records']].count('removed'), 0)

    def test_warning_counts_flags_left_as_uploaded(self):
        run = self._ingested_run()
        flag = run.suggestions.get(code='address_po_box')
        record_decisions(
            run, [{'id': flag.id, 'decision': 'REJECTED'}], self.user)
        self.client.force_login(self.user)
        summary = self.client.get(self.url()).data['summary']
        self.assertEqual(summary['rows_blocking_pending'], 0)
        self.assertEqual(summary['rows_flagged_unresolved'], 1)

    def test_one_request_can_accept_some_types_and_remove_others(self):
        # "Resolve everything" on the review screen: every fix accepted
        # and every row with a required fix removed, in one request,
        # after which nothing is left that a moderator would remove.
        run = self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.post(self.url('decisions/'), {'groups': [
            {'key': 'CORRECTION:country_in_address:address',
             'decision': 'ACCEPTED'},
            {'key': 'ISSUE:address_po_box:address', 'decision': 'REMOVED'},
        ]}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        fix = run.suggestions.get(code='country_in_address')
        flag = run.suggestions.get(code='address_po_box')
        self.assertEqual(fix.decision, ListCleaningSuggestion.ACCEPTED)
        self.assertEqual(flag.decision, ListCleaningSuggestion.REMOVED)
        summary = response.data['summary']
        self.assertEqual(summary['rows_blocking_pending'], 0)
        self.assertEqual(summary['rows_flagged_unresolved'], 0)

    def test_submit_rejects_a_non_boolean_as_uploaded(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        response = self.client.post(
            self.url('submit/'), {'as_uploaded': 'false'}, format='json')
        self.assertEqual(response.status_code,
                         status.HTTP_400_BAD_REQUEST)
        run.refresh_from_db()
        self.assertIsNone(run.closed_at)

    def test_repeated_result_does_not_wipe_decisions(self):
        run = self._ingested_run()
        fix = run.suggestions.get(code='country_in_address')
        before = run.suggestions.count()
        record_decisions(
            run,
            [{'id': fix.id, 'decision': ListCleaningSuggestion.REJECTED}],
            self.user)
        # a second poll that fetched the same result
        ingest_result(run, SAMPLE_RESULT)
        fix.refresh_from_db()
        self.assertEqual(fix.decision, ListCleaningSuggestion.REJECTED)
        self.assertEqual(run.suggestions.count(), before)

    def test_imported_run_opens_a_review_window(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'records.json')
            with open(path, 'w') as f:
                json.dump(SAMPLE_RESULT, f)
            call_command('list_cleaning', '-l', str(self.list.id),
                         '--records', path, stdout=StringIO())
        run = self.list.cleaning_runs.first()
        self.assertEqual(run.status, ListCleaningRun.COMPLETE)
        self.assertIsNotNone(run.review_until)
        self.client.force_login(self.user)
        response = self.client.post(
            self.url('submit/'), {'as_uploaded': True}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)

    def test_moderation_waits_for_the_review_window(self):
        self._ingested_run()
        self.client.force_login(self.superuser)
        for action in ('approve', 'reject'):
            response = self.client.post(
                f'/api/facility-lists/{self.list.id}/{action}/',
                {'reason': 'x'}, format='json')
            self.assertEqual(response.status_code,
                             status.HTTP_400_BAD_REQUEST, action)
            self.assertIn('review window', str(response.data))
        self.list.refresh_from_db()
        self.assertEqual(self.list.status, FacilityList.PENDING)

    def test_moderation_notices_a_run_that_failed_in_the_pipeline(self):
        # The execution failed out in Step Functions while nobody had the
        # review page open: the run is still RUNNING here. Moderation
        # must poll it rather than wait out the window.
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.STEP_FUNCTIONS,
            status=ListCleaningRun.RUNNING, execution_arn='arn:exec',
            review_until=timezone.now() + timedelta(minutes=60))
        self.client.force_login(self.superuser)
        with patch('api.services.list_cleaning.service.get_runner') as g:
            g.return_value.fetch_result.side_effect = RunFailed(
                'Execution ended with FAILED: States.Timeout')
            response = self.client.post(
                f'/api/facility-lists/{self.list.id}/approve/',
                {'reason': 'x'}, format='json')
        self.assertNotEqual(response.status_code,
                            status.HTTP_400_BAD_REQUEST, response.data)
        run.refresh_from_db()
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        self.assertEqual(run.closed_reason, ListCleaningRun.FAILED_RUN)
        self.assertIn('States.Timeout', run.error)

    def test_moderation_waits_while_the_pipeline_is_still_running(self):
        ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.STEP_FUNCTIONS,
            status=ListCleaningRun.RUNNING, execution_arn='arn:exec',
            review_until=timezone.now() + timedelta(minutes=60))
        self.client.force_login(self.superuser)
        with patch('api.services.list_cleaning.service.get_runner') as g:
            g.return_value.fetch_result.return_value = None
            response = self.client.post(
                f'/api/facility-lists/{self.list.id}/approve/',
                {'reason': 'x'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('review window', str(response.data))

    def test_release_command_polls_running_runs(self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.STEP_FUNCTIONS,
            status=ListCleaningRun.RUNNING, execution_arn='arn:exec',
            review_until=timezone.now() + timedelta(minutes=60))
        with patch('api.services.list_cleaning.service.get_runner') as g:
            g.return_value.fetch_result.side_effect = RunFailed('boom')
            call_command('list_cleaning_release', stdout=StringIO())
        run.refresh_from_db()
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        self.assertIsNotNone(run.closed_at)

    def test_closing_the_walkthrough_is_remembered_per_user(self):
        self._ingested_run()
        self.client.force_login(self.user)
        self.assertFalse(self.client.get(self.url()).data['tour_seen'])
        response = self.client.post(self.url('events/'), {
            'kind': 'tour_dismissed', 'meta': {'how': 'skipped'}},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(self.client.get(self.url()).data['tour_seen'])
        # on every list of theirs, not just this one
        other_list = FacilityList.objects.create(
            header='country,name,address', file_name='b.csv', name='B')
        Source.objects.create(
            source_type=Source.LIST, facility_list=other_list,
            contributor=self.contributor)
        response = self.client.get(
            f'/api/facility-lists/{other_list.id}/cleaning/')
        self.assertIsNone(response.data['run'])
        self.assertTrue(response.data['tour_seen'])
        # but only for them
        self.client.force_login(self.superuser)
        self.assertFalse(self.client.get(self.url()).data['tour_seen'])

    def test_review_events_and_metrics(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        for kind, meta in (('opened', {}), ('left', {'seconds_open': 40}),
                           ('resumed', {})):
            response = self.client.post(self.url('events/'), {
                'kind': kind, 'meta': meta}, format='json')
            self.assertEqual(response.status_code,
                             status.HTTP_201_CREATED, kind)
        self.assertEqual(
            self.client.post(self.url('events/'), {'kind': 'submitted'},
                             format='json').status_code,
            status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            [e.kind for e in run.events.all()],
            ['opened', 'left', 'resumed'])
        self.client.post(self.url('submit/'), {}, format='json')

        # a second list whose window lapsed before anyone looked
        other = FacilityList.objects.create(
            header='country,name,address,number_of_workers',
            file_name='other.csv', name='Other')
        Source.objects.create(
            source_type=Source.LIST, facility_list=other,
            contributor=self.contributor)
        lapsed = ListCleaningRun.objects.create(
            facility_list=other, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(lapsed, SAMPLE_RESULT)
        _set_window(lapsed, -1)

        self.assertEqual(
            self.client.get('/api/facility-lists/cleaning-metrics/')
            .status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_login(self.superuser)
        response = self.client.get('/api/facility-lists/cleaning-metrics/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # the lapsed run is only closed once something reads it
        self.assertEqual(response.data['runs_open'], 1)
        from api.services.list_cleaning import sweep_lapsed
        self.assertEqual(sweep_lapsed(), 1)
        response = self.client.get('/api/facility-lists/cleaning-metrics/')
        self.assertEqual(response.data['runs_complete'], 2)
        self.assertEqual(response.data['nothing_to_review'], 0)
        self.assertEqual(response.data['submitted_with_changes'], 1)
        self.assertEqual(response.data['lapsed_never_opened'], 1)
        self.assertEqual(response.data['left_at_least_once'], 1)
        self.assertEqual(response.data['resumed_at_least_once'], 1)
        self.assertEqual(response.data['submit_rate'], 0.5)
        # nothing was decided in that submission: the automatic fixes
        # went on, the one suggested fix and the flag were left
        self.assertEqual(response.data['median_auto_applied'], 3)
        self.assertEqual(response.data['median_reviewed_changes'], 0)
        self.assertEqual(response.data['totals']['auto_applied'], 3)
        # the totals cover the lapsed list too: nobody opened it, so its
        # fix and flag were offered and left and nothing went on
        self.assertEqual(response.data['totals']['fixes_offered'], 2)
        self.assertEqual(response.data['totals']['flags_left_as_uploaded'],
                         2)

    # -- second review round ---------------------------------------------

    @override_settings(LIST_CLEANING_REVIEW_MINUTES=60)
    def test_review_window_starts_when_the_result_arrives(self):
        # Fifty minutes into the start-time deadline the pipeline is
        # done: the contributor still gets the whole window, since its
        # latency was never theirs.
        run = _running_run(self.list, minutes_left=10)
        with patch('api.services.list_cleaning.service.get_runner') as g:
            g.return_value.fetch_result.return_value = SAMPLE_RESULT
            refresh_run(run)
        run.refresh_from_db()
        self.assertEqual(run.status, ListCleaningRun.COMPLETE)
        self.assertGreater(run.review_until,
                           timezone.now() + timedelta(minutes=59))
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertTrue(response.data['window_open'])
        self.assertGreater(response.data['seconds_left'], 59 * 60)

    def test_result_after_a_lapsed_window_does_not_open_a_review(self):
        # The pipeline outran the start-time deadline: the sweep sent
        # the list to moderation as uploaded while the run was still
        # RUNNING, so the result that arrives later must not open a
        # review nobody can act on.
        run = _running_run(self.list, minutes_left=-1)
        sweep_run(run)
        run.refresh_from_db()
        self.assertEqual(run.status, ListCleaningRun.RUNNING)
        self.assertEqual(run.closed_reason, ListCleaningRun.LAPSED)
        self.assertFalse(
            run.events.get(kind=ListCleaningEvent.LAPSED).meta['opened'])
        with patch('api.services.list_cleaning.service.get_runner') as g:
            g.return_value.fetch_result.return_value = SAMPLE_RESULT
            refresh_run(run)
        run.refresh_from_db()
        self.assertNotEqual(run.status, ListCleaningRun.COMPLETE)
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        self.assertIn('after the review window had closed', run.error)
        self.assertEqual(run.suggestions.count(), 0)
        self.assertEqual(run.closed_reason, ListCleaningRun.LAPSED)
        first = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(first.raw_json['number_of_workers'], '1,200')
        # the list is with the moderator, and stays there
        self.client.force_login(self.superuser)
        response = self.client.post(
            f'/api/facility-lists/{self.list.id}/approve/',
            {'reason': 'x'}, format='json')
        self.assertNotEqual(response.status_code,
                            status.HTTP_400_BAD_REQUEST, response.data)

    def test_clean_runs_are_not_lapses_in_the_metrics(self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, {'records': [], 'file_pass': {}})
        self.assertEqual(run.closed_reason, ListCleaningRun.CLEAN)
        summary = metrics_summary()
        self.assertEqual(summary['runs_complete'], 1)
        self.assertEqual(summary['nothing_to_review'], 1)
        self.assertEqual(summary['runs_open'], 0)
        self.assertEqual(summary['lapsed_never_opened'], 0)
        self.assertEqual(summary['lapsed_after_opening'], 0)
        # nothing was ever there to submit, so no submit rate either
        self.assertIsNone(summary['submit_rate'])
        out = StringIO()
        call_command('list_cleaning_metrics', stdout=out)
        self.assertIn('nothing to review', out.getvalue())

    def test_a_flag_on_a_removed_row_counts_as_resolved(self):
        # A blank row carries an empty_row flag (left PENDING) and an
        # automatic removal (ACCEPTED): the row went, so the flag is
        # resolved, but nobody chose to remove it.
        FacilityListItem.objects.create(
            source=self.source, row_index=3, raw_data='"","","",""',
            raw_json={'country': '', 'name': '', 'address': '',
                      'number_of_workers': ''},
            name='', address='', country_code='', sector=[],
            status=FacilityListItem.PARSED)
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, {'records': [{
            'row': 5, 'status': 'removed', 'changes': [],
            'issues': [{'code': 'empty_row', 'severity': 'must_fix',
                        'field': '', 'note': 'Every cell is blank.'}],
            'removed_reason': 'empty',
        }], 'file_pass': {}})
        breakdown = change_breakdown(run)
        self.assertEqual(breakdown['flags_offered'], 1)
        self.assertEqual(breakdown['flags_resolved'], 1)
        self.assertEqual(breakdown['flags_left_as_uploaded'], 0)
        self.assertEqual(breakdown['rows_removed_by_review'], 0)
        self.assertEqual(breakdown['auto_applied'], 1)
        # sent as uploaded, the row stayed and so did its flag
        as_uploaded = change_breakdown(run, as_uploaded=True)
        self.assertEqual(as_uploaded['flags_resolved'], 0)
        self.assertEqual(as_uploaded['flags_left_as_uploaded'], 1)
        self.assertEqual(as_uploaded['auto_applied'], 0)

    def test_review_events_are_the_contributors_alone(self):
        run = self._ingested_run()
        # a superuser can read the list but did not upload it
        self.client.force_login(self.superuser)
        response = self.client.post(self.url('events/'), {'kind': 'opened'},
                                    format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(run.events.exists())
        # the owner can, while the window is open
        self.client.force_login(self.user)
        response = self.client.post(self.url('events/'), {'kind': 'opened'},
                                    format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.client.post(self.url('submit/'), {}, format='json')
        response = self.client.post(self.url('events/'),
                                    {'kind': 'resumed'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('not open', str(response.data))
        # closing the walkthrough is about the user, not the window
        response = self.client.post(self.url('events/'), {
            'kind': 'tour_dismissed', 'meta': {'how': 'finished'}},
            format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual([e.kind for e in run.events.all()],
                         ['opened', 'submitted', 'tour_dismissed'])
        with override_switch(SWITCH_NAME, active=False):
            response = self.client.post(self.url('events/'), {
                'kind': 'tour_dismissed'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_corrections_for_columns_the_row_lacks_are_dropped(self):
        # A malformed record from the pipeline: a correction with no
        # field, and one for a column the upload never had. Neither may
        # put a key into raw_json; the good one is kept.
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, {'records': [{
            'row': 2, 'status': 'auto_corrected', 'issues': [],
            'changes': [
                {'value': 'x', 'reason': 'whitespace'},
                {'field': 'postcode', 'value': '700000',
                 'reason': 'whitespace'},
                {'field': 'number_of_workers', 'value': '1200',
                 'reason': 'workers_format'},
            ],
        }], 'file_pass': {}})
        self.assertEqual(
            [s.field for s in run.suggestions.all()], ['number_of_workers'])
        self.client.force_login(self.user)
        response = self.client.post(self.url('submit/'), {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        first = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(set(first.raw_json),
                         {'country', 'name', 'address', 'number_of_workers'})
        self.assertEqual(first.raw_json['number_of_workers'], '1200')

    def test_a_flag_on_a_missing_column_cannot_be_edited_into_one(self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, {'records': [{
            'row': 2, 'status': 'needs_your_action', 'changes': [],
            'issues': [{'code': 'postcode_missing', 'severity': 'must_fix',
                        'field': 'postcode', 'note': 'No postcode.'}],
        }], 'file_pass': {}})
        flag = run.suggestions.get()
        with self.assertRaises(DecisionError) as raised:
            record_decisions(
                run, [{'id': flag.id, 'decision': 'EDITED',
                       'value': '700000'}], self.user)
        self.assertIn('not tied to a column', str(raised.exception))
        # it can still be resolved the other ways
        record_decisions(
            run, [{'id': flag.id, 'decision': 'REMOVED'}], self.user)
        flag.refresh_from_db()
        self.assertEqual(flag.decision, ListCleaningSuggestion.REMOVED)

    def test_start_is_superuser_only(self):
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.post(self.url('start/'), {}).status_code,
            status.HTTP_403_FORBIDDEN)
        self.client.force_login(self.superuser)
        response = self.client.post(self.url('start/'), {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['run']['status'], 'COMPLETE')

    # -- OSDEV-3861: the CodeRabbit findings -----------------------------

    def test_sweep_leaves_a_window_ingestion_just_extended(self):
        run = self._ingested_run(minutes_left=-1)
        real_lock = cleaning_service._lock

        def extend_then_lock(r):
            # A result that arrived while this sweep waited for the lock
            # started the window over.
            ListCleaningRun.objects.filter(pk=r.pk).update(
                review_until=timezone.now() + timedelta(minutes=60))
            real_lock(r)

        with patch.object(cleaning_service, '_lock',
                          side_effect=extend_then_lock):
            sweep_run(run)
        run.refresh_from_db()
        self.assertIsNone(run.closed_at)
        self.assertFalse(
            run.events.filter(kind=ListCleaningEvent.LAPSED).exists())

    def test_start_run_database_error_does_not_abort_the_upload(self):
        from api.facility_actions.processing_facility_list import (
            ProcessingFacilityList,
        )
        processing = ProcessingFacilityList({
            'facility_list': self.list,
            'parsing_started': str(timezone.now())})

        def broken_query(facility_list):
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1/0')

        with patch('api.services.list_cleaning.start_run',
                   side_effect=broken_query), \
                patch('api.facility_actions.processing_facility_list'
                      '.report_error_to_rollbar'), \
                self.assertLogs('api.facility_actions'
                                '.processing_facility_list',
                                level='ERROR') as logs:
            with transaction.atomic():
                processing._ProcessingFacilityList__start_list_cleaning()
                # The list-create transaction is still usable: without a
                # savepoint the next query would raise and the parsed
                # rows roll back.
                self.assertEqual(
                    FacilityListItem.objects.filter(
                        source=self.source).count(), 3)
        # A FAILED run is left behind, so the dialog shows "checks
        # unavailable" instead of waiting for a run that never comes.
        run = self.list.cleaning_runs.get()
        self.assertEqual(run.status, ListCleaningRun.FAILED)
        # The cause goes to the log; the run carries only a message
        # safe to serve to the list owner.
        self.assertEqual(run.error, START_FAILED_ERROR)
        self.assertTrue(any('division by zero' in line
                            for line in logs.output))
        self.assertEqual(run.closed_reason, ListCleaningRun.FAILED_RUN)
        self.assertIsNotNone(run.closed_at)
        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.data['run']['status'], 'FAILED')
        self.assertEqual(response.data['parse'], 'done')

    def test_uploaded_row_column_does_not_overwrite_the_row_number(self):
        item = self.items[0]
        item.raw_json = {**item.raw_json, 'row': 'A-17'}
        item.save(update_fields=['raw_json'])
        payload = build_payload(self.list)
        self.assertEqual([r['row'] for r in payload['rows']], [2, 3, 4])

    def test_stub_duplicate_key_keeps_non_latin_addresses_apart(self):
        result = run_rules({'rows': [
            {'row': 2, 'country': 'JP', 'name': '東京縫製',
             'address': '東京都墨田区1-2-3'},
            {'row': 3, 'country': 'JP', 'name': '東京縫製',
             'address': '大阪府大阪市4-5-6'},
        ]})
        self.assertEqual(result['file_pass']['exact_duplicates'], [])
        self.assertEqual(
            [r['status'] for r in result['records']].count('removed'), 0)
        # the same address written twice is still an exact repeat
        result = run_rules({'rows': [
            {'row': 2, 'country': 'JP', 'name': '東京縫製',
             'address': '東京都墨田区1-2-3'},
            {'row': 3, 'country': 'JP', 'name': '東京 縫製',
             'address': '東京都 墨田区 1-2-3'},
        ]})
        self.assertEqual(result['file_pass']['exact_duplicates'],
                         [{'keep': 2, 'remove': 3, 'match': 'exact'}])

    CONFLICT_RESULT = {
        'file_pass': {'row_count': 3, 'exact_duplicates': [],
                      'repeated_names': [], 'header_issues': []},
        'records': [
            {'row': 2, 'status': 'needs_your_action',
             'changes': [
                 {'field': 'address',
                  'value': '36 Tay Thanh Street, Ho Chi Minh City',
                  'reason': 'country_in_address'}],
             'issues': [
                 {'code': 'address_too_few', 'severity': 'must_fix',
                  'field': 'address', 'note': 'The address is thin.'}]},
        ],
    }

    def _conflicting_run(self):
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, self.CONFLICT_RESULT)
        fix = run.suggestions.get(kind=ListCleaningSuggestion.CORRECTION)
        flag = run.suggestions.get(kind=ListCleaningSuggestion.ISSUE)
        return run, fix, flag

    def _decide_later(self, suggestion, decision, value=''):
        """A decision made after every other one so far."""
        record_decisions(
            self.list.cleaning_runs.first(),
            [{'id': suggestion.id, 'decision': decision, 'value': value}],
            self.user)
        ListCleaningSuggestion.objects.filter(pk=suggestion.pk).update(
            decided_at=timezone.now() + timedelta(seconds=1))

    def test_competing_typed_values_on_one_column_the_latest_wins(self):
        run, fix, flag = self._conflicting_run()
        record_decisions(run, [
            {'id': flag.id, 'decision': 'EDITED', 'value': 'First typed'}],
            self.user)
        self._decide_later(fix, 'EDITED', 'Second typed')

        counts = apply_run(run)
        self.assertEqual(counts, {'applied': 1, 'reverted': 0})
        item = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(item.raw_json['address'], 'Second typed')
        fix.refresh_from_db()
        flag.refresh_from_db()
        self.assertTrue(fix.applied)
        self.assertFalse(flag.applied)
        self.assertEqual(flag.extra['superseded_by'], fix.id)
        entries = {e['suggestion_id']: e['applied']
                   for e in item.processing_results
                   if e['action'] == 'list_cleaning'}
        self.assertEqual(entries, {fix.id: True, flag.id: False})
        summary = serialize_run(run)['summary']
        self.assertEqual(summary['changes_applied'], 1)
        self.assertEqual(summary['changes_unapplied'], 0)

    def test_a_typed_value_beats_an_accepted_fix_on_the_same_column(self):
        run, fix, flag = self._conflicting_run()
        record_decisions(run, [
            {'id': flag.id, 'decision': 'EDITED', 'value': 'Typed'}],
            self.user)
        self._decide_later(fix, 'ACCEPTED')

        self.assertEqual(apply_run(run)['applied'], 1)
        item = FacilityListItem.objects.get(pk=self.items[0].id)
        self.assertEqual(item.raw_json['address'], 'Typed')
        fix.refresh_from_db()
        flag.refresh_from_db()
        self.assertTrue(flag.applied)
        self.assertFalse(fix.applied)
        self.assertEqual(fix.extra['superseded_by'], flag.id)

    def test_repeated_name_membership_is_stored_once_per_group(self):
        rows = (2, 3, 4)
        result = {
            'file_pass': {
                'row_count': 3, 'exact_duplicates': [], 'header_issues': [],
                'repeated_names': [
                    {'name': 'Thanh Cong Textile', 'rows': list(rows)}]},
            'records': [
                {'row': n, 'status': 'needs_your_action', 'changes': [],
                 'issues': [{'code': 'repeated_names',
                             'severity': 'advisory', 'field': 'name',
                             'note': 'The same name is on other rows.'}]}
                for n in rows],
        }
        run = ListCleaningRun.objects.create(
            facility_list=self.list, runner=ListCleaningRun.IMPORT,
            review_until=timezone.now() + timedelta(minutes=60))
        ingest_result(run, result)
        self.assertEqual(
            [s.extra['group'] for s in run.suggestions.all()],
            [{'name': 'Thanh Cong Textile', 'index': 0}] * 3)
        self.assertEqual(run.file_pass['repeated_names'],
                         [{'name': 'Thanh Cong Textile', 'rows': [2, 3, 4]}])

        self.client.force_login(self.user)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        flags = [s for row in response.data['rows']
                 for s in row['suggestions']]
        self.assertEqual(len(flags), 3)
        self.assertFalse(any('rows' in s['extra']['group'] for s in flags))
        self.assertEqual(
            response.data['run']['file_pass']['repeated_names'][0]['rows'],
            [2, 3, 4])

    def test_restart_locks_the_list_before_reading_its_run(self):
        self._ingested_run(minutes_left=-1)
        self.client.force_login(self.superuser)
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.post(self.url('start/'), {},
                                        format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK,
                         response.data)
        sql = [q['sql'] for q in ctx.captured_queries]
        list_lock = next(
            i for i, q in enumerate(sql)
            if 'FROM "api_facilitylist"' in q and 'FOR UPDATE' in q)
        first_run_read = next(
            i for i, q in enumerate(sql)
            if 'FROM "api_listcleaningrun"' in q)
        self.assertLess(list_lock, first_run_read)
        self.assertEqual(self.list.cleaning_runs.count(), 2)

    def test_command_refuses_a_restart_while_the_review_is_open(self):
        run = self._ingested_run()
        fix = run.suggestions.get(code='country_in_address')
        record_decisions(
            run, [{'id': fix.id, 'decision': 'ACCEPTED'}], self.user)

        def refused(*args):
            err = StringIO()
            with self.assertRaises(SystemExit):
                call_command('list_cleaning', '-l', str(self.list.id),
                             *args, stdout=StringIO(), stderr=err)
            self.assertIn('still reviewing', err.getvalue())
            self.assertIn('--force', err.getvalue())

        refused()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'records.json')
            with open(path, 'w') as f:
                json.dump(SAMPLE_RESULT, f)
            refused('--records', path)
        self.assertEqual(self.list.cleaning_runs.count(), 1)
        fix.refresh_from_db()
        self.assertEqual(fix.decision, ListCleaningSuggestion.ACCEPTED)

        call_command('list_cleaning', '-l', str(self.list.id), '--force',
                     stdout=StringIO())
        self.assertEqual(self.list.cleaning_runs.count(), 2)

    def test_review_event_is_refused_when_a_sweep_closes_the_run(self):
        run = self._ingested_run()
        self.client.force_login(self.user)
        real_lock = cleaning_service._lock

        def close_then_lock(r):
            # The sweep that held the lock closed the run meanwhile.
            ListCleaningRun.objects.filter(pk=r.pk).update(
                closed_at=timezone.now(),
                closed_reason=ListCleaningRun.LAPSED)
            real_lock(r)

        with patch.object(cleaning_service, '_lock',
                          side_effect=close_then_lock):
            response = self.client.post(
                self.url('events/'), {'kind': 'opened'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('not open', str(response.data))
        self.assertFalse(
            run.events.filter(kind=ListCleaningEvent.OPENED).exists())
        # closing the walkthrough is about the user, not the window
        response = self.client.post(
            self.url('events/'), {'kind': 'tour_dismissed'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
