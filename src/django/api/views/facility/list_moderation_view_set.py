"""
Endpoints for guided moderation and auto-approval of contributor lists
(see api/services/list_moderation). A separate view set from
FacilityListViewSet on purpose: the existing list endpoints, including
approve and reject, are untouched and keep working as they do today.
"""
import logging

from rest_framework.decorators import action
from rest_framework.exceptions import (
    NotFound,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ...models.facility.facility_list import FacilityList
from ...models.facility.list_moderation import ListModeration
from ...permissions import IsRegisteredAndConfirmed, IsSuperuser
from ...services import list_moderation
from ...services.list_moderation import ModerationError

log = logging.getLogger(__name__)

MAX_TAGGED_ROWS = 50000


def _switch(enabled, name):
    if not enabled:
        raise ValidationError(f'{name} is switched off.')


class ListModerationViewSet(ViewSet):
    permission_classes = [IsSuperuser]
    swagger_schema = None

    @staticmethod
    def _list(pk):
        try:
            return (FacilityList.objects
                    .select_related('source__contributor', 'replaces')
                    .get(pk=pk))
        except (FacilityList.DoesNotExist, ValueError) as exc:
            raise NotFound() from exc

    def _list_for_user(self, request, pk):
        """The list, for its owner or a moderator; 404 for anyone else,
        so a list id tells a stranger nothing."""
        facility_list = self._list(pk)
        user = request.user
        if user.is_superuser:
            return facility_list
        if not user.has_contributor or \
                user.contributor != facility_list.source.contributor:
            raise NotFound()
        return facility_list

    @staticmethod
    def _call(function, *args, **kwargs):
        try:
            return function(*args, **kwargs)
        except ModerationError as exc:
            raise ValidationError(str(exc)) from exc

    # ---- staff: settings ------------------------------------------------

    @action(detail=False, methods=['get'], url_path='config')
    def config(self, request):
        return Response(list_moderation.config())

    @action(detail=False, methods=['post'], url_path='tags')
    def tags(self, request):
        """Create or update one error tag: its label, whether it is
        critical, whether the automated checks apply it by themselves,
        and the wording it adds to the feedback email."""
        tag = self._call(list_moderation.save_tag, request.data)
        log.info(f'[List Moderation] Tag {tag.code} saved by user '
                 f'{request.user.id}')
        return Response({**list_moderation.serialize_tag(tag),
                         'tags': list_moderation.catalog()})

    @action(detail=False, methods=['post'], url_path='templates')
    def templates(self, request):
        self._call(list_moderation.save_template, request.data)
        return Response(list_moderation.config())

    # ---- staff: one list --------------------------------------------------

    def retrieve(self, request, pk=None):
        _switch(list_moderation.guided_enabled()
                or list_moderation.auto_enabled(), 'Guided moderation')
        return Response(
            list_moderation.moderation_payload(self._list(pk)))

    @action(detail=True, methods=['post'], url_path='tag-rows')
    def tag_rows(self, request, pk=None):
        _switch(list_moderation.guided_enabled()
                or list_moderation.auto_enabled(), 'Guided moderation')
        item_ids = request.data.get('item_ids') or []
        if not isinstance(item_ids, list) or \
                len(item_ids) > MAX_TAGGED_ROWS:
            raise ValidationError('item_ids must be a list of row ids.')
        return Response(self._call(
            list_moderation.set_tags, self._list(pk), item_ids,
            request.data.get('tag'), request.data.get('action'),
            request.user, note=request.data.get('note') or '',
            field=str(request.data.get('field') or '')))

    @staticmethod
    def _decision(request):
        decision = request.data.get('decision')
        return {'approve': ListModeration.APPROVED,
                'reject': ListModeration.REJECTED}.get(decision, decision)

    @action(detail=True, methods=['post'], url_path='email-preview')
    def email_preview(self, request, pk=None):
        _switch(list_moderation.guided_enabled(), 'Guided moderation')
        facility_list = self._list(pk)
        list_moderation.seed_tags(facility_list)
        key = ('reject' if self._decision(request)
               == ListModeration.REJECTED else 'approve')
        return Response(list_moderation.build_email(
            facility_list, key, reason=request.data.get('reason') or ''))

    @action(detail=True, methods=['post'], url_path='feedback-email')
    def feedback_email(self, request, pk=None):
        """The feedback email for the list as it is tagged now. With
        `send` it goes to the contributor; without, it is only the
        draft. Neither approves or rejects the list."""
        _switch(list_moderation.guided_enabled(), 'Guided moderation')
        facility_list = self._list(pk)
        list_moderation.seed_tags(facility_list)
        if not request.data.get('send'):
            return Response(
                list_moderation.feedback_email_draft(facility_list))
        self._call(
            list_moderation.send_feedback_email, facility_list,
            request.user, subject=request.data.get('subject'),
            body=request.data.get('body'))
        return Response(
            list_moderation.moderation_payload(self._list(pk)))

    @action(detail=True, methods=['post'], url_path='decide')
    def decide(self, request, pk=None):
        _switch(list_moderation.guided_enabled(), 'Guided moderation')
        facility_list = self._list(pk)
        self._call(
            list_moderation.decide, facility_list,
            self._decision(request), request.user,
            subject=request.data.get('subject'),
            body=request.data.get('body'),
            reason=request.data.get('reason') or '')
        return Response(
            list_moderation.moderation_payload(self._list(pk)))

    @action(detail=True, methods=['post'], url_path='recheck')
    def recheck(self, request, pk=None):
        """Run the automated checks again over the list as it is now."""
        _switch(list_moderation.guided_enabled(), 'Guided moderation')
        facility_list = self._list(pk)
        self._call(list_moderation.start_recheck, facility_list,
                   request.user)
        return Response(list_moderation.moderation_payload(facility_list))

    @action(detail=False, methods=['get'], url_path='queue')
    def queue(self, request):
        return Response(list_moderation.queue(
            scope=request.query_params.get('scope', 'sent')))

    @action(detail=False, methods=['get'], url_path='lists')
    def lists(self, request):
        return Response(list_moderation.lists(
            search=request.query_params.get('search', ''),
            status=request.query_params.get('status', '')))

    @action(detail=False, methods=['get'], url_path='report')
    def report(self, request):
        return Response(list_moderation.report())

    @action(detail=True, methods=['post'], url_path='pending-keep')
    def pending_keep(self, request, pk=None):
        row = self._call(
            list_moderation.keep_pending, self._list(pk),
            request.data.get('item_id'), request.user)
        return Response({'row': row})

    # ---- the list's owner -------------------------------------------------

    @action(detail=True, methods=['get'], url_path='status',
            permission_classes=(IsRegisteredAndConfirmed,))
    def status(self, request, pk=None):
        return Response(list_moderation.status_payload(
            self._list_for_user(request, pk), request.user))

    @action(detail=True, methods=['get'], url_path='pending',
            permission_classes=(IsRegisteredAndConfirmed,))
    def pending(self, request, pk=None):
        return Response(list_moderation.pending_payload(
            self._list_for_user(request, pk)))

    @action(detail=True, methods=['post'], url_path='pending-fix',
            permission_classes=(IsRegisteredAndConfirmed,))
    def pending_fix(self, request, pk=None):
        values = request.data.get('values') or {}
        if not isinstance(values, dict):
            raise ValidationError('values must be an object.')
        return Response(self._call(
            list_moderation.fix_pending_row,
            self._list_for_user(request, pk),
            request.data.get('item_id'), values, request.user))

    @action(detail=True, methods=['post'], url_path='pending-ask',
            permission_classes=(IsRegisteredAndConfirmed,))
    def pending_ask(self, request, pk=None):
        row = self._call(
            list_moderation.ask_moderator,
            self._list_for_user(request, pk),
            request.data.get('item_id'), request.user,
            note=request.data.get('note') or '')
        return Response({'row': row})
