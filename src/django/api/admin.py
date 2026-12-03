import json
import logging

from django import forms
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.urls import path
from django.contrib import admin, messages
from django.contrib.admin import AdminSite
from django.contrib.admin.utils import unquote
from django.contrib.gis.admin import GISModelAdmin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from django.shortcuts import render
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _
from api.models.claim_profile_option import (
    ClaimAffiliation,
    ClaimCertification,
)
from api.models.claim_profile_option_admin import (
    ClaimAffiliationAdmin,
    ClaimCertificationAdmin,
)
from api.models.polygon import Polygon
from api.models.polygon_admin import PolygonAdmin
from api.models.zone_set import Zone, ZoneSet
from api.models.zone_set_admin import ZoneAdmin, ZoneSetAdmin
from api.models.sector_group import SectorGroup
from api.models.partner_field_group import PartnerFieldGroup
from api.models.announcement_banner import AnnouncementBanner
from api.models.wage_indicator_country_data import WageIndicatorCountryData
from api.models.wage_indicator_link_text_config import (
    WageIndicatorLinkTextConfig
)
from api.models.us_county_tigerline import USCountyTigerline
from api.models.partner_data_file_upload import PartnerDataFileUpload
from api.partner_data_file_upload.batch import (
    submit_partner_data_file_upload_job,
)
from api.partner_data_file_upload.errors import format_upload_processing_error
from allauth.account.models import EmailAddress
from simple_history.admin import SimpleHistoryAdmin
from waffle.models import Flag, Sample, Switch
from waffle.admin import FlagAdmin, SampleAdmin, SwitchAdmin

from api import models
from api.models.partner_field import PartnerField
from api.models.partner_field_admin import PartnerFieldAdmin

from api.reports import get_report_names, run_report

logger = logging.getLogger(__name__)


class ApiAdminSite(AdminSite):
    site_header = 'Open Supply Hub Admin'

    def get_urls(self):
        base_urls = super(ApiAdminSite, self).get_urls()
        urls = [
            path('reports/<str:name>/',
                 self.admin_view(self.report_view)),
            path('reports/', self.admin_view(self.reports_list_view),
                 name='reports')
        ]
        return urls + base_urls

    def report_view(self, request, name):
        context = run_report(name)
        return render(request, 'reports/report.html', context)

    def reports_list_view(self, request):
        return render(request, 'reports/reports.html', {
            'names': get_report_names()
        })


admin_site = ApiAdminSite()


class OarUserAdmin(UserAdmin):
    exclude = ('last_name', 'date_joined', 'first_name', 'username')
    fieldsets = (
        (None, {'fields': ('email', 'is_staff', 'is_superuser', 'is_active',
                           'should_receive_newsletter',
                           'has_agreed_to_terms_of_service',
                           'groups', 'burst_rate', 'sustained_rate',
                           'data_upload_rate')}),
    )
    search_fields = ('email',)
    list_display = ('email', 'is_active')


class FacilityCandidateFilter(admin.SimpleListFilter):
    """
    Default-on "Confirmed only" filter for the Facility changelist.

    ``FacilityHistoryAdmin.get_queryset`` opts in to candidates so the
    change, history and delete views can resolve one. This filter puts the
    ``Facility.objects`` default back on the changelist: with no parameter
    in the URL it behaves as "Confirmed only", so staff only ever see
    candidates after choosing "Candidates only" or "All". Django's built-in
    "All" choice (which clears the parameter) is replaced for that reason.
    """
    title = 'candidate status'
    parameter_name = 'candidate'

    CONFIRMED = 'confirmed'
    CANDIDATES = 'candidates'
    ALL = 'all'

    def lookups(self, request, model_admin):
        return (
            (self.CONFIRMED, 'Confirmed only'),
            (self.CANDIDATES, 'Candidates only'),
            (self.ALL, 'All'),
        )

    def value(self):
        return super().value() or self.CONFIRMED

    def choices(self, changelist):
        for lookup, title in self.lookup_choices:
            yield {
                'selected': self.value() == lookup,
                'query_string': changelist.get_query_string(
                    {self.parameter_name: lookup}
                ),
                'display': title,
            }

    def queryset(self, request, queryset):
        if self.value() == self.CANDIDATES:
            return queryset.filter(is_candidate=True)
        if self.value() == self.ALL:
            return queryset
        return queryset.filter(is_candidate=False)


class FacilityHistoryAdmin(GISModelAdmin, SimpleHistoryAdmin):
    """
    Candidate treatment (OSDEV-3379):

    * The changelist shows confirmed facilities only, until staff pick
      "Candidates only" or "All" in the candidate status filter. Wherever
      a candidate can appear it is badged by the "Candidate" column.
    * ``get_queryset`` uses ``Facility.including_candidates`` so the
      filter, ``get_object`` (change and delete views) and
      SimpleHistoryAdmin's history view can resolve a candidate.
    * Candidates are view-only: ``has_change_permission`` and
      ``has_delete_permission`` are False for a candidate, so its change
      view renders read-only and a POST to it (or to the delete view, or
      the bulk ``delete_selected`` action) is refused. SimpleHistoryAdmin's
      revert form only hides its Revert button on that permission and
      would still save a POST, so ``history_form_view`` below refuses it.
      Candidate lifecycle (promotion, rejection) belongs to the
      moderation flow (OSDEV-3249), not the admin.
    * ``is_candidate``, ``source`` and ``external_id`` are read-only on
      every facility, so staff cannot flip a row's candidate state or
      enter a ``(source, external_id)`` clash the form cannot validate
      (see ``FacilityManager``).

    Other admins whose models point at Facility (FacilityClaim,
    FacilityMatch, FacilityListItem, FacilityAlias, ExtendedField) all
    declare that FK read-only, so saving one of their rows never builds a
    Facility choice field from ``Facility.objects`` and never rejects a
    candidate. ``api/tests/test_admin_candidates.py`` pins this.
    """
    list_display = ('__str__', 'is_candidate')
    list_filter = (FacilityCandidateFilter,)
    history_list_display = ('name', 'address', 'location')

    readonly_fields = (
        'created_from',
        'is_candidate',
        'source',
        'external_id',
    )

    def get_queryset(self, request):
        qs = models.Facility.including_candidates.get_queryset()
        ordering = self.get_ordering(request)
        if ordering:
            qs = qs.order_by(*ordering)
        return qs

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_candidate:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_candidate:
            return False
        return super().has_delete_permission(request, obj)

    def history_form_view(self, request, object_id, version_id,
                          extra_context=None):
        # SimpleHistoryAdmin gates this view on view-or-change permission
        # and then saves a POST without checking change permission again.
        if request.method == 'POST':
            obj = self.get_object(request, unquote(object_id))
            if obj is not None and not self.has_change_permission(
                request, obj
            ):
                raise PermissionDenied
        return super().history_form_view(
            request, object_id, version_id, extra_context
        )

    gis_widget_kwargs = {
        'attrs': {
            'map_width': 600,
            'map_height': 400,
        }
    }

    class Media:
        css = {'all': ('admin/css/gis_map_fix.css',)}


class FacilityListAdmin(admin.ModelAdmin):
    readonly_fields = ('replaced_by_link',)

    @admin.display(description='Replaced by')
    def replaced_by_link(self, obj):
        return mark_safe(
            '<a href="{}">{}</a>'.format(
                reverse(
                    'admin:api_facilitylist_change',
                    args=[obj.replaced_by.id]
                ),
                obj.replaced_by
            )
        )


class FacilityListItemAdmin(admin.ModelAdmin):
    exclude = ('processing_results',)
    readonly_fields = (
        'facility',
        'moderation_event',
        'pretty_processing_results',
        'source',
    )

    def pretty_processing_results(self, instance):
        # The processing_results field is populated exclusively from processing
        # code so we are not in danger of rendering potentially unsafe user
        # submitted content
        return mark_safe('<pre>{}</pre>'.format(
            json.dumps(instance.processing_results, indent=2)))

    pretty_processing_results.short_description = 'Processing results'


class FacilityMatchAdmin(SimpleHistoryAdmin):
    exclude = ('results',)
    history_list_display = ('status', 'facility')
    readonly_fields = ('facility_list_item', 'facility',
                       'confidence', 'status', 'pretty_results')

    def pretty_results(self, instance):
        # The status field is populated exclusively from processing code so we
        # are not in danger of rendering potentially unsafe user submitted
        # content
        return mark_safe('<pre>{}</pre>'.format(
            json.dumps(instance.results, indent=2)))

    pretty_results.short_description = 'Results'


class ContributorAdminForm(forms.ModelForm):
    """
    Custom form for ContributorAdmin that includes inactive partner fields in
    the pick list and pre-populates the "chosen" box with any inactive fields
    already assigned to the contributor.
    """

    class Meta:
        model = models.Contributor
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        """Pre-populate partner_fields to include inactive ones."""
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.initial['partner_fields'] = list(
                self.instance
                .all_partner_fields_including_inactive
                .values_list('pk', flat=True)
            )


class ContributorAdmin(SimpleHistoryAdmin):
    form = ContributorAdminForm
    history_list_display = ('is_verified', 'verification_notes')
    search_fields = ('name', 'admin__email')
    filter_horizontal = ('partner_fields',)

    def get_ordering(self, request):
        """Return contributors ordered by name."""
        return ['name']

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        """Include inactive partner fields in the pick list."""
        if db_field.name == 'partner_fields':
            kwargs['queryset'] = (
                PartnerField.objects.get_all_including_inactive()
            )
            field = super().formfield_for_manytomany(
                db_field, request, **kwargs
            )
            field.label_from_instance = (
                lambda obj: obj.name if obj.active
                else f'{obj.name} (inactive)'
            )
            return field
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def save_related(self, request, form, formsets, change):
        """
        Save related objects, then reconcile inactive partner fields.

        Django's default set() uses the active-only manager, so it never sees
        inactive fields in the "current" set and won't remove them when the
        admin un-assigns them. We fix this by computing the diff ourselves
        against the full (including inactive) queryset.
        """
        super().save_related(request, form, formsets, change)
        if 'partner_fields' not in form.cleaned_data:
            return
        contributor = form.instance
        desired_pks = {obj.pk for obj in form.cleaned_data['partner_fields']}
        current_pks = set(
            PartnerField.objects.get_all_including_inactive()
            .filter(contributor=contributor)
            .values_list('pk', flat=True)
        )
        to_remove = current_pks - desired_pks
        if to_remove:
            # contributor.partner_fields.remove() filters through the
            # active-only manager and silently skips inactive fields, so
            # delete from the junction table directly instead.
            models.Contributor.partner_fields.through.objects.filter(
                contributor_id=contributor.pk,
                partnerfield_id__in=to_remove,
            ).delete()


class FacilityClaimAdmin(SimpleHistoryAdmin):
    autocomplete_fields = ('parent_company', )
    history_list_display = ('id', 'contact_person', 'created_at', 'status')
    readonly_fields = ('contributor', 'facility', 'status_change_reason',
                       'status_change_by', 'status_change_date', 'status')


class FacilityClaimReviewNoteAdmin(SimpleHistoryAdmin):
    history_list_display = ('id', 'created_at')
    readonly_fields = ('claim', 'author')


class ClaimCampaignSupplierInline(admin.TabularInline):
    # Adding a row turns on "chosen suppliers only" for the campaign.
    # Rows can be deleted one at a time; deleting them all leaves the
    # campaign empty rather than falling back to all the brand's lists.
    model = models.ClaimCampaignSupplier
    raw_id_fields = ('facility',)
    readonly_fields = ('created_at',)
    extra = 0
    verbose_name = 'supplier (OS ID)'
    verbose_name_plural = (
        'suppliers (see "chosen suppliers only" above)'
    )


class ClaimCampaignAdminForm(forms.ModelForm):
    """
    Refuses a campaign without chosen suppliers for a contributor whose
    active lists are too large: such a campaign covers every production
    location on those lists, and the brand's campaign page loads them
    all at once.
    """

    class Meta:
        model = models.ClaimCampaign
        fields = '__all__'

    def clean(self):
        from api.services import claim_campaign_service as service
        cleaned = super().clean()
        contributor = cleaned.get('contributor')
        if contributor is None or cleaned.get('uses_roster'):
            return cleaned
        # Only when this save is what makes the campaign cover the lists,
        # so an existing campaign can still be renamed or closed.
        is_new = self.instance.pk is None
        if not (
            is_new
            or 'contributor' in self.changed_data
            or 'uses_roster' in self.changed_data
        ):
            return cleaned
        facility_count = service.count_contributor_facilities(contributor)
        if service.is_too_large(facility_count):
            raise forms.ValidationError(
                f'{contributor.name} has {facility_count:,} production '
                f'locations on its active lists. A campaign that covers '
                f'all of a brand\'s lists is limited to '
                f'{service.MAX_LIST_FACILITIES:,}. Tick "chosen suppliers '
                f'only" and add the suppliers to invite below instead.'
            )
        return cleaned


class ClaimCampaignAdmin(admin.ModelAdmin):
    form = ClaimCampaignAdminForm
    list_display = ('name', 'code', 'contributor', 'status', 'has_access')
    list_filter = ('status',)
    search_fields = ('name', 'code', 'contributor__name')
    readonly_fields = ('uuid', 'created_at', 'updated_at')
    raw_id_fields = ('contributor',)
    inlines = (ClaimCampaignSupplierInline,)
    actions = ('close_campaigns', 'reopen_campaigns', 'give_brands_access')

    @admin.display(boolean=True, description='Brand has access')
    def has_access(self, campaign):
        from api.services.claim_campaign_service import ACCESS_FLAG
        if campaign.contributor is None:
            # Its brand was deleted; nobody can see it.
            return False
        admin_user = campaign.contributor.admin
        return admin_user.is_superuser or admin_user.groups.filter(
            name=ACCESS_FLAG
        ).exists()

    @admin.action(description='Close selected campaigns')
    def close_campaigns(self, request, queryset):
        from api.models.facility.claim_campaign import ClaimCampaign
        updated = queryset.exclude(
            status=ClaimCampaign.Status.CLOSED
        ).update(status=ClaimCampaign.Status.CLOSED)
        self.message_user(request, f'Closed {updated} campaign(s).')

    @admin.action(description='Reopen selected campaigns')
    def reopen_campaigns(self, request, queryset):
        from api.models.facility.claim_campaign import ClaimCampaign
        # A campaign whose brand was deleted stays closed: nobody owns
        # it, so it must not attribute new claims. Give it an owner first.
        ownerless = queryset.filter(contributor__isnull=True).count()
        updated = queryset.exclude(
            status=ClaimCampaign.Status.ACTIVE
        ).exclude(contributor__isnull=True).update(
            status=ClaimCampaign.Status.ACTIVE
        )
        self.message_user(request, f'Reopened {updated} campaign(s).')
        if ownerless:
            self.message_user(
                request,
                f'{ownerless} campaign(s) have no owner (their brand was '
                'deleted) and stay closed. Choose an owner to reopen one.',
                level=messages.WARNING,
            )

    @admin.action(
        description='Give these brands campaign access (premium)'
    )
    def give_brands_access(self, request, queryset):
        from django.contrib.auth.models import Group
        from api.services.claim_campaign_service import ACCESS_FLAG
        group, _ = Group.objects.get_or_create(name=ACCESS_FLAG)
        users = {
            campaign.contributor.admin
            for campaign in queryset.select_related('contributor__admin')
            if campaign.contributor is not None
        }
        for user in users:
            user.groups.add(group)
        self.message_user(
            request,
            f'{len(users)} brand user(s) can now see Claims Campaigns.',
        )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.contributor is not None and not self.has_access(obj):
            self.message_user(
                request,
                f'{obj.contributor.name} can\'t see this campaign yet: '
                'claims campaigns are a premium feature. Use the "Give '
                'these brands campaign access" action, or add the brand\'s '
                'user to the claim_campaign_access group.',
                level=messages.WARNING,
            )

    def get_readonly_fields(self, request, obj=None):
        # The code is used in live campaign links; lock it after creation.
        if obj:
            return self.readonly_fields + ('code',)
        return self.readonly_fields


class FacilityAliasAdmin(SimpleHistoryAdmin):
    # A NOT_A_FACILITY tombstone has facility=None; every field here is
    # read-only so the change form renders it as "-" rather than offering
    # a required FK select (OSDEV-3246).
    history_list_display = ('os_id', 'facility')
    list_display = ('os_id', 'facility', 'reason', 'created_at')
    list_filter = ('reason',)
    search_fields = ('os_id', 'retired_external_id')
    readonly_fields = (
        'os_id',
        'facility',
        'reason',
        'retired_source',
        'retired_external_id',
        'retirement_tally',
    )


class FacilityCandidateVoteAdmin(admin.ModelAdmin):
    # Read-only (OSDEV-3245): votes are written through the API only.
    list_display = ('facility', 'user', 'vote', 'created_at', 'updated_at')
    list_filter = ('vote',)
    search_fields = ('facility__id', 'user__email')
    readonly_fields = ('facility', 'user', 'vote', 'created_at', 'updated_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class FacilityCandidateRetirementRequestAdmin(admin.ModelAdmin):
    # Read-only (OSDEV-3245): opened and dissolved by vote writes, closed
    # by POST /api/v1/candidate-retirement-requests/{id}/approve/.
    list_display = ('facility', 'tally', 'created_at', 'updated_at')
    search_fields = ('facility__id',)
    readonly_fields = ('facility', 'tally', 'created_at', 'updated_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class SourceAdmin(admin.ModelAdmin):
    autocomplete_fields = ('contributor', )
    readonly_fields = ('source_type', 'facility_list', 'create')
    list_filter = ('source_type', 'contributor')

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change and 'contributor' in form.changed_data:
            # The re-attribution is dispatched after this request's
            # transaction commits, and for a list it runs as a Batch job
            # that outlives the response, so the message must hold for
            # both paths rather than claim either one. See OSDEV-3758.
            messages.info(
                request,
                'Contributor updated. The extended fields contributed '
                'through this source are being re-attributed to the new '
                'contributor; for large lists this runs in the background '
                'and can take a few minutes to appear.',
            )


class RequestLogAdmin(admin.ModelAdmin):
    readonly_fields = ('user', 'token', 'method', 'path', 'response_code',
                       'created_at')
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changeform_view(self, request, object_id=None, form_url='',
                        extra_context=None):
        extra_context = extra_context or {}
        extra_context['show_save_and_continue'] = False
        extra_context['show_save'] = False
        return super(RequestLogAdmin, self).changeform_view(
            request, object_id, extra_context=extra_context)


class ApiLimitAdmin(admin.ModelAdmin):
    autocomplete_fields = ('contributor', )
    history_list_display = ('contributor', 'period_limit', 'created_at',
                            'updated_at', 'period_start_date')

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return ["contributor", ]
        else:
            return []


class ApiBlockAdmin(SimpleHistoryAdmin):
    """Admin for API blocks.

    Blocks were previously reachable only through the dashboard, which
    times out when fetching every block (OSDEV-961), so a moderator had
    no practical way to see why a contributor was blocked or to clear it.

    The durable remedy for a block is an API limit, not an override, so
    the page reports whether the contributor has one and the grace_*
    columns are shown for audit only (OSDEV-3368).
    """
    autocomplete_fields = ('contributor', )
    list_display = ('contributor', 'active', 'until', 'limit', 'actual',
                    'override_limit', 'created_at')
    list_filter = ('active', )
    search_fields = ('contributor__name', 'contributor__admin__email')
    history_list_display = ('contributor', 'active', 'limit', 'actual',
                            'grace_limit', 'until')
    fieldsets = (
        (None, {
            'fields': ('contributor', 'api_limit', 'active', 'until',
                       'limit_when_blocked', 'calls_made'),
            'description': '',
        }),
        ('Limit override', {
            'fields': ('override_limit', 'override_set_by',
                       'override_reason'),
            'description': (
                'An override is a temporary pass. It expires, and then '
                'the contributor is blocked again, so it is not a way to '
                'unblock anyone. Give them an API limit instead. Shown '
                'here so you can see one was granted; overrides are still '
                'granted from the dashboard.'
            ),
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
        }),
    )

    # The grace_* columns are read by limits.py and ApiBlockSerializer,
    # so they keep their names and are relabelled for moderators here.
    # A read-only field is left out of the form, which means a ModelForm
    # `labels` entry never reaches it and it falls back to the model's
    # own name and help text, so each one needs a display method.
    def override_limit(self, obj):
        return obj.grace_limit
    override_limit.short_description = 'Override limit'

    def override_set_by(self, obj):
        return obj.grace_created_by
    override_set_by.short_description = 'Override set by'

    def override_reason(self, obj):
        return obj.grace_reason
    override_reason.short_description = 'Reason for override'

    def limit_when_blocked(self, obj):
        return obj.limit
    limit_when_blocked.short_description = 'Limit when blocked'

    def calls_made(self, obj):
        return obj.actual
    calls_made.short_description = 'Calls made'

    def __contributor_api_limit(self, obj):
        """The contributor's live allowance, or None.

        A contributor with no ApiLimit row takes the free path in
        check_contributor_api_limit, which carries no threshold and
        blocks on the first successful call. A blank renewal period
        takes the same path, whatever the limit says, so it is
        reported as no usable limit too.
        """
        if obj is None or obj.contributor_id is None:
            return None

        return models.ApiLimit.objects.filter(
            contributor_id=obj.contributor_id
        ).first()

    def get_fieldsets(self, request, obj=None):
        # The instruction has to match the block in front of the
        # moderator: telling someone to grant a limit they already have
        # is why the static wording did not survive first contact.
        fieldsets = [(name, dict(options)) for name, options in
                     self.fieldsets]
        fieldsets[0][1]['description'] = self.__next_step(obj)

        if obj is None:
            # Nothing to report or snapshot yet, and limit and actual
            # are NOT NULL, so the add form needs them editable.
            fieldsets[0][1]['fields'] = (
                'contributor', 'active', 'until', 'limit', 'actual'
            )

        return fieldsets

    def __next_step(self, obj):
        if obj is None or obj.pk is None:
            return ''

        api_limit = self.__contributor_api_limit(obj)
        tail = (
            'Unticking Active on its own will not work, and neither '
            'will deleting this block: an hourly job puts it straight '
            'back.'
        )

        if api_limit is None or not api_limit.renewal_period:
            return mark_safe(
                '<b>To unblock this contributor: give them an API '
                f'limit, then untick Active.</b><br>{tail}'
            )

        if api_limit.period_limit == 0:
            return mark_safe(
                '<b>Nothing to do here.</b><br>This contributor is '
                'already unlimited, so the hourly job clears this '
                'block on its own.'
            )

        return mark_safe(
            '<b>To unblock this contributor: raise their API limit, '
            'then untick Active.</b><br>They already have a limit and '
            f'were blocked for going over it. {tail}'
        )

    def api_limit(self, obj):
        """Report the API limit, because its absence is what blocks."""
        if obj is None or obj.contributor_id is None:
            return '-'

        api_limit = self.__contributor_api_limit(obj)

        if api_limit is None:
            return format_html(
                '<b>None - this is why they are blocked.</b> '
                '<a href="{}?contributor={}">Give them an API limit</a>, '
                'then untick Active below.',
                reverse('admin:api_apilimit_add'),
                obj.contributor_id,
            )

        url = reverse('admin:api_apilimit_change', args=[api_limit.pk])

        if not api_limit.renewal_period:
            return format_html(
                '<b>{}, but with no renewal period - this is why they are '
                'still blocked.</b> A limit with no renewal period does '
                'not count. <a href="{}">Set its renewal period</a>, then '
                'untick Active below.',
                api_limit.period_limit,
                url,
            )

        if api_limit.period_limit == 0:
            return format_html(
                '<a href="{}">Unlimited</a> (a limit of 0 means no cap)',
                url,
            )

        return format_html(
            '<a href="{}">{} calls per {}</a>',
            url,
            api_limit.period_limit,
            api_limit.renewal_period.lower(),
        )
    api_limit.short_description = 'API limit'

    def get_readonly_fields(self, request, obj=None):
        # limit and actual record why this block fired and are rewritten
        # by the hourly job on every run, so editing them achieves
        # nothing and only invites confusion with the API limit above.
        readonly = ['created_at', 'updated_at', 'api_limit',
                    'limit_when_blocked', 'calls_made',
                    'override_limit', 'override_set_by', 'override_reason']
        if obj:
            readonly.append('contributor')
        return readonly


class FacilityDownloadLimitAdmin(admin.ModelAdmin):
    list_display = ('user',
                    'free_download_records',
                    'paid_download_records',
                    'updated_at',
                    'purchase_date',
                    )
    search_fields = ('user__email', 'user__contributor__name')
    autocomplete_fields = ('user',)

    def get_ordering(self, request):
        return ('user',)


class ExtendedFieldAdmin(admin.ModelAdmin):
    readonly_fields = ('contributor', 'facility', 'facility_list_item',
                       'facility_claim')


class SectorAdmin(admin.ModelAdmin):
    filter_horizontal = ('groups',)

    def get_ordering(self, request):
        return ['name']


class SectorGroupAdmin(admin.ModelAdmin):
    readonly_fields = ('related_sectors',)

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields if obj else []

    def get_fields(self, request, obj=None):
        fields = ['name']
        if obj:
            fields.append('related_sectors')
        return fields

    def related_sectors(self, obj):
        return obj.related_sectors()

    related_sectors.short_description = 'Related Sectors'

    def get_actions(self, request):
        actions = super().get_actions(request)
        if 'delete_selected' in actions:
            del actions['delete_selected']
        return actions

    def has_delete_permission(self, request, obj=None):
        if obj and obj.sectors.exists():
            messages.warning(
                request,
                _(
                    "Sector group '%s' cannot be deleted because it is "
                    "associated with one or more sectors."
                )
                % obj,
            )
            return False
        return super().has_delete_permission(request, obj)

    def get_ordering(self, request):
        return ['name']


class EmailAddressAdmin(admin.ModelAdmin):
    list_display = ('email', 'user', 'primary', 'verified')
    search_fields = ('email', 'user__email')
    list_filter = ('verified', 'primary')


class WageIndicatorCountryDataAdmin(admin.ModelAdmin):
    list_display = ('country_code', 'living_wage_link_national',
                    'minimum_wage_link_english', 'minimum_wage_link_national')
    search_fields = ('country_code',)
    fields = ('country_code', 'living_wage_link_national',
              'minimum_wage_link_english', 'minimum_wage_link_national',
              'created_at', 'updated_at')

    def get_readonly_fields(self, request, obj=None):
        '''
        Make country_code readonly when editing, but editable when creating.
        '''
        if obj:
            return ('country_code', 'created_at', 'updated_at')

        return ('created_at', 'updated_at')


class WageIndicatorLinkTextConfigAdmin(admin.ModelAdmin):
    list_display = ('link_type', 'display_text')
    search_fields = ('link_type', 'display_text')


class AnnouncementBannerAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'is_active', 'updated_at')
    readonly_fields = ('created_at', 'updated_at')

    # The single row is seeded by migration and edited in place.
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class USCountyTigerlineAdmin(admin.ModelAdmin):
    list_display = ('geoid', 'name')
    search_fields = ('geoid', 'name')
    readonly_fields = ('created_at', 'updated_at')


class PartnerDataFileUploadAdmin(admin.ModelAdmin):
    # Production holds thousands of contributors, and a plain select only
    # type-ahead matches from the start of an option label. Autocomplete
    # searches ContributorAdmin.search_fields instead. (OSDEV-3966)
    autocomplete_fields = ("contributor", )
    list_display = (
        "uuid",
        "contributor",
        "status",
        "batch_job_id",
        "created_by",
        "created_at",
        "processed_at",
    )
    list_filter = ("status", "contributor")
    search_fields = (
        "uuid",
        "google_drive_file_link",
        "batch_job_id",
        "contributor__name",
        "contributor__admin__email",
        "created_by__email",
    )
    readonly_fields = (
        "uuid",
        "status",
        "batch_job_id",
        "created_by",
        "processed_at",
        "processing_error",
        "created_at",
        "updated_at",
    )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
            obj.status = PartnerDataFileUpload.Status.PROCESSING
            obj.processing_error = ""
        super().save_model(request, obj, form, change)

        if change:
            return

        upload_uuid = obj.uuid

        def enqueue_batch_job():
            upload = PartnerDataFileUpload.objects.get(pk=upload_uuid)
            try:
                job_id = submit_partner_data_file_upload_job(upload_uuid)
                upload.batch_job_id = job_id
                upload.save(update_fields=["batch_job_id", "updated_at"])
                messages.success(
                    request,
                    (
                        "Partner data file was queued for moderation "
                        f"ingestion. Batch job ID: {job_id}"
                    ),
                )
            except Exception as error:
                error_message = format_upload_processing_error(error)
                upload.status = PartnerDataFileUpload.Status.FAILED
                upload.processing_error = error_message
                upload.save(
                    update_fields=[
                        "status",
                        "processing_error",
                        "updated_at",
                    ]
                )
                messages.error(
                    request,
                    (
                        "Partner data file was saved but "
                        "Batch submission failed. "
                        f"Error: {error_message}"
                    ),
                )

        transaction.on_commit(enqueue_batch_job)


admin_site.register(models.Version)
admin_site.register(models.User, OarUserAdmin)
admin_site.register(models.Contributor, ContributorAdmin)
admin_site.register(models.FacilityList, FacilityListAdmin)
admin_site.register(models.ExtendedField, ExtendedFieldAdmin)
admin_site.register(models.Source, SourceAdmin)
admin_site.register(models.FacilityListItem, FacilityListItemAdmin)
admin_site.register(models.Facility, FacilityHistoryAdmin)
admin_site.register(models.FacilityMatch, FacilityMatchAdmin)
admin_site.register(models.FacilityClaim, FacilityClaimAdmin)
admin_site.register(models.FacilityClaimReviewNote,
                    FacilityClaimReviewNoteAdmin)
admin_site.register(models.ClaimCampaign, ClaimCampaignAdmin)
admin_site.register(models.FacilityAlias, FacilityAliasAdmin)
admin_site.register(ClaimAffiliation, ClaimAffiliationAdmin)
admin_site.register(ClaimCertification, ClaimCertificationAdmin)
admin_site.register(models.FacilityCandidateVote, FacilityCandidateVoteAdmin)
admin_site.register(
    models.FacilityCandidateRetirementRequest,
    FacilityCandidateRetirementRequestAdmin,
)
admin_site.register(Flag, FlagAdmin)
admin_site.register(Sample, SampleAdmin)
admin_site.register(Switch, SwitchAdmin)
admin_site.register(Group)
admin_site.register(models.RequestLog, RequestLogAdmin)
admin_site.register(models.ApiLimit, ApiLimitAdmin)
admin_site.register(models.ApiBlock, ApiBlockAdmin)
admin_site.register(models.Sector, SectorAdmin)
admin_site.register(SectorGroup, SectorGroupAdmin)
admin_site.register(models.FacilityDownloadLimit, FacilityDownloadLimitAdmin)
admin_site.register(PartnerField, PartnerFieldAdmin)
admin_site.register(PartnerFieldGroup)
admin_site.register(EmailAddress, EmailAddressAdmin)
admin_site.register(WageIndicatorCountryData, WageIndicatorCountryDataAdmin)
admin_site.register(
    WageIndicatorLinkTextConfig, WageIndicatorLinkTextConfigAdmin
)
admin_site.register(AnnouncementBanner, AnnouncementBannerAdmin)
admin_site.register(USCountyTigerline, USCountyTigerlineAdmin)
admin_site.register(Polygon, PolygonAdmin)
admin_site.register(ZoneSet, ZoneSetAdmin)
admin_site.register(Zone, ZoneAdmin)
admin_site.register(models.PartnerDataFileUpload, PartnerDataFileUploadAdmin)
