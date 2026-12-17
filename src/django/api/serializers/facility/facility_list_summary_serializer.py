from rest_framework.serializers import (
    SerializerMethodField,
    ModelSerializer,
)
from ...list_automation.list_state import publication_state
from ...models import Contributor, FacilityList, Source


class FacilityListSummarySerializer(ModelSerializer):
    contributor_id = SerializerMethodField()
    publication_state = SerializerMethodField()

    class Meta:
        model = FacilityList
        fields = (
            'id', 'name', 'description', 'contributor_id',
            'publication_state',
        )

    def get_contributor_id(self, facility_list):
        try:
            return facility_list.source.contributor.id
        except Contributor.DoesNotExist:
            return None

    def get_publication_state(self, facility_list):
        '''
        What has actually reached OS Hub from this list.

        This page shows a contributor their own uploads, and it is the
        only place most of them will ever learn that part of a list is
        still being held - they do not see the moderation page, and
        nothing emails them about it yet. A list reading plainly
        "approved" while nine of its rows wait is the gap this closes.

        One `exists()` per list on a page of ten. Worth saying out loud
        because this view is cached per request path, so the cost lands on
        the miss rather than on every read.
        '''
        try:
            source = facility_list.source
        except Source.DoesNotExist:
            return None
        return publication_state(facility_list, source)
