import { combineReducers } from 'redux';

// Here for potentially persisting specific reducers,
// although we don't need to persist any yet:
//
// import { persistReducer } from 'redux-persist';
// import storage from 'redux-persist/lib/storage';

import AuthReducer from './AuthReducer';
import ProfileReducer from './ProfileReducer';
import UploadReducer from './UploadReducer';
import FacilityListsReducer from './FacilityListsReducer';
import FacilityListDetailsReducer from './FacilityListDetailsReducer';
import FacilityListCleaningReducer from './FacilityListCleaningReducer';
import FilterOptionsReducer from './FilterOptionsReducer';
import FiltersReducer from './FiltersReducer';
import UIReducer from './UIReducer';
import FacilitiesReducer from './FacilitiesReducer';
import FacilityCountReducer from './FacilityCountReducer';
import FeatureFlagsReducer from './FeatureFlagsReducer';
import AnnouncementBannerReducer from './AnnouncementBannerReducer';
import ClaimFacilityReducer from './ClaimFacilityReducer';
import ClaimFacilityDashboardReducer from './ClaimFacilityDashboardReducer';
import ClaimedFacilityDetailsReducer from './ClaimedFacilityDetailsReducer';
import ClaimedFacilitesReducer from './ClaimedFacilitesReducer';
import PendingClaimEditReducer from './PendingClaimEditReducer';
import DashboardListsReducer from './DashboardListsReducer';
import DashboardApiBlocksReducer from './DashboardApiBlocksReducer';
import DashboardActivityReportsReducer from './DashboardActivityReportsReducer';
import DeleteFacilityReducer from './DeleteFacilityReducer';
import MergeFacilitiesReducer from './MergeFacilitiesReducer';
import AdjustFacilityMatchesReducer from './AdjustFacilityMatchesReducer';
import LogDownloadReducer from './LogDownloadReducer';
import FacilitiesDownloadReducer from './FacilitiesDownloadReducer';
import DownloadLimitReducer from './DownloadLimitReducer';
import VectorTileLayer from './VectorTileLayer';
import UpdateFacilityLocationReducer from './UpdateFacilityLocationReducer';
import EmbeddedMapReducer from './EmbeddedMapReducer';
import FacilityCardsReducer from './FacilityCardsReducer';
import ContributeProductionLocationReducer from './ContributeProductionLocationReducer';
import DashboardModerationQueueReducer from './DashboardModerationQueueReducer';
import GuidedModerationReducer from './GuidedModerationReducer';
import HeldRowsReducer from './HeldRowsReducer';
import AutomationReportReducer from './AutomationReportReducer';
import DashboardContributionRecordReducer from './DashboardContributionRecordReducer';
import ClaimFormReducer from './ClaimFormReducer';
import ClaimLiveCheckReducer, {
    claimLiveCheckFixesReducer,
} from './ClaimLiveCheckReducer';
import ClaimCampaignsReducer from './ClaimCampaignsReducer';
import PartnerFieldGroupsReducer from './PartnerFieldGroupsReducer';
import PartnerGroupContributorsReducer from './PartnerGroupContributorsReducer';
import SectionNavigationReducer from './SectionNavigationReducer';

export default combineReducers({
    auth: AuthReducer,
    profile: ProfileReducer,
    upload: UploadReducer,
    facilityLists: FacilityListsReducer,
    facilityListDetails: FacilityListDetailsReducer,
    facilityListCleaning: FacilityListCleaningReducer,
    filterOptions: FilterOptionsReducer,
    filters: FiltersReducer,
    ui: UIReducer,
    facilities: FacilitiesReducer,
    facilityCount: FacilityCountReducer,
    featureFlags: FeatureFlagsReducer,
    announcementBanner: AnnouncementBannerReducer,
    claimFacility: ClaimFacilityReducer,
    claimFacilityDashboard: ClaimFacilityDashboardReducer,
    claimedFacilityDetails: ClaimedFacilityDetailsReducer,
    claimedFacilities: ClaimedFacilitesReducer,
    pendingClaimEdit: PendingClaimEditReducer,
    dashboardLists: DashboardListsReducer,
    dashboardApiBlocks: DashboardApiBlocksReducer,
    dashboardActivityReports: DashboardActivityReportsReducer,
    deleteFacility: DeleteFacilityReducer,
    mergeFacilities: MergeFacilitiesReducer,
    adjustFacilityMatches: AdjustFacilityMatchesReducer,
    logDownload: LogDownloadReducer,
    facilitiesDownload: FacilitiesDownloadReducer,
    downloadLimit: DownloadLimitReducer,
    vectorTileLayer: VectorTileLayer,
    updateFacilityLocation: UpdateFacilityLocationReducer,
    embeddedMap: EmbeddedMapReducer,
    facilityCards: FacilityCardsReducer,
    contributeProductionLocation: ContributeProductionLocationReducer,
    dashboardModerationQueue: DashboardModerationQueueReducer,
    guidedModeration: GuidedModerationReducer,
    heldRows: HeldRowsReducer,
    automationReport: AutomationReportReducer,
    dashboardContributionRecord: DashboardContributionRecordReducer,
    claimForm: ClaimFormReducer,
    claimLiveCheck: ClaimLiveCheckReducer,
    claimLiveCheckFixes: claimLiveCheckFixesReducer,
    claimCampaigns: ClaimCampaignsReducer,
    partnerFieldGroups: PartnerFieldGroupsReducer,
    partnerGroupContributors: PartnerGroupContributorsReducer,
    sectionNavigation: SectionNavigationReducer,
});
