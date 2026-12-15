'''
Asks the claims automation pipeline to review one claim now
(OSDEV-3804), instead of leaving it for the pipeline's scheduled run.

This is the only place the app reaches out to the pipeline, and it does
one thing: an asynchronous invocation of the pipeline's Lambda function
with the claim id, the id of the check that asked and the settings that
keep a live review short. The call returns as soon as Lambda has accepted the
event; the review itself runs in the pipeline, which reads the claim
and records its decision through the same API it always uses. Nothing
comes back here. The live check learns the outcome from the claim.

The function to call is named by CLAIMS_LIVE_REVIEW_FUNCTION, in the
region named by CLAIMS_LIVE_REVIEW_REGION. Every
failure is caught and reported as "not triggered": the caller tells the
claimant the check is not available, and the claim, which is already
saved, waits for a moderator.

One failure is tried again, once: a connection the Lambda endpoint had
already closed. The client and its connection are kept between checks,
and the endpoint drops a connection that has been idle for a while, so
the first request after a quiet spell can find it gone.
'''
import json
import logging

import boto3
from botocore.config import Config
from botocore.exceptions import ConnectionClosedError
from django.conf import settings

logger = logging.getLogger(__name__)

# The claimant is waiting on this request, so a slow or unreachable
# Lambda endpoint must not hold it up. No retries by the client: after
# a timeout a second attempt would only make the wait longer, and the
# claim is reviewed by the scheduled run either way. The one failure
# worth a second attempt, a closed connection, is handled in
# trigger_live_review.
TRIGGER_CLIENT_CONFIG = Config(
    connect_timeout=2,
    read_timeout=3,
    retries={'max_attempts': 0},
)

# What Lambda answers when it has queued an asynchronous invocation.
ACCEPTED = 202

_client = None


def _lambda_client():
    '''
    The Lambda client, built on first use and kept for the life of the
    process. Its region and configuration come from settings and are
    the same for every call, and building one on each request would add
    to a request the claimant is waiting on.
    '''
    global _client
    if _client is None:
        _client = boto3.client(
            'lambda',
            region_name=settings.CLAIMS_LIVE_REVIEW_REGION,
            config=TRIGGER_CLIENT_CONFIG,
        )
    return _client


def trigger_live_review(claim_id: int, check_id: int) -> bool:
    '''
    Ask the pipeline to review `claim_id` now, for the live check
    `check_id`, which the pipeline writes back in its review note. True
    when Lambda accepted the request, False when the request failed for
    any reason. Never raises.
    '''
    request = {
        'FunctionName': settings.CLAIMS_LIVE_REVIEW_FUNCTION,
        'InvocationType': 'Event',
        'Payload': json.dumps({
            'claim_id': claim_id,
            'check_id': check_id,
            'parallel_llm_queries': True,
            'parallel_attachments': True,
            'skip_plot_refresh': True,
        }).encode(),
    }
    try:
        try:
            response = _lambda_client().invoke(**request)
        except ConnectionClosedError:
            # The kept connection had been closed by the endpoint, so
            # the request was never received. This fails at once, and
            # the second attempt opens a new connection, so the
            # claimant waits no longer than for any first request.
            logger.warning(
                'Live claim check: the connection to the pipeline was '
                'closed; requesting the review of claim %s again.',
                claim_id,
            )
            response = _lambda_client().invoke(**request)
        status_code = response.get('StatusCode')
    except Exception:
        logger.exception(
            'Live claim check: the review of claim %s could not be '
            'requested.',
            claim_id,
        )
        return False

    if status_code != ACCEPTED:
        logger.error(
            'Live claim check: the review of claim %s was not accepted '
            '(status %s).',
            claim_id,
            status_code,
        )
        return False
    return True
