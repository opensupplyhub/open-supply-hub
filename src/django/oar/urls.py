"""oar URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/2.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf.urls.static import static
from django.urls import path, include

from api import views
from api.views.v1.production_locations \
     import ProductionLocations
from api.views.v1.moderation_events \
     import ModerationEvents
from api.views.v1.candidate_retirement_requests \
     import CandidateRetirementRequests
from api.views.v1.link_type_vocabulary \
     import LinkTypeVocabularyView
from api.views.v1.identity_resolver \
     import IdentityResolverView, ResolverDescriptionView
from api.views.v1.identity_resolver import RESOLVER_PATH_PREFIX
from api.views.stripe.download_locations_checkout_session_view \
     import DownloadLocationsCheckoutSessionView
from api.views.stripe.download_locations_checkout_webhook_view \
     import DownloadLocationsCheckoutWebhookView
from api.admin import admin_site
from api.facilities_download_view_set import FacilitiesDownloadViewSet
from web.views import environment, health_check

from rest_framework import routers, permissions
from drf_yasg.views import get_schema_view
from drf_yasg import openapi

from oar import settings
from api.views.v1.url_names import URLNames


router = routers.DefaultRouter()
router.register('facility-lists', views.FacilityListViewSet, 'facility-list')
router.register('facilities', views.FacilitiesViewSet, 'facility')
router.register('facility-claims', views.FacilityClaimViewSet,
                'facility-claim')
router.register('claim-campaigns', views.ClaimCampaignViewSet,
                'claim-campaign')
router.register('facility-matches', views.FacilityMatchViewSet,
                'facility-match')
router.register('api-blocks', views.ApiBlockViewSet, 'api-block')
router.register('facility-activity-reports',
                views.FacilityActivityReportViewSet,
                'facility-activity-report')
router.register('embed-configs', views.EmbedConfigViewSet, 'embed-config')
router.register('nonstandard-fields', views.NonstandardFieldsViewSet,
                'nonstandard-fields')
router.register('facilities-downloads', FacilitiesDownloadViewSet,
                'facilities-downloads')
router.register('moderation-events', views.ModerationEventsViewSet,
                'moderation-event')

v1_router = routers.DefaultRouter()
v1_router.register(
    URLNames.PRODUCTION_LOCATIONS,
    ProductionLocations,
    basename=URLNames.PRODUCTION_LOCATIONS
)
v1_router.register(
    URLNames.MODERATION_EVENTS,
    ModerationEvents,
    basename=URLNames.MODERATION_EVENTS
)
v1_router.register(
    URLNames.CANDIDATE_RETIREMENT_REQUESTS,
    CandidateRetirementRequests,
    basename=URLNames.CANDIDATE_RETIREMENT_REQUESTS
)

v1_custom_routes = [
     path(
          'download-locations-checkout-session/',
          DownloadLocationsCheckoutSessionView.as_view(),
          name='download-locations-checkout-session'
     ),
     path(
          'download-locations-checkout-webhook/',
          DownloadLocationsCheckoutWebhookView.as_view(),
          name='download-locations-checkout-webhook'
     ),
]

public_apis = [
    path('api/', include(router.urls)),
    path(
        'api/facility-lists/<int:pk>/deactivate/',
        views.FacilityListDeactivateView.as_view(),
        name='facility-list-deactivate',
    ),
    path('api/contributors/active_count/', views.active_contributors_count,
         name='active_contributors_count'),
    path('api/contributors/', views.AllContributors.as_view(),
         name='all_contributors'),
    path('api/contributor-embed-configs/<int:pk>/',
         views.contributor_embed_config, name='contributor-embed-config'),
    path('api/contributor-types/', views.all_contributor_types,
         name='all_contributor_types'),
    path('api/countries/active_count/', views.active_countries_count,
         name='active_countries_count'),
    path('api/countries/', views.all_countries, name='all_countries'),
    path('api/contributor-lists/',
         views.ContributorFacilityListViewSet.as_view({'get': 'list'}),
         name='contributor_lists'),
    path('api/contributor-lists-sorted/',
         views.ContributorFacilityListSortedViewSet.as_view({'get': 'list'}),
         name='contributor_lists_sorted'),
    path('api/log-download/', views.log_download, name='log_download'),
    path('api/workers-ranges/', views.number_of_workers_ranges,
         name='number_of_workers_ranges'),
    path('api/claim-statuses/', views.claim_statuses, name='claim_statuses'),
    path('api/claim-profile-options/', views.claim_profile_options,
         name='claim_profile_options'),
    path('api/facility-processing-types/', views.facility_processing_types,
         name='facility_processing_types'),
    path('api/taxonomy-counts/', views.TaxonomyCountsView.as_view(),
         name='taxonomy_counts'),
    path('api/taxonomy/isic/', views.IsicTaxonomyView.as_view(),
         name='isic_taxonomy'),
    path('api/processing-type-suggestions/',
         views.ProcessingTypeSuggestionsView.as_view(),
         name='processing_type_suggestions'),
    path('api/parent-companies/', views.ParentCompanies.as_view(),
         name='parent_companies'),
    path('api/product-types/', views.ProductTypes.as_view(),
         name='product_types'),
    path('api/sectors/', views.sectors, name='sectors'),
    path(
        'api/partner-fields/',
        views.PartnerFieldsViewSet.as_view({'get': 'list'}),
        name='partner_fields'
    ),
    path(
        'api/partner-field-groups/',
        views.PartnerFieldGroupsViewSet.as_view({'get': 'list'}),
        name='partner_field_groups'
    ),
    path(
        'api/partner-group-contributors/',
        views.PartnerGroupContributorsView.as_view(),
        name='partner_group_contributors'
    ),
]

api_v1 = [path('api/v1/', include(v1_router.urls + v1_custom_routes))]

schema_view = get_schema_view(
    openapi.Info(
        title='Open Supply Hub API',
        default_version='1',
        description='Open Supply Hub API',
        terms_of_service="https://info.opensupplyhub.org/terms-of-service",
        license=openapi.License(name='MIT', url='https://github.com/opensupplyhub/open-supply-hub/blob/main/LICENSE.txt')  # NOQA
    ),
    public=True,
    permission_classes=(permissions.AllowAny,),
    patterns=[path("", include(public_apis + api_v1))],
)

# The identifier paths. Root-level rather than under api/ because the
# identifier address is a published contract that has to outlive our
# internal API versioning.
# Each path is declared with and without a trailing slash. Without the
# twin the slashed spelling is not a valid route, and the SPA middleware
# answers unmatched paths with index.html, so a near-miss would be a 200
# carrying the web app rather than the 404 this contract promises.
resolver_apis = [
    # The bare prefix, which the description document publishes as
    # resolverRoot. Answered rather than left unmatched, so discovery
    # does not land on the web app.
    path(
        '{}/'.format(RESOLVER_PATH_PREFIX),
        IdentityResolverView.as_view(),
        name='identity-resolver-root',
    ),
    path(
        '{}/<str:os_id>'.format(RESOLVER_PATH_PREFIX),
        IdentityResolverView.as_view(),
        name='identity-resolver',
    ),
    path(
        '{}/<str:os_id>/'.format(RESOLVER_PATH_PREFIX),
        IdentityResolverView.as_view(),
        name='identity-resolver-slash',
    ),
    path(
        '.well-known/resolver',
        ResolverDescriptionView.as_view(),
        name='resolver-description',
    ),
    path(
        '.well-known/resolver/',
        ResolverDescriptionView.as_view(),
        name='resolver-description-slash',
    ),
]

# The link type vocabulary. Lives under api/ because it is an API
# resource, and that prefix is already routed at the edge.
vocabulary_apis = [
    path(
        'api/v1/voc/',
        LinkTypeVocabularyView.as_view(),
        name='link-type-vocabulary',
    ),
    # Each term dereferences to its own definition. The link-set keys the
    # resolver emits are these URIs, and a key that 404s is not a
    # vocabulary.
    path(
        'api/v1/voc/<str:term>',
        LinkTypeVocabularyView.as_view(),
        name='link-type-definition',
    ),
    # The same term with a trailing slash. Without this the path is not a
    # valid route, and the SPA middleware answers unmatched paths with
    # index.html, so a near-miss would be a 200 carrying the web app
    # rather than the 404 this contract promises.
    path(
        'api/v1/voc/<str:term>/',
        LinkTypeVocabularyView.as_view(),
        name='link-type-definition-slash',
    ),
]

info_apis = [
    path('api/info/contributors/', views.active_contributors_count,
         name='active_contributors_count'),
    path('api/info/countries/', views.active_countries_count,
         name='active_countries_count'),
    path('api/info/facilities/',
         views.FacilitiesViewSet.as_view({'get': 'count'}),
         name='facilities_count'),
]

internal_apis = [
    path('', include('django.contrib.auth.urls')),
    path('web/environment.js', environment, name='environment'),
    path('api/docs/', schema_view.with_ui('swagger'),
         name='schema-swagger-ui'),
    path('admin/', admin_site.urls),
    path('accounts/', include('allauth.urls')),
    path('ckeditor5/', include('django_ckeditor_5.urls')),
    path('health-check/', health_check, name='health-check'),
    path('api-auth/', include('rest_framework.urls')),
    path('rest-auth/', include('dj_rest_auth.urls')),
    path(
        'rest-auth/registration/verify-email/',
        views.VerifyEmailView.as_view(),
        name='rest_verify_email',
    ),
    path('rest-auth/registration/', include('dj_rest_auth.registration.urls')),
    path('user-login/', views.LoginToOARClient.as_view(),
         name='login_to_oar_client'),
    path('user-logout/', views.LogoutOfOARClient.as_view(),
         name='logout_of_oar_client'),
    path('user-signup/', views.SubmitNewUserForm.as_view(),
         name='submit_new_user_form'),
    path('user-profile/<int:pk>/', views.UserProfile.as_view(),
         name='get_and_update_user_profile'),
    path('user-profile/<int:pk>/facility-lists/',
         views.UserProfileFacilityLists.as_view(),
         name='user_profile_facility_lists'),
    path('user-profile/<int:pk>/facilities/',
         views.UserProfileFacilities.as_view(),
         name='user_profile_facilities'),
    path('api-token-auth/', views.APIAuthToken.as_view(),
         name='api_token_auth'),
    path('user-api-info/<int:uid>/',
         views.UserAPIInfo.as_view(),
         name='user-api-info'),
    path('api-feature-flags/', views.api_feature_flags,
         name='api_feature_flags'),
    path('api-announcement-banner/', views.announcement_banner,
         name='announcement_banner'),
    path('tile/<layer>/<cachekey>/<int:z>/<int:x>/<int:y>.<ext>',
         views.get_tile, name='tile'),
    path('api/current_tile_cache_key/', views.current_tile_cache_key),
    path(
        'api-blocks/',
        views.ApiBlockViewSet.as_view({'get': 'list'}),
        name='api-block-internal',
    ),
    path('api/admin-facility-lists/', views.AdminFacilityListView.as_view(),
         name='admin-facility-lists'),
    # Moderator-only, so registered here rather than in `public_apis`: that
    # list is what the unauthenticated OpenAPI schema at /api/docs/ is built
    # from, and these paths describe internal moderation workings.
    path(
        'api/facility-lists/<int:pk>/guided-moderation/',
        views.guided_moderation,
        name='facility-list-guided-moderation',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/decide-row/',
        views.decide_row,
        name='facility-list-guided-moderation-decide-row',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/add-tag/',
        views.add_error_tag,
        name='facility-list-guided-moderation-add-tag',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/remove-tag/',
        views.remove_error_tag,
        name='facility-list-guided-moderation-remove-tag',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/held-rows-feedback/',
        views.held_rows_feedback,
        name='facility-list-held-rows-feedback',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/feedback-email/',
        views.feedback_email_draft,
        name='facility-list-guided-moderation-feedback-email',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/approve/',
        views.approve_moderated_list,
        name='facility-list-guided-moderation-approve',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/reject/',
        views.reject_moderated_list,
        name='facility-list-guided-moderation-reject',
    ),
    path(
        'api/facility-lists/<int:pk>/list-automation/handoff/',
        views.ingest_list_handoff,
        name='facility-list-list-automation-handoff',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/recheck/',
        views.request_row_recheck,
        name='facility-list-request-row-recheck',
    ),
    path(
        'api/facility-lists/<int:pk>/list-automation/recheck/<uuid:token>/',
        views.ingest_recheck_result,
        name='facility-list-ingest-recheck-result',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/review-requests/',
        views.row_review_queue,
        name='facility-list-row-review-queue',
    ),
    path(
        'api/facility-lists/<int:pk>/guided-moderation/review-requests/'
        'keep/',
        views.keep_row_waiting,
        name='facility-list-keep-row-waiting',
    ),
    path(
        'api/facility-lists/<int:pk>/held-rows/',
        views.held_rows,
        name='facility-list-held-rows',
    ),
    path(
        'api/facility-lists/<int:pk>/held-rows/fix/',
        views.fix_held_row_view,
        name='facility-list-fix-held-row',
    ),
    path(
        'api/facility-lists/<int:pk>/held-rows/request-review/',
        views.request_row_review,
        name='facility-list-request-row-review',
    ),
    path(
        'api/list-automation/report/',
        views.automation_report,
        name='list-automation-report',
    ),
    path('api/geocoder/', views.get_geocoding, name='get_geocoding'),
] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)


urlpatterns = (
    public_apis + api_v1 + internal_apis + info_apis
    + vocabulary_apis + resolver_apis
)
