import re
import secrets
from collections import namedtuple

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.db.models import Exists, OuterRef, Q
from waffle import get_waffle_flag_model, switch_is_active

from api.constants import FacilitiesQueryParams, FacilityClaimStatuses
from api.models.facility.claim_campaign import CAMPAIGN_CODE_REGEX
from api.models import (
    ClaimCampaign,
    ClaimCampaignSupplier,
    FacilityClaim,
    FacilityClaimInvite,
    FacilityList,
    FacilityListItem,
    Source,
)

# Claims campaigns are a premium feature, turned on per brand user: the
# user (or a group it's in, normally the group of the same name) must
# have this flag. Superusers always have it.
ACCESS_FLAG = 'claim_campaign_access'
# On top of access: the brand may also create its own campaigns.
SELF_SERVE_FLAG = 'claim_campaign_self_serve'
MAX_SUPPLIERS_PER_CAMPAIGN = 5000
# A list with more production locations than this is too large to load
# on one page, so a campaign can't be started from it: brands can't
# open it in the supplier picker, and staff can't create a campaign
# that covers all of a brand's lists when together they exceed it.
MAX_LIST_FACILITIES = 20000
# A supplier search returns at most this many facilities to choose from.
MAX_SEARCH_RESULTS = 500
# Search params that don't narrow the results, so a search made only of
# these would return the whole database.
NON_FILTER_SEARCH_PARAMS = frozenset({
    'sort_by',
    'page',
    'pageSize',
    'embed',
    'detail',
    'combine_contributors',
})

# Filters that still narrow the results but are too broad to count as a
# search on their own: `claim_status=unclaimed` matches nearly every
# facility, so alone it would let a brand pull the whole index into the
# candidate search that the at-least-one-filter rule is there to prevent
# (OSDEV-2877).
BROAD_FILTER_SEARCH_PARAMS = frozenset({
    FacilitiesQueryParams.CLAIM_STATUS,
})

# The only Facility fields a supplier row needs. Loading just these (with
# values_list() or only()) keeps rosters of thousands of locations cheap:
# FacilityListItem and Facility rows otherwise carry large columns such as
# raw_data, processing_results and the location geometry.
SupplierFacility = namedtuple(
    'SupplierFacility', ('id', 'name', 'country_code', 'is_closed')
)
SUPPLIER_FACILITY_FIELDS = SupplierFacility._fields

# Unambiguous characters for generated code suffixes (no 0/O, 1/I).
CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


CAMPAIGN_CODE_MAX_LENGTH = ClaimCampaign._meta.get_field('code').max_length
CAMPAIGN_CODE_RE = re.compile(CAMPAIGN_CODE_REGEX)


def normalize_campaign_code(value):
    """
    The campaign code in canonical form (trimmed, upper-case), or None
    when the value can't be a campaign code: empty, too long or not in
    the code format. Codes are stored upper-case, so a link typed in
    lower case still matches.
    """
    code = (value or '').strip().upper()
    if not code or len(code) > CAMPAIGN_CODE_MAX_LENGTH:
        return None
    if not CAMPAIGN_CODE_RE.match(code):
        return None
    return code


def is_active_campaign_code(code):
    """Whether the code belongs to an ACTIVE campaign."""
    code = normalize_campaign_code(code)
    return code is not None and ClaimCampaign.objects.filter(
        code=code,
        status=ClaimCampaign.Status.ACTIVE,
    ).exists()


def resolve_claim_campaign(facility, code):
    """
    Attribute a facility claim to an active claim campaign.

    A valid code for an ACTIVE campaign wins and marks the claim as
    submitted via a campaign link. Without a usable code, the claim is
    attributed only when exactly one ACTIVE campaign has the facility on
    its roster; an ambiguous match (two or more campaigns) attributes
    nothing. An invalid or unknown code never blocks the claim.

    A campaign's roster is its chosen suppliers when it has any;
    otherwise (v1 behavior) it is every facility on the contributor's
    currently-active uploaded lists (replaced lists do not count).

    While the claim_campaigns switch is off no attribution happens at
    all, so existing claim behavior is fully unchanged.

    Returns a (campaign, via_link) tuple.
    """
    if not switch_is_active('claim_campaigns'):
        return None, False

    code = normalize_campaign_code(code)
    if code:
        campaign = ClaimCampaign.objects.filter(
            code=code,
            status=ClaimCampaign.Status.ACTIVE,
        ).first()
        if campaign is not None:
            return campaign, True

    on_roster = ClaimCampaignSupplier.objects.filter(
        campaign=OuterRef('pk'),
        facility=facility,
    )
    # A location the brand removed from its list, or dissociated from,
    # no longer counts as on its lists.
    on_active_list = exclude_removed_list_items(
        FacilityListItem.objects.filter(
            facility=facility,
            source__is_active=True,
        )
    ).values('source__contributor')

    campaigns = list(
        ClaimCampaign.objects.filter(
            status=ClaimCampaign.Status.ACTIVE,
        ).filter(
            Q(Exists(on_roster))
            | (Q(uses_roster=False) & Q(contributor__in=on_active_list))
        )[:2]
    )
    if len(campaigns) == 1:
        return campaigns[0], False
    return None, False


def user_has_flag(user, flag_name):
    if user is None or not user.is_authenticated:
        return False
    flag = get_waffle_flag_model().get(flag_name)
    return bool(flag.pk and flag.is_active_for_user(user))


def campaign_permissions(user):
    """
    What the user may do with claims campaigns, for the React app: see
    them at all (the premium access flag) and create its own. Both are
    False while the claim_campaigns switch is off.
    """
    if not switch_is_active('claim_campaigns'):
        return {'access': False, 'self_serve': False}
    access = user_has_flag(user, ACCESS_FLAG)
    return {
        'access': access,
        'self_serve': access and user_has_flag(user, SELF_SERVE_FLAG),
    }


def get_claim_statuses(facility_ids):
    """
    Map each facility ID to its public claim status: 'claimed' (approved
    claim), 'pending' (pending claim) or 'unclaimed'. Denied and revoked
    claims read as 'unclaimed', matching the public v1 API.

    Always read live from the claims table (nothing is cached), so a
    supplier that claims after the campaign was created shows as such on
    the next page load.
    """
    statuses = {}
    claims = FacilityClaim.objects.filter(
        facility_id__in=facility_ids,
        status__in=[
            FacilityClaimStatuses.APPROVED,
            FacilityClaimStatuses.PENDING,
        ],
    ).values_list('facility_id', 'status')
    for facility_id, status in claims:
        # An approved claim outranks a pending one.
        if statuses.get(facility_id) != 'claimed':
            statuses[facility_id] = (
                'claimed'
                if status == FacilityClaimStatuses.APPROVED
                else 'pending'
            )
    return {
        facility_id: statuses.get(facility_id, 'unclaimed')
        for facility_id in facility_ids
    }


def get_item_facilities(items):
    """
    The distinct production locations the given list items are matched
    to, in the items' order (first occurrence wins), loading only the
    fields a supplier row needs.
    """
    facilities = {}
    rows = items.values_list(
        'facility_id',
        'facility__name',
        'facility__country_code',
        'facility__is_closed',
    )
    for row in rows:
        facilities.setdefault(row[0], SupplierFacility(*row))
    return list(facilities.values())


def serialize_suppliers(facilities):
    """
    Supplier rows (with claim status) for an iterable of facilities: any
    objects with id, name, country_code and is_closed attributes, such
    as SupplierFacility rows or Facility/FacilityIndex instances loaded
    with only(*SUPPLIER_FACILITY_FIELDS).
    """
    facilities = list(facilities)
    statuses = get_claim_statuses([facility.id for facility in facilities])
    return [
        {
            'os_id': facility.id,
            'name': facility.name,
            'country_code': facility.country_code,
            'claim_status': statuses[facility.id],
            # Closed facilities can't be added to a campaign; one already
            # on a roster stays, shown as closed.
            'is_closed': bool(getattr(facility, 'is_closed', False)),
        }
        for facility in facilities
    ]


def search_campaign_candidates(query_params):
    """
    Facilities matching the public search filters, for a brand choosing
    campaign suppliers from a search. Closed facilities are left out
    because they can't be added to a campaign. Returns (total count,
    the first MAX_SEARCH_RESULTS facilities by name).
    """
    from api.models.facility.facility_index import FacilityIndex

    queryset = (
        FacilityIndex.objects.filter_by_query_params(query_params)
        .exclude(is_closed=True)
        .order_by('name', 'id')
        .only(*SUPPLIER_FACILITY_FIELDS)
    )
    return queryset.count(), list(queryset[:MAX_SEARCH_RESULTS])


def has_search_filter(query_params):
    return any(
        value.strip()
        for key in query_params.keys()
        if key not in NON_FILTER_SEARCH_PARAMS
        and key not in BROAD_FILTER_SEARCH_PARAMS
        for value in query_params.getlist(key)
    )


def get_contributor_list_sources(contributor):
    """The contributor's active uploaded lists, newest first."""
    return (
        Source.objects.filter(
            contributor=contributor,
            source_type=Source.LIST,
            is_active=True,
            facility_list__isnull=False,
        )
        .select_related('facility_list')
        .order_by('-created_at')
    )


# The candidate "list" standing for everything the brand added through
# the API (one SINGLE source per submission) rather than by uploading a
# list file, so API-only contributors can pick suppliers too.
API_SOURCE_ID = 'api'
API_SOURCE_NAME = 'Locations added through the API'

# Item statuses still on their way to a match. A list with items in
# these states is still being processed.
PROCESSING_ITEM_STATUSES = (
    FacilityListItem.UPLOADED,
    FacilityListItem.PARSED,
    FacilityListItem.GEOCODED,
)


def get_contributor_api_items(contributor, matched=True):
    """
    Items the contributor submitted through the API: the matched ones,
    or (matched=False) all of them, whatever their status.
    """
    items = FacilityListItem.objects.filter(
        source__contributor=contributor,
        source__source_type=Source.SINGLE,
        source__is_active=True,
    )
    if matched:
        items = items.filter(facility__isnull=False)
    return exclude_removed_list_items(items)


def count_awaiting_confirmation(items):
    """
    Rows OS Hub found possible matches for and that wait for the
    contributor to confirm or reject one (POTENTIAL_MATCH). They have no
    production location yet, so they can't be invited until then.
    """
    return items.filter(status=FacilityListItem.POTENTIAL_MATCH).count()


def count_facilities(items):
    return items.values('facility_id').distinct().count()


def is_too_large(facility_count):
    return facility_count > MAX_LIST_FACILITIES


def count_list_facilities(source):
    """Distinct matched production locations still on one list."""
    return count_facilities(
        exclude_removed_list_items(
            FacilityListItem.objects.filter(
                source=source,
                facility__isnull=False,
            )
        )
    )


def count_contributor_facilities(contributor):
    """
    Distinct production locations on all the contributor's active lists
    and API submissions: the size of a campaign without chosen suppliers.
    """
    return count_facilities(
        exclude_removed_list_items(
            FacilityListItem.objects.filter(
                source__contributor=contributor,
                source__is_active=True,
                facility__isnull=False,
            )
        )
    )


def too_large_message(facility_count):
    return (
        f'This list has {facility_count:,} production locations. A '
        f'campaign can only be started from a list of up to '
        f'{MAX_LIST_FACILITIES:,}. Use search to choose suppliers instead.'
    )


def describe_list_source(source):
    """
    One entry of the step 1 list picker. A list is `pending` while OS
    Hub staff are still moderating it or its rows are still being
    processed; until then it may have no matched suppliers yet.
    """
    items = FacilityListItem.objects.filter(source=source)
    pending = (
        source.facility_list.status == FacilityList.PENDING
        or items.filter(status__in=PROCESSING_ITEM_STATUSES).exists()
    )
    awaiting_confirmation = count_awaiting_confirmation(
        exclude_removed_list_items(items)
    )
    supplier_count = count_list_facilities(source)
    return {
        'id': source.facility_list.id,
        'name': source.facility_list.name,
        'kind': 'list',
        'is_public': source.is_public,
        'created_at': source.created_at,
        'pending': pending,
        'awaiting_confirmation': awaiting_confirmation,
        'supplier_count': supplier_count,
        'too_large': is_too_large(supplier_count),
    }


def describe_api_source(contributor):
    """
    The step 1 entry for the contributor's API submissions, or None if
    it has none that are matched, still processing, or waiting for it to
    confirm a match.
    """
    items = get_contributor_api_items(contributor)
    supplier_count = count_facilities(items)
    all_items = get_contributor_api_items(contributor, matched=False)
    pending = all_items.filter(
        status__in=PROCESSING_ITEM_STATUSES
    ).exists()
    awaiting_confirmation = count_awaiting_confirmation(all_items)
    if not (supplier_count or pending or awaiting_confirmation):
        return None
    return {
        'id': API_SOURCE_ID,
        'name': API_SOURCE_NAME,
        'kind': 'api',
        # Each API submission has its own public/private setting; the
        # entry is private if any of them is.
        'is_public': not all_items.filter(source__is_public=False).exists(),
        'created_at': None,
        'pending': pending,
        'awaiting_confirmation': awaiting_confirmation,
        'supplier_count': supplier_count,
        'too_large': is_too_large(supplier_count),
    }


def get_api_facilities(contributor):
    """
    The distinct matched production locations the contributor added
    through the API, oldest submission first.
    """
    return get_item_facilities(
        get_contributor_api_items(contributor).order_by(
            'source__created_at', 'id'
        )
    )


def close_contributor_campaigns(contributor):
    """
    Close every active campaign the contributor owns, before the
    contributor is deleted. The campaigns themselves are kept (their
    owner becomes empty), so claims already attributed to them keep that
    attribution; closing them stops new claims from being attributed to
    a campaign nobody owns. Returns how many were closed.
    """
    return ClaimCampaign.objects.filter(
        contributor=contributor,
        status=ClaimCampaign.Status.ACTIVE,
    ).update(
        status=ClaimCampaign.Status.CLOSED,
        updated_at=timezone.now(),
    )


def close_campaign(campaign):
    """
    Close a campaign. It stops collecting: new claims are no longer
    attributed to it. Claims
    already attributed keep their campaign. Closing twice is a no-op.
    """
    if campaign.status != ClaimCampaign.Status.CLOSED:
        campaign.status = ClaimCampaign.Status.CLOSED
        campaign.save(update_fields=['status', 'updated_at'])
    return campaign


def exclude_removed_list_items(items):
    """
    Drop list items the contributor has since removed from the list:
    either the item itself was removed, or its match to a production
    location was dissociated (the facility link stays on the item).
    Mirrors the REMOVED filter on the facility list items endpoint.
    """
    return items.exclude(status=FacilityListItem.ITEM_REMOVED).exclude(
        facilitymatch__is_active=False
    )


def get_list_facilities(source):
    """
    The distinct matched production locations still on one uploaded
    list, in upload order.
    """
    return get_item_facilities(
        exclude_removed_list_items(
            FacilityListItem.objects.filter(
                source=source,
                facility__isnull=False,
            )
        ).order_by('row_index')
    )


def make_code_prefix(contributor_name):
    words = re.findall(r'[A-Za-z0-9]+', contributor_name or '')
    return (words[0] if words else 'CAMPAIGN').upper()[:12]


def generate_campaign_code(contributor_name):
    prefix = make_code_prefix(contributor_name)
    suffix = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(6))
    return f'{prefix}-{suffix}'


def create_campaign_with_suppliers(contributor, name, facility_ids):
    """
    Create an ACTIVE campaign for the contributor with an explicit
    supplier roster. Retries code generation in the (unlikely) event of
    a collision.
    """
    for _ in range(5):
        try:
            with transaction.atomic():
                campaign = ClaimCampaign.objects.create(
                    contributor=contributor,
                    uses_roster=True,
                    name=name,
                    code=generate_campaign_code(contributor.name),
                )
                ClaimCampaignSupplier.objects.bulk_create(
                    [
                        ClaimCampaignSupplier(
                            campaign=campaign,
                            facility_id=facility_id,
                        )
                        for facility_id in dict.fromkeys(facility_ids)
                    ]
                )
                return campaign
        except IntegrityError:
            continue
    raise IntegrityError('Could not generate a unique campaign code.')


def move_campaign_suppliers(from_facility, to_facility):
    """
    Carry campaign rosters and sent invites over when a production
    location is merged into (or replaced by) another, so the campaign
    keeps the supplier under its surviving OS ID. Without this the
    roster rows would be cascade-deleted with the old facility, and a
    campaign that lost its whole roster would fall back to the v1
    every-list-facility roster.
    """
    already_on = set(
        ClaimCampaignSupplier.objects.filter(
            facility=to_facility,
        ).values_list('campaign_id', flat=True)
    )
    entries = ClaimCampaignSupplier.objects.filter(facility=from_facility)
    entries.filter(campaign_id__in=already_on).delete()
    entries.update(facility=to_facility)

    FacilityClaimInvite.objects.filter(facility=from_facility).update(
        facility=to_facility
    )
