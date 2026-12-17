'''
Put a realistic submitted list in front of guided moderation, locally.

The rows below are the shapes a moderator actually meets: a PO box where an
address should be, a row with no name, an unrecognised country, a phone number
pasted into a column that is published, a row that is simply blank, and a run
that timed out before it judged one row. The tags are not written directly -
the command builds the hand-off payload a finished list-cleaning run would
produce and puts it through `ingest_handoff`, so a demo exercises the real
path rather than a shortcut around it.
'''

import uuid

from allauth.account.models import EmailAddress
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from waffle.models import Switch

from api.list_automation import (
    SUPPORTED_CONTRACT_VERSION,
    ingest_handoff,
    row_number_for,
)
from api.list_automation.auto_approval import SWITCH, auto_approve
from api.list_automation.feature import SWITCH as FEATURE_SWITCH
from api.list_automation.pending import pending_queryset
from api.list_automation.review_requests import raise_request
from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    Source,
    User,
)

HEADER = 'country,name,address'

# (country, name, address, tags, needs_review). A tag is (code, field).
ROWS = (
    (
        'BD', 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka',
        (), False,
    ),
    (
        'BD', 'Dhaka Knitwear', 'PO Box 4417, Dhaka',
        (('address_po_box', 'address'),), False,
    ),
    (
        'VN', '', '45 Nguyen Trai, Ho Chi Minh City',
        (('missing_name', 'name'),), False,
    ),
    (
        'IN', 'Shree Garments', '',
        (('missing_address', 'address'),), False,
    ),
    (
        'XX', 'Pacific Sourcing Co', '9 Harbour Road',
        (('unknown_country', 'country'),), False,
    ),
    (
        'CN', 'Contact: Li Wei, +86 139 0000 1111', '88 Zhongshan Rd',
        (('pii', 'name'),), False,
    ),
    (
        '', '', '',
        (('empty_row', ''),), False,
    ),
    (
        'PK', 'Lahore Apparel Mills', 'Plot 7, Sundar Industrial Estate',
        (('spelling_uncertain', 'name'),), False,
    ),
    (
        'TR', 'Izmir Tekstil', 'Ataturk Cd 102, Izmir',
        (), True,
    ),
    (
        'ID', 'Bandung Garment Works', 'Jl. Soekarno Hatta 210, Bandung',
        (), False,
    ),
)

# The pipeline's own severity axis, carried in the payload and cross-checked
# against the catalog on the way in.
MUST_FIX = (
    'empty_row', 'missing_name', 'missing_address', 'missing_country',
    'unknown_country', 'address_po_box', 'pii', 'too_long',
)

# What the contributor types when they ask a person to look at a held row.
DEMO_REQUEST_MESSAGE = (
    'This is our registered office, not a PO box. The building has a box '
    'number because the street has no postal delivery, but the factory is '
    'at that address and staff work there.'
)


class Command(BaseCommand):
    help = (
        'Create a submitted list with automated error tags on it, ready to '
        'open in guided moderation. Local development only.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--name',
            default='Guided moderation demo list',
            help='Name for the created facility list.',
        )
        parser.add_argument(
            '--contributor-email',
            default='demo-contributor@example.com',
            help='Email of the contributor user to create or reuse.',
        )
        parser.add_argument(
            '--moderator-email',
            default='demo-moderator@example.com',
            help='Email of the superuser to create or reuse.',
        )
        parser.add_argument(
            '--password',
            default='demo-pass-12345',
            help=(
                'Password set on both demo accounts, so the demo can be '
                'signed into without a separate createsuperuser run. It is '
                'set on every run, so an account of this name that already '
                'has a password you chose has it replaced.'
            ),
        )
        parser.add_argument(
            '--with-v2',
            action='store_true',
            help=(
                'Also seed a list the automation approved on its own, with '
                'rows held back and one of them challenged. This turns the '
                f'{SWITCH} switch ON, which changes how every list on this '
                'database is decided from here on.'
            ),
        )

    @transaction.atomic
    def handle(self, *args, **options):
        # This creates a superuser whose password is printed to the terminal
        # and documented in the repository. That is fine on a laptop and
        # nowhere else, so it refuses to run anywhere else rather than
        # trusting whoever typed it to have checked.
        if settings.ENVIRONMENT != 'Local':
            raise CommandError(
                f'This command creates demo accounts with a known password '
                f'and only runs against a local database. DJANGO_ENV is '
                f'"{settings.ENVIRONMENT}".'
            )

        # `User.save` lowercases the address, so two spellings that differ
        # only in case are one account. Comparing the raw options would let
        # `--moderator-email Same@example.com --contributor-email
        # same@example.com` past the check below and then hand both roles
        # to the same superuser, and an uppercase lookup afterwards would
        # miss the row it had just written and try to insert it again.
        moderator_email = options['moderator_email'].strip().lower()
        contributor_email = options['contributor_email'].strip().lower()

        if moderator_email == contributor_email:
            # The held-rows endpoints return early for a superuser, so one
            # account playing both parts would walk through the
            # contributor's pages without ever exercising the ownership
            # check that keeps one contributor out of another's list. The
            # demo would look right and prove nothing.
            raise CommandError(
                'The moderator and the contributor must be different '
                'accounts. A superuser can read any list, so a single '
                'account would demonstrate the contributor pages without '
                'ever testing who is allowed to see them.'
            )

        password = options['password']
        moderator = self._moderator(moderator_email, password)
        contributor = self._contributor(contributor_email, password)

        # Seeding a list behind an inactive switch produces a database full
        # of demo data and a site that looks untouched: every endpoint
        # answers 404 and none of the UI appears. Nothing in the output
        # would say why, so turn the feature on here rather than leave it
        # as a step to miss.
        self._turn_on(FEATURE_SWITCH, (
            'Guided moderation is reachable on this database now; with it '
            'off, every page this demo prints answers 404.'
        ))

        facility_list, source, report = self._seed_list(
            contributor, options['name']
        )
        self.stdout.write(self.style.SUCCESS(
            f'Created list {facility_list.pk} ("{facility_list.name}") with '
            f'{report.rows} rows, {report.tags_created} error tags and '
            f'{report.incomplete_rows} row(s) the checks did not finish.'
        ))

        held_list, challenged = None, None
        if options['with_v2']:
            held_list, challenged = self._seed_auto_approved_list(
                contributor, self._v2_name(options['name'])
            )

        self._report_what_to_open(
            facility_list, held_list, challenged, moderator, contributor,
            password,
        )

    def _turn_on(self, name, consequence):
        '''
        Activate a waffle switch this demo needs, and say what it changes.

        Both switches ship inactive. Turning one on changes behaviour for
        every list on this database, not only the demo's, which is worth
        saying out loud on a database someone may also be using for
        something else.
        '''
        switch, _ = Switch.objects.get_or_create(name=name)
        if switch.active:
            return
        switch.active = True
        switch.save()
        self.stdout.write(self.style.WARNING(
            f'Turned the {name} switch ON. {consequence} Turn it off in the '
            f'Django admin, under Waffle switches.'
        ))

    def _v2_name(self, name):
        '''
        Name the second list after the first, without overflowing the
        column. A `--name` close to the 200-character limit would otherwise
        fit on its own and fail on the suffix, which would surface as a raw
        database error after the first list had already been created.
        '''
        suffix = ' (approved automatically)'
        limit = FacilityList._meta.get_field('name').max_length
        return f'{name[:limit - len(suffix)]}{suffix}'

    def _seed_list(self, contributor, name, judged_every_row=False):
        '''
        A submitted list with the tags a finished run would have left on it.

        The tags are not written directly: the command builds the hand-off
        payload and puts it through `ingest_handoff`, so the demo exercises
        the shipping path rather than a shortcut around it.

        `judged_every_row` drops the row the run timed out on. A list with
        an unjudged row cannot be approved automatically - that is the
        guard, not a limitation - so the v2 list needs a run that finished.
        '''
        facility_list = FacilityList.objects.create(
            header=HEADER,
            file_name=f'demo-{uuid.uuid4().hex[:8]}.csv',
            name=name,
        )
        source = Source.objects.create(
            facility_list=facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=contributor,
        )

        for index, (country, row_name, address, _, _) in enumerate(ROWS):
            FacilityListItem.objects.create(
                source=source,
                row_index=index,
                status=FacilityListItem.PARSED,
                name=row_name,
                address=address,
                country_code=country,
                sector=['Apparel'],
                raw_data=f'{country},{row_name},{address}',
                raw_json={
                    'country': country, 'name': row_name, 'address': address,
                },
            )

        try:
            report = ingest_handoff(
                source, self._payload(facility_list, judged_every_row)
            )
        except Exception as exc:
            raise CommandError(f'ingest refused the demo payload: {exc}')
        return facility_list, source, report

    def _seed_auto_approved_list(self, contributor, name):
        '''
        A list the automation decided on its own, with rows held back.

        Everything v2 added needs a list in this state to be visible at all:
        the contributor's held rows, the moderator's queue of challenged
        rows, and every figure on the automation report. Built through
        `auto_approve` rather than by setting statuses, so what the demo
        shows is what the switch actually does.
        '''
        self._turn_on(SWITCH, (
            'Every list decided on this database from now on goes through '
            'automatic approval.'
        ))

        facility_list, source, report = self._seed_list(
            contributor, name, judged_every_row=True
        )
        # The run that just finished judged every row; the demo's payload
        # covers the whole list, so that is simply its row count.
        auto_approve(facility_list, source, checked_rows=report.rows)

        held = list(pending_queryset(source).order_by('row_index'))
        challenged = held[0] if held else None
        if challenged is not None:
            raise_request(challenged, contributor.admin, DEMO_REQUEST_MESSAGE)
        return facility_list, challenged

    def _report_what_to_open(
        self, facility_list, held_list, challenged, moderator, contributor,
        password,
    ):
        moderator_paths = [
            (
                f'/dashboard/guided-moderation/{facility_list.pk}',
                'the two sections, the email, approve or reject',
            ),
            (
                '/dashboard/list-automation-report',
                'what the checks have been doing',
            ),
        ]
        contributor_paths = []
        if held_list is not None:
            moderator_paths.append((
                f'/dashboard/guided-moderation/{held_list.pk}',
                'the queue of rows a contributor has challenged',
            ))
            contributor_paths = [
                (
                    f'/lists/{held_list.pk}',
                    'the list, with a button to the held rows',
                ),
                (
                    f'/lists/{held_list.pk}/held-rows',
                    'what is being held, and asking a person',
                ),
            ]

        # One column width for both blocks, so the descriptions line up
        # however wide the ids happen to be.
        width = max(
            len(path) for path, _ in moderator_paths + contributor_paths
        )

        def block(who, email, paths):
            self.stdout.write('')
            self.stdout.write(f'  {who}: {email}')
            for path, description in paths:
                self.stdout.write(f'    {path:<{width}}  {description}')

        self.stdout.write('')
        self.stdout.write(
            f'Sign in as either account with the password "{password}".'
        )
        block('Moderator (superuser)', moderator.email, moderator_paths)

        if held_list is None:
            self.stdout.write('')
            self.stdout.write(
                f'  Contributor: {contributor.admin.email}'
            )
            self.stdout.write(
                '    Nothing held yet. Re-run with --with-v2 to seed a list '
                'the automation approved on its own.'
            )
            return

        block('Contributor', contributor.admin.email, contributor_paths)
        if challenged is not None:
            self.stdout.write('')
            self.stdout.write(
                f'  Row {row_number_for(challenged.row_index)} of list '
                f'{held_list.pk} ("{challenged.address}") already has a '
                f'question waiting on it, so neither the held rows nor the '
                f'moderator queue starts empty.'
            )

    def _verify_email(self, user):
        '''
        Make a reused demo account signable-in.

        An account with no `EmailAddress` row counts as verified, which is
        why a freshly created one works. An account that registered through
        the UI and never confirmed has an unverified row, and the login
        endpoint refuses it however good its password is - so resetting the
        password would leave the demo looking set up and unusable. This is
        a local-only command creating accounts whose password it prints, so
        marking the address verified costs nothing that is not already
        given away.
        '''
        EmailAddress.objects.filter(user=user, verified=False).update(
            verified=True
        )

    def _moderator(self, email, password):
        user = User.objects.filter(email=email).first()
        if user is None:
            user = User.objects._create_user(
                email=email,
                password=password,
                is_superuser=True,
                is_staff=True,
                is_active=True,
                should_receive_newsletter=False,
                has_agreed_to_terms_of_service=True,
            )
        else:
            # Re-running the command should leave an account that can still
            # be signed into, whatever an earlier run or a hand edit did.
            user.is_superuser = True
            user.is_staff = True
            user.is_active = True
            user.set_password(password)
            user.save()
        self._verify_email(user)
        return user

    def _contributor(self, email, password):
        user, created = User.objects.get_or_create(
            email=email,
            defaults={'should_receive_newsletter': False},
        )
        if not created and user.is_superuser:
            # Different addresses are not by themselves the role separation
            # the guard above is after: a superuser reads any list, so this
            # account would pass the contributor walkthrough without ever
            # reaching the ownership check. Demoting someone's existing
            # account to make the demo work would be worse than stopping.
            raise CommandError(
                f'"{email}" is an existing superuser, so it cannot play the '
                f'contributor: a superuser can read any list and the '
                f'ownership checks would never be exercised. Pass '
                f'--contributor-email with an address that is not a '
                f'superuser.'
            )
        user.is_active = True
        user.has_agreed_to_terms_of_service = True
        user.set_password(password)
        user.save()
        self._verify_email(user)
        contributor, _ = Contributor.objects.get_or_create(
            admin=user,
            defaults={
                'name': 'Demo Contributor',
                'contrib_type': Contributor.OTHER_CONTRIB_TYPE,
            },
        )
        return contributor

    def _payload(self, facility_list, judged_every_row=False):
        '''
        The hand-off a finished run would produce.

        Row numbers are the pipeline's, counting the header as row 1, so the
        first data row is row 2 - the offset ingest translates.
        '''
        return {
            'contract_version': SUPPORTED_CONTRACT_VERSION,
            'list_id': str(facility_list.pk),
            'rows': [
                {
                    'row': index + 2,
                    'needs_review': needs_review and not judged_every_row,
                    'tags': [
                        {
                            'code': code,
                            'field': field,
                            'severity': (
                                'must_fix' if code in MUST_FIX
                                else 'internal_note'
                            ),
                        }
                        for code, field in tags
                    ],
                }
                for index, (_, _, _, tags, needs_review) in enumerate(ROWS)
            ],
        }
