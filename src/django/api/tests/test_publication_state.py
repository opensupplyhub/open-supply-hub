'''
What has actually reached Open Supply Hub from a list.

`FacilityList.status` answers a different question - what was decided -
and for a v1 list the two agree, which is why nothing needed this before.
For a v2 list they come apart: the list is APPROVED and most of its rows
are live while some are still held. Every caller that wants to tell a
person what state a list is in wants this answer rather than that one, so
it is defined once here and tested once here.
'''

from django.test import TestCase
from rest_framework.test import APITestCase

from api.list_automation.list_state import (
    PublicationState,
    publication_state,
)
from api.models import FacilityList, FacilityListItem, User

from .test_list_moderation import GuidedModerationTestBase


class PublicationStateTest(GuidedModerationTestBase, TestCase):
    def setUp(self):
        super().setUp()
        self.live = self.item(0, name='Live')
        self.held = self.item(1, name='Held')

    def hold(self, item):
        item.status = FacilityListItem.ITEM_PENDING
        item.save(update_fields=['status'])

    def state(self):
        return publication_state(self.facility_list, self.source)

    def approve(self):
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save(update_fields=['status'])

    def test_a_list_nobody_has_decided_is_working(self):
        self.assertEqual(self.state(), PublicationState.WORKING)

    def test_an_approved_list_with_nothing_waiting_is_published(self):
        self.approve()

        self.assertEqual(self.state(), PublicationState.PUBLISHED)

    def test_an_approved_list_with_rows_waiting_is_partly_published(self):
        self.approve()
        self.hold(self.held)

        self.assertEqual(
            self.state(), PublicationState.PARTIALLY_PUBLISHED
        )

    def test_a_rejected_list_is_not_published(self):
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save(update_fields=['status'])

        self.assertEqual(self.state(), PublicationState.NOT_PUBLISHED)

    def test_a_rejected_list_holding_rows_is_still_not_published(self):
        '''
        A rejection is not partly anything.

        Neither the legacy reject endpoint nor the deactivation service
        clears pending rows, so a refused list can be left holding them.
        Counting those as "partly published" would say some of this list
        is live when none of it is.
        '''
        self.facility_list.status = FacilityList.REJECTED
        self.facility_list.save(update_fields=['status'])
        self.hold(self.held)

        self.assertEqual(self.state(), PublicationState.NOT_PUBLISHED)

    def test_a_deactivated_list_is_withdrawn(self):
        self.approve()
        self.source.is_active = False
        self.source.save(update_fields=['is_active'])

        self.assertEqual(self.state(), PublicationState.WITHDRAWN)

    def test_a_deactivated_list_holding_rows_is_still_withdrawn(self):
        '''
        Deactivation is read before the row count, deliberately.

        A withdrawn list can be left holding rows, and reading those as
        "partly published" would claim part of it is on OS Hub after its
        rows have come off.
        '''
        self.approve()
        self.hold(self.held)
        self.source.is_active = False
        self.source.save(update_fields=['is_active'])

        self.assertEqual(self.state(), PublicationState.WITHDRAWN)

    def test_a_source_with_no_list_has_no_publication_state(self):
        '''An API or single-row submission is not an upload.'''
        self.assertIsNone(publication_state(None, self.source))


class PublishedRowsOnThePageTest(APITestCase, GuidedModerationTestBase):
    '''
    The rows that already went out, shown on the moderation page.

    A releasing list sends only its held rows, for a reason worth not
    undoing: an unbounded render made a long list refuse to open, which
    left its held rows with nothing able to release them. So the published
    rows come back as a bounded sample with their true count beside it.
    '''

    def setUp(self):
        super().setUp()
        self.superuser = User.objects.create_superuser(
            'super@example.com', 'superuser'
        )
        self.client.login(email='super@example.com', password='superuser')
        self.held = self.item(0, name='Held')
        self.live = self.item(1, name='Live')
        self.removed = self.item(2, name='Removed')
        self.removed.status = FacilityListItem.ITEM_REMOVED
        self.removed.save(update_fields=['status'])

    def release(self):
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save(update_fields=['status'])
        self.held.status = FacilityListItem.ITEM_PENDING
        self.held.save(update_fields=['status'])

    def page(self):
        return self.client.get(
            f'/api/facility-lists/{self.facility_list.pk}'
            f'/guided-moderation/'
        ).json()

    def test_a_list_still_being_moderated_sends_no_published_section(self):
        '''Nothing has gone out, so the section would be an empty box.'''
        self.assertIsNone(self.page()['published'])

    def test_a_releasing_list_sends_the_rows_that_went_out(self):
        self.release()

        published = self.page()['published']

        self.assertEqual(published['total'], 1)
        self.assertEqual(
            [row['name'] for row in published['rows']], ['Live']
        )

    def test_a_held_row_is_not_counted_as_published(self):
        self.release()

        published = self.page()['published']

        self.assertNotIn(
            self.held.id, [row['id'] for row in published['rows']]
        )

    def test_a_removed_row_is_not_counted_as_published(self):
        '''A row a moderator took off never went out and never will.'''
        self.release()

        published = self.page()['published']

        self.assertNotIn(
            self.removed.id, [row['id'] for row in published['rows']]
        )

    def test_the_sample_is_capped_and_says_the_true_count(self):
        self.release()
        for row_index in range(3, 70):
            self.item(row_index, name=f'Row {row_index}')

        published = self.page()['published']

        self.assertEqual(published['total'], 68)
        self.assertEqual(published['shown'], 50)
        self.assertEqual(len(published['rows']), 50)

    def test_published_rows_carry_no_tags(self):
        '''
        They cannot be changed from here, so offering a tag would invite a
        moderator to try something the server would refuse.
        '''
        self.release()

        published = self.page()['published']

        self.assertNotIn('tags', published['rows'][0])

    def test_the_page_says_the_list_is_partly_published(self):
        self.release()

        self.assertEqual(
            self.page()['list']['publication_state'],
            PublicationState.PARTIALLY_PUBLISHED,
        )


class PublicationStateOnTheSerializersTest(APITestCase,
                                           GuidedModerationTestBase):
    '''
    The label a person sees, wherever lists are listed.

    A moderator reads it in the dashboard table and a contributor on their
    own profile - and the contributor's is the one that matters most,
    because they never see the moderation page and nothing emails them
    when part of their list is held.
    '''

    def setUp(self):
        super().setUp()
        self.live = self.item(0, name='Live')
        self.held = self.item(1, name='Held')
        self.facility_list.status = FacilityList.APPROVED
        self.facility_list.save(update_fields=['status'])

    def hold(self):
        self.held.status = FacilityListItem.ITEM_PENDING
        self.held.save(update_fields=['status'])

    def serialized(self):
        from api.serializers import FacilityListSerializer
        return FacilityListSerializer(self.facility_list).data

    def summarized(self):
        from api.serializers.facility.facility_list_summary_serializer \
            import FacilityListSummarySerializer
        return FacilityListSummarySerializer(self.facility_list).data

    def test_the_list_serializer_says_a_part_published_list_is_partial(self):
        self.hold()

        self.assertEqual(
            self.serialized()['publication_state'],
            PublicationState.PARTIALLY_PUBLISHED,
        )

    def test_the_list_serializer_says_a_finished_list_is_published(self):
        self.assertEqual(
            self.serialized()['publication_state'],
            PublicationState.PUBLISHED,
        )

    def test_the_summary_serializer_carries_it_too(self):
        '''
        The contributor's own profile reads this one.
        '''
        self.hold()

        self.assertEqual(
            self.summarized()['publication_state'],
            PublicationState.PARTIALLY_PUBLISHED,
        )

    def test_status_still_says_approved(self):
        '''
        The two answer different questions and both are sent.

        Nothing here redefines what APPROVED means - that is what makes
        this contained, and what a later status column would change.
        '''
        self.hold()

        body = self.serialized()
        self.assertEqual(body['status'], FacilityList.APPROVED)
        self.assertEqual(
            body['publication_state'],
            PublicationState.PARTIALLY_PUBLISHED,
        )
