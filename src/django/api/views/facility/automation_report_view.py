'''
The automation report, for the people answerable for the automation.

Not scoped to a list, unlike the rest of guided moderation: the question
it answers is about the checks themselves, and one list is too small a
sample to answer it. Superuser-only, like every other moderation surface.
'''

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from api.list_automation.report import (
    DEFAULT_WINDOW_DAYS,
    as_dict,
    build_report,
)
from api.permissions import IsSuperuser
from api.list_automation.feature import require_enabled

# A year. Long enough for a seasonal comparison, and bounded because the
# window is the one thing a caller controls and an unbounded one is a
# table scan a URL can ask for.
MAX_WINDOW_DAYS = 366


@api_view(['GET'])
@permission_classes([IsSuperuser])
def automation_report(request):
    '''
    GET /api/list-automation/report/?window_days=30

    What the automated checks have been doing: how much was decided
    without a person, where humans disagreed with the checks, and who is
    still waiting.

    The reply carries its own `caveats`, which are part of the answer
    rather than a footnote - several of these numbers are easy to read as
    an accuracy rate they are not.
    '''
    require_enabled()
    raw = request.query_params.get('window_days')
    if raw is None:
        window_days = DEFAULT_WINDOW_DAYS
    else:
        try:
            window_days = int(raw)
        except (TypeError, ValueError):
            return Response(
                {'detail': 'window_days must be a whole number of days.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if window_days < 1 or window_days > MAX_WINDOW_DAYS:
            return Response(
                {
                    'detail': (
                        f'window_days must be between 1 and '
                        f'{MAX_WINDOW_DAYS}.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    return Response(as_dict(build_report(window_days)))
