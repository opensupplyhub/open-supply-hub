'''
Put several submitted lists in front of guided moderation at once.

One list shows that the page works. A queue of them is what a moderator
actually meets, and the shapes that matter are not all in one list: a list
with nothing to remove still has to be approved, a list where the checks did
not finish cannot be approved automatically at all, and a list long enough to
scroll is the one that shows whether sorting and the two sections hold up.

The rows here are run through the same stand-in rules as `check_list_locally`
and the same ingest as the endpoint, so the tags are whatever the rules
actually find rather than a fixture someone wrote to match. Local development
only.
'''

import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.list_automation import IngestError, ingest_handoff
from api.list_automation.auto_approval import (
    SWITCH as AUTO_APPROVE_SWITCH,
    AutoApprovalError,
    auto_approve,
)
from api.management.commands.check_list_locally import CODES, build_payload
from waffle.models import Switch

from api.models import (
    Contributor,
    FacilityList,
    FacilityListItem,
    ListErrorTag,
    Source,
    User,
)

HEADER = 'country,name,address'
DEFAULT_CONTRIBUTOR = 'demo-contributor@example.com'

CLEAN = (
    ('BD', 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka 1216'),
    ('BD', 'Padma Apparel Works', '48 Gulshan Avenue, Dhaka 1212'),
    ('VN', 'Saigon Knitwear Company', '45 Nguyen Trai, Ho Chi Minh City'),
    ('IN', 'Shree Garments Private Limited', '9 Anna Salai, Chennai 600002'),
    ('PK', 'Lahore Apparel Mills', 'Plot 7, Sundar Industrial Estate'),
    ('ID', 'Bandung Garment Works', 'Jl. Soekarno Hatta 210, Bandung'),
    ('TR', 'Izmir Tekstil Sanayi', 'Ataturk Caddesi 102, Izmir'),
    ('CN', 'Ningbo Weaving Factory', '88 Zhongshan Road, Ningbo'),
)

# One row per thing the rules can find, so the taxonomy is visible in a
# single page rather than spread over a database.
EVERY_PROBLEM = (
    ('BD', 'Dhaka Knitwear', 'PO Box 4417, Dhaka'),
    ('VN', '', '45 Nguyen Trai, Ho Chi Minh City'),
    ('IN', 'Shree Garments', ''),
    ('', 'Karachi Weaving Mills', '14 Korangi Industrial Area, Karachi'),
    ('', '', ''),
    ('CN', 'Contact: Li Wei, +86 139 0000 1111', '88 Zhongshan Road'),
    ('CN', 'Shanghai Mills', 'sales@example.com, Zhongshan Road 4'),
    ('CN', '上海纺织有限公司', '88 Zhongshan Road, Shanghai'),
    ('BD', 'Two Sites Ltd', '12 Mirpur Road; 9 Gulshan Avenue'),
    ('BD', 'Delta Mills', '12 Mirpur Road, Dhaka 1216'),
    ('BD', 'delta mills', '9 Gulshan Avenue, Dhaka 1212'),
    ('BD', 'Fragment Textiles', 'Mirpur Road'),
    # Rows carrying several errors at once. A real list is full of them,
    # and one error per row would never show a moderator what a row looks
    # like when the findings stack up - or that clearing one critical error
    # does not move a row that still has another.
    ('', 'Contact: +880 171 000 0000', 'PO Box 99, Dhaka'),
    ('CN', '上海纺织 +86 139 0000 1111', '88 Zhongshan Rd; 9 Nanjing Rd'),
)

MIXED = (
    ('BD', 'Everbright Textiles Ltd', '12 Mirpur Road, Dhaka 1216'),
    ('BD', 'Dhaka Knitwear', 'PO Box 4417, Dhaka'),
    ('VN', 'Saigon Knitwear Company', '45 Nguyen Trai, Ho Chi Minh City'),
    ('IN', '', '9 Anna Salai, Chennai 600002'),
    ('PK', 'Lahore Apparel Mills', 'Plot 7, Sundar Industrial Estate'),
    ('ID', 'Bandung Garment Works', 'Jl. Soekarno Hatta 210, Bandung'),
    ('TR', 'Izmir Tekstil Sanayi', ''),
    ('CN', 'Ningbo Weaving Factory', '88 Zhongshan Road, Ningbo'),
    ('BD', 'Padma Apparel Works', '48 Gulshan Avenue, Dhaka 1212'),
    ('LK', 'Colombo Textile Holdings', 'Galle Road 221, Colombo 00300'),
    ('KH', 'Phnom Penh Sewing Co', 'National Road 4, Phnom Penh'),
    ('MM', 'Yangon Garment Limited', 'Hlaing Tharyar Industrial Zone'),
    ('', '', 'PO Box 7, Dhaka'),
)

# Base rows for the long list, cycled with a running number so every name is
# its own - except the pair that is deliberately repeated.
LONG_BASE = (
    ('BD', 'Mirpur Textiles', '12 Mirpur Road, Dhaka 1216'),
    ('VN', 'Nguyen Trai Knitwear', '45 Nguyen Trai, Ho Chi Minh City'),
    ('IN', 'Anna Salai Garments', '9 Anna Salai, Chennai 600002'),
    ('PK', 'Sundar Apparel', 'Plot 7, Sundar Industrial Estate, Lahore'),
    ('ID', 'Soekarno Hatta Works', 'Jl. Soekarno Hatta 210, Bandung'),
    ('TR', 'Ataturk Caddesi Tekstil', 'Ataturk Caddesi 102, Izmir'),
    ('LK', 'Galle Road Holdings', 'Galle Road 221, Colombo 00300'),
)
LONG_ROWS = 45


def _long_list():
    '''
    A list long enough that the page has to scroll, sort and paginate.

    Problems are spread through it on a stride rather than bunched at the
    top, so the two sections interleave the way a real list does and a
    moderator has to sort to find anything.
    '''
    rows = []
    for index in range(LONG_ROWS):
        country, name, address = LONG_BASE[index % len(LONG_BASE)]
        name = f'{name} {index + 1}'
        if index % 7 == 3:
            address = f'PO Box {4000 + index}, {address.split(",")[-1]}'
        if index % 11 == 5:
            name = ''
        rows.append((country, name, address))
    # One repeated name, which is a cross-row finding and cannot be seen by
    # looking at a row on its own.
    if len(rows) > 20:
        rows[20] = (rows[2][0], rows[2][1], rows[20][2])
    return tuple(rows)


SAMPLES = (
    (
        'Sample 1 - nothing to remove',
        CLEAN,
        0,
        'Approve still has to be clicked, with an empty to-remove section.',
    ),
    (
        'Sample 2 - one of every problem',
        EVERY_PROBLEM,
        0,
        'Every tag the stand-in rules can find, one per row.',
    ),
    (
        'Sample 3 - a realistic mix',
        MIXED,
        0,
        'Mostly fine, a few rows to decide on. The ordinary case.',
    ),
    (
        'Sample 4 - the checks did not finish',
        MIXED,
        3,
        'Three unjudged rows, so this one cannot be approved automatically.',
    ),
    (
        'Sample 6 - guided review against plain review',
        MIXED,
        0,
        'For showing the two review paths side by side. The automated '
        'checks have run and split it: some rows carry a critical error '
        'and some are clean. Left for a moderator on purpose, so the same '
        'list can be opened both ways - guided moderation, which shows '
        'that split, and the plain list page, which shows the same rows '
        'with none of it.',
    ),
    (
        'Sample 5 - long enough to scroll',
        None,
        0,
        f'{LONG_ROWS} rows, problems spread through them, for sorting and '
        f'the scrolling box.',
    ),
)


class Command(BaseCommand):
    help = (
        'Create several submitted lists of different shapes, already '
        'checked and ready to moderate. Local development only.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--contributor-email',
            default=DEFAULT_CONTRIBUTOR,
            help=(
                'The contributor these lists belong to. Defaults to the '
                'account seed_guided_moderation_demo creates.'
            ),
        )
        parser.add_argument(
            '--auto-approve',
            action='store_true',
            help=(
                'Hand each list to automatic approval afterwards, the way '
                'the hand-off endpoint does, instead of leaving it for a '
                'moderator. Turns the auto-approval switch on.'
            ),
        )
        parser.add_argument(
            '--prefix',
            default='',
            help=(
                'Put this in front of every list name, to tell one run from '
                'another on a database you have seeded before.'
            ),
        )
        parser.add_argument(
            '--compare',
            action='store_true',
            help=(
                'Seed one matched pair instead of the full set: the same '
                'rows waiting for a moderator and approved automatically, '
                'so normal, guided and automatic review can be put side by '
                'side. Turns the auto-approval switch on.'
            ),
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.ENVIRONMENT != 'Local':
            raise CommandError(
                f'This command invents automated-check results and only '
                f'runs against a local database. DJANGO_ENV is '
                f'"{settings.ENVIRONMENT}".'
            )

        contributor = self._contributor(options['contributor_email'])
        severities = self._severities()
        prefix = options['prefix'].strip()
        automatic = options['auto_approve']
        if automatic or options['compare']:
            self._turn_on_auto_approval()

        if options['compare']:
            self._seed_comparison(contributor, severities, prefix)
            return

        created = []
        for name, rows, incomplete, note in SAMPLES:
            if rows is None:
                rows = _long_list()
            full_name = f'{prefix} {name}'.strip() if prefix else name
            facility_list, tagged, outcome = self._seed(
                contributor, full_name, rows, incomplete, severities,
                automatic,
            )
            created.append((facility_list, len(rows), tagged, note, outcome))

        self._report(created, automatic)

    def _seed_comparison(self, contributor, severities, prefix):
        '''
        Seed the same rows twice, so the three reviews can be compared.

        There are three ways to review a list and only two list states
        behind them, which is the thing worth seeing: normal and guided
        review are the *same* pending list under two interfaces, and the
        difference is entirely in what the moderator is shown. Automatic
        review is the one that is actually a different state.

        Both lists hold identical rows for that reason. A comparison where
        the content differs shows the content, not the review.
        '''
        def name_for(suffix):
            full = f'Comparison - {suffix}'
            return f'{prefix} {full}'.strip() if prefix else full

        waiting, waiting_tags, _ = self._seed(
            contributor, name_for('waiting for a moderator'), MIXED, 0,
            severities, False,
        )
        approved, _, outcome = self._seed(
            contributor, name_for('approved automatically'), MIXED, 0,
            severities, True,
        )
        self._report_comparison(waiting, waiting_tags, approved, outcome)

    def _third_note(self, approved, outcome):
        '''
        Describe the third list by what happened to it, not by what was
        meant to.

        With the rows this seeds, automatic approval always takes the list,
        so the second branch is unreachable today. It is here because the
        first branch asserts that rows were published, and a sample that
        grows an unjudged row later would make that assertion false while
        the heading above it still read "no moderator at all".
        '''
        # Both decided states. A list holding rows is IN_PROGRESS rather
        # than APPROVED, and that is the usual outcome here - reading only
        # APPROVED claimed nothing had been published when most of it had.
        if approved.status in FacilityList.PUBLISHED_STATUSES:
            return (
                f'{outcome}. The clean rows went out on their own; the '
                f'flagged ones are waiting for the contributor to fix.'
            )
        return (
            f'{outcome}. Nothing was published, so this list is waiting '
            f'for a moderator like the one above it - which makes this a '
            f'comparison of two things rather than three.'
        )

    def _report_comparison(self, waiting, tags, approved, outcome):
        self.stdout.write(self.style.SUCCESS(
            f'Seeded the same {len(MIXED)} rows twice, {tags} tag(s) on '
            f'each. Three ways to review them:'
        ))
        self.stdout.write('')
        for heading, note, paths in (
            (
                '1. Normal review - what a moderator sees today',
                'No automation. Every row looks alike; nothing is sorted '
                'or flagged, and the moderator reads all of them.',
                (f'/lists/{waiting.pk}',),
            ),
            (
                '2. Guided review - the same list, same state',
                'The checks have split the rows into what to remove and '
                'what to approve. Nothing has been decided: a moderator '
                'still presses Approve or Reject.',
                (f'/dashboard/guided-moderation/{waiting.pk}',),
            ),
            (
                '3. Automatic review - no moderator at all',
                self._third_note(approved, outcome),
                (
                    f'/dashboard/guided-moderation/{approved.pk}',
                    f'/lists/{approved.pk}/held-rows',
                ),
            ),
        ):
            self.stdout.write(self.style.SUCCESS(f'  {heading}'))
            for path in paths:
                self.stdout.write(f'    {path}')
            self.stdout.write(f'    {note}')
            self.stdout.write('')
        self.stdout.write(
            'Open 1 and 2 as a superuser, side by side: they are one list, '
            'so every difference between them is the automation. The '
            'held-rows page under 3 is what the contributor sees, signed '
            'in as the account that owns the list.'
        )

    def _turn_on_auto_approval(self):
        '''
        Turn the auto-approval switch on, and say so.

        It changes how every list decided on this database behaves, not
        only the ones seeded here, which is worth saying out loud on a
        database someone may also be using for something else.
        '''
        switch, _ = Switch.objects.get_or_create(name=AUTO_APPROVE_SWITCH)
        if switch.active:
            return
        switch.active = True
        switch.save()
        self.stdout.write(self.style.WARNING(
            f'Turned the {AUTO_APPROVE_SWITCH} switch ON. Every list '
            f'decided on this database from now on goes through automatic '
            f'approval. Turn it off in the Django admin, under Waffle '
            f'switches.'
        ))

    def _auto_approve(self, facility_list, source, checked_rows):
        '''
        Approve the list the way the hand-off endpoint would.

        A refusal is reported, not raised. A list automatic approval will
        not take is not a failure here - it is the guard doing its job, and
        seeing one list refuse while the others go through is most of what
        there is to understand about when a moderator is still needed.
        '''
        try:
            report = auto_approve(facility_list, source, checked_rows)
        except AutoApprovalError as exc:
            return f'left for a moderator: {exc}'
        return (
            f'approved automatically: {report.approved_rows} row(s) '
            f'published, {report.pending_rows} held for the contributor'
        )

    def _contributor(self, email):
        email = email.strip().lower()
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist as exc:
            raise CommandError(
                f'No account for {email}. Run '
                f'seed_guided_moderation_demo first - it creates the '
                f'contributor and a moderator to sign in as - or pass '
                f'--contributor-email for an account that exists.'
            ) from exc
        return self._contributor_record(user)

    def _contributor_record(self, user):
        '''
        The contributor row the account needs to own a list, made if the
        account has none.

        An account made with `createsuperuser` has no contributor, so
        pointing this command at your own login failed with an error whose
        fix was a shell snippet. Nothing here is a judgement about who
        should be a contributor on a real instance: this command only runs
        against a local database, and it has just been asked to give this
        account lists, which is the thing a contributor record is for.
        '''
        contributor, made = Contributor.objects.get_or_create(
            admin=user,
            defaults={
                'name': user.email.split('@')[0] or 'Local demo',
                'contrib_type': Contributor.OTHER_CONTRIB_TYPE,
            },
        )
        if made:
            self.stdout.write(self.style.WARNING(
                f'{user.email} had no contributor record, so one was '
                f'created to own these lists. That account now appears as '
                f'a contributor named "{contributor.name}" - rename it in '
                f'the Django admin, under Contributors.'
            ))
        return contributor

    def _severities(self):
        found = dict(
            ListErrorTag.objects
            .filter(code__in=CODES, is_active=True)
            .values_list('code', 'severity')
        )
        missing = sorted(set(CODES) - set(found))
        if missing:
            raise CommandError(
                f"These codes are not in the error tag catalog, or are no "
                f"longer active in it: {', '.join(missing)}. Has migration "
                f"0294 run?"
            )
        return {
            code: 'must_fix'
            if severity == ListErrorTag.Severity.MUST_FIX
            else 'internal_note'
            for code, severity in found.items()
        }

    def _seed(
        self, contributor, name, rows, incomplete, severities, automatic,
    ):
        facility_list = FacilityList.objects.create(
            header=HEADER,
            file_name=f'sample-{uuid.uuid4().hex[:8]}.csv',
            name=name,
        )
        source = Source.objects.create(
            facility_list=facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=contributor,
        )
        items = [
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
                    'country': country,
                    'name': row_name,
                    'address': address,
                },
            )
            for index, (country, row_name, address) in enumerate(rows)
        ]

        payload = build_payload(
            facility_list, items, severities, incomplete
        )
        try:
            report = ingest_handoff(source, payload)
        except IngestError as exc:
            raise CommandError(
                f'The hand-off for "{name}" was refused: {exc}'
            ) from exc

        outcome = ''
        if automatic:
            outcome = self._auto_approve(
                facility_list, source, report.rows
            )
        return facility_list, report.tags_created, outcome

    def _report(self, created, automatic):
        self.stdout.write(self.style.SUCCESS(
            f'Created {len(created)} list(s), each already checked and '
            + ('handed to automatic approval.' if automatic
               else 'waiting for a decision.')
        ))
        self.stdout.write('')
        for facility_list, rows, tagged, note, outcome in created:
            self.stdout.write(
                f'  /dashboard/guided-moderation/{facility_list.pk}'.ljust(42)
                + f'{rows} rows, {tagged} tag(s)'
            )
            # The same list without any of the automation's help. Printed
            # beside the guided link because the pair is the comparison:
            # what a moderator sees today, and what they would see with
            # the checks' split in front of them.
            self.stdout.write(
                f'  /lists/{facility_list.pk}'.ljust(42)
                + 'the same list, plain review'
            )
            self.stdout.write(f'      {facility_list.name}')
            self.stdout.write(f'      {note}')
            if outcome:
                self.stdout.write(f'      {outcome}')
            self.stdout.write('')
        self.stdout.write(
            'Sign in as a superuser. They are also under Dashboard - View '
            'Contributor Lists, with a Guided link on each.'
        )
        if not automatic:
            self.stdout.write(
                'All of these are PENDING, so they are in the moderation '
                'queue at /dashboard/lists/?status=PENDING. Open one by '
                'both links above to show guided review against plain '
                'review on the same rows.'
            )
        if automatic:
            self.stdout.write(
                'The approved ones show their held rows rather than two '
                'sections. The contributor sees those at /lists/<id>/'
                'held-rows, signed in as the account that owns them.'
            )
