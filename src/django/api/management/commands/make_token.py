import re

from argparse import ArgumentTypeError

from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command

# Django REST Framework token keys are 40 hexadecimal characters. The key is
# interpolated into the `shell -c` source below, so reject anything else
# rather than let an environment variable inject code (OSDEV-3961).
TOKEN_KEY_PATTERN = re.compile(r'\A[0-9a-f]{40}\Z')


def boolean_argument(value):
    """Parse an explicit true/false for the privilege flag.

    argparse applies the `type` callable to the raw string, and
    `bool('false')` is True, so `type=bool` granted staff and superuser to
    every command line that tried to decline it. Anything unrecognised is
    rejected rather than defaulting either way (OSDEV-3961).
    """
    normalized = value.strip().lower()

    if normalized == 'true':
        return True

    if normalized == 'false':
        return False

    raise ArgumentTypeError(
        f"expected 'true' or 'false', got '{value}'"
    )


class Command(BaseCommand):
    help = ('Create an API token for a given user and '
            'set admin/superuser rights.')

    def add_arguments(self, parser):
        parser.add_argument(
            '--user-id',
            type=int,
            required=True,
            help='ID of the user'
        )
        parser.add_argument(
            '--is-admin',
            type=boolean_argument,
            required=True,
            help='Grant superuser and staff rights. Pass true or false.'
        )
        parser.add_argument(
            '--token-key',
            type=str,
            required=False,
            default=None,
            help=('Token key to set manually, as 40 hexadecimal characters. '
                  'Omit it to let the token be generated, which is what '
                  'every deployed environment does.')
        )
        parser.add_argument(
            '--no-echo-key',
            action='store_true',
            help=('Report the user without the key. `reset_database` sets '
                  'this because its deployed run is echoed into a public '
                  'build log, and nothing downstream of it needs to read '
                  'the key back.')
        )

    def handle(self, *args, **options):
        user_id = options['user_id']
        is_admin = options['is_admin']
        token_key = options.get('token_key')

        if token_key and not TOKEN_KEY_PATTERN.match(token_key):
            raise CommandError(
                '--token-key must be 40 hexadecimal characters.'
            )

        # Without an explicit key, Token.objects.create generates one.
        key_argument = f", key='{token_key}'" if token_key else ''

        # `reset_database` runs against the hosted Development environment on
        # every restore-enabled deploy, and `deployment/run_cli_task` prints
        # that task's whole log stream, which lands in a GitHub Actions log
        # this public repository publishes. Echoing a generated superuser key
        # there would reintroduce the exposure (OSDEV-3961).
        report = (
            "print(f'Token created for {user.email}.')"
            if options.get('no_echo_key')
            else "print(f'Token for {user.email}: {token.key}')"
        )

        call_command(
            'shell',
            '-c',
            (
                "from rest_framework.authtoken.models import Token;"
                "from api.models import User;"
                f"user = User.objects.get(id={user_id});"
                f"user.is_staff = {str(is_admin)};"
                f"user.is_superuser = {str(is_admin)};"
                "user.save();"
                "token = Token.objects.create(user=user"
                f"{key_argument});"
                f"{report}"
            )
        )
