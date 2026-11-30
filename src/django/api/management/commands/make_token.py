import re

from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command

# Django REST Framework token keys are 40 hexadecimal characters. The key is
# interpolated into the `shell -c` source below, so reject anything else
# rather than let an environment variable inject code (OSDEV-3961).
TOKEN_KEY_PATTERN = re.compile(r'\A[0-9a-f]{40}\Z')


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
            type=bool,
            required=True,
            help='Grant superuser and staff rights'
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
                "print(f'Token for {user.email}: {token.key}')"
            )
        )
