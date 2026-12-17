'''
Whether guided moderation is turned on at all.

One switch covers every surface this work adds: the moderator's page and
its actions, the hand-off the automated checks arrive through, the
contributor's held rows, the moderator's queue of challenged rows, and the
report. They are one feature and there is no useful state in which some of
them answer and others do not - a hand-off accepted onto a list nobody can
open leaves rows tagged with no way to work through them.

Off, every one of those endpoints answers 404 rather than 403. A moderator
who has not been given the feature should not be able to tell it is there,
and a 403 says "this exists and you may not have it", which is a different
sentence.

`enable_list_auto_approval` sits on top of this. It is checked separately,
where auto-approval happens, but it is meaningless on its own: approving a
list automatically holds rows back, and the pages for working through held
rows are the ones this switch serves.
'''

from rest_framework.exceptions import NotFound
from waffle import switch_is_active

SWITCH = 'enable_guided_moderation'

# What the 404 says. Deliberately the same wording a genuinely missing URL
# would get, so the response does not advertise a feature that is off.
NOT_FOUND = 'Not found.'


def is_enabled():
    return switch_is_active(SWITCH)


def require_enabled():
    '''
    Raise `NotFound` unless guided moderation is turned on.

    Called at the top of a view rather than wrapped around it so that it
    reads in the order it happens, and so a view that needs to check
    something else first can choose that order.
    '''
    if not is_enabled():
        raise NotFound(NOT_FOUND)
