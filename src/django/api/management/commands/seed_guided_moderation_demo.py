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

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.list_automation import SUPPORTED_CONTRACT_VERSION, ingest_handoff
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

    @transaction.atomic
    def handle(self, *args, **options):
        contributor = self._contributor(options['contributor_email'])
        facility_list = FacilityList.objects.create(
            header=HEADER,
            file_name=f'demo-{uuid.uuid4().hex[:8]}.csv',
            name=options['name'],
        )
        source = Source.objects.create(
            facility_list=facility_list,
            source_type=Source.LIST,
            is_active=True,
            is_public=True,
            contributor=contributor,
        )

        for index, (country, name, address, _, _) in enumerate(ROWS):
            FacilityListItem.objects.create(
                source=source,
                row_index=index,
                status=FacilityListItem.PARSED,
                name=name,
                address=address,
                country_code=country,
                sector=['Apparel'],
                raw_data=f'{country},{name},{address}',
                raw_json={
                    'country': country, 'name': name, 'address': address,
                },
            )

        try:
            report = ingest_handoff(source, self._payload(facility_list))
        except Exception as exc:
            raise CommandError(f'ingest refused the demo payload: {exc}')

        self.stdout.write(self.style.SUCCESS(
            f'Created list {facility_list.pk} ("{facility_list.name}") with '
            f'{report.rows} rows, {report.tags_created} error tags and '
            f'{report.incomplete_rows} row(s) the checks did not finish.'
        ))
        self.stdout.write(
            f'Open /dashboard/guided-moderation/{facility_list.pk} as a '
            f'superuser.'
        )

    def _contributor(self, email):
        user, _ = User.objects.get_or_create(
            email=email,
            defaults={'should_receive_newsletter': False},
        )
        contributor, _ = Contributor.objects.get_or_create(
            admin=user,
            defaults={
                'name': 'Demo Contributor',
                'contrib_type': Contributor.OTHER_CONTRIB_TYPE,
            },
        )
        return contributor

    def _payload(self, facility_list):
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
                    'needs_review': needs_review,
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
