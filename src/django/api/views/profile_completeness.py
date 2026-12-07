from django.http import Http404
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from waffle import switch_is_active

from api.models import FacilityProfileCompleteness
from api.profile_completeness import (
    COMPONENTS,
    MAX_LEVEL,
    PROFILE_COMPLETENESS_SWITCH,
    level_name,
)


@api_view(['GET'])
@throttle_classes([])
def profile_completeness(request, os_id):
    """
    Returns the latest profile completeness score stored for a production
    location. Answers 404 while the `show_profile_completeness` switch is
    off, and for a location with no stored score.

    It is a separate endpoint rather than a field on
    `GET /api/facilities/{os_id}/` so turning the switch on or off takes
    effect without waiting for that response's caches to expire.

    ## Sample Response

        {
            "os_id": "IN20190866W0EJK",
            "value": 0.63,
            "level": 2,
            "level_name": "Enhanced",
            "max_level": 3,
            "components": [
                {
                    "key": "claimed_status",
                    "label": "Claimed status",
                    "value": 1.0
                }
            ],
            "scorer_version": "v111126",
            "run_date": "2026-11-11"
        }
    """
    if not switch_is_active(PROFILE_COMPLETENESS_SWITCH):
        raise Http404()

    run = FacilityProfileCompleteness.objects.filter(
        facility_id=os_id
    ).first()
    if run is None:
        raise Http404()

    return Response({
        'os_id': os_id,
        'value': run.score,
        'level': run.level,
        'level_name': level_name(run.level),
        'max_level': MAX_LEVEL,
        'components': [
            {
                'key': key,
                'label': label,
                'value': run.components.get(key),
            }
            for key, label in COMPONENTS
        ],
        'scorer_version': run.scorer_version,
        'run_date': run.run_date,
    })
