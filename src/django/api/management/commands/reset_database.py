import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command

from api.management.commands.make_token import TOKEN_KEY_PATTERN

# A supplied fixture token is honoured only on a developer's machine. The
# variable names are plausible enough that a deployed environment could
# acquire them from a shared env file or a CI secret, and that would seed
# a known superuser key on a host reachable from the internet -- the
# exposure OSDEV-3961 exists to close. Making the restriction a property
# of the code rather than of today's configuration means a stray variable
# is ignored instead of trusted.
LOCAL_ENVIRONMENT = 'Local'


class Command(BaseCommand):
    help = ('Usage: This management command resets the database and '
            'repopulates it with fixture data.')

    # (user_id, is_admin, environment_variable) for each seeded fixture token.
    FIXTURE_TOKENS = (
        (2, True, 'ADMIN_API_TOKEN'),
        (3, False, 'USER_API_TOKEN'),
    )

    def handle(self, *args, **options):
        # Validate every supplied token before anything destructive runs.
        # The guard used to live inside make_token, which handle() calls
        # only after the database has been rebuilt and the admin token
        # created -- so a forbidden USER_API_TOKEN left the environment
        # half-reset. See OSDEV-3961.
        self.check_supplied_tokens()

        call_command('recreate_db_structure')
        call_command('enable_switches')
        call_command('process_fixtures')
        call_command('assign_groups')
        for user_id, is_admin, variable in self.FIXTURE_TOKENS:
            self.make_token(user_id, is_admin, variable)

    @classmethod
    def check_supplied_tokens(cls):
        """Refuse any supplied fixture token outside a developer machine.

        A supplied key is honoured only when DJANGO_ENV is Local. The
        variable names are plausible enough that a deployed environment
        could acquire them from a shared env file or a CI secret, which
        would seed a predictable key on an internet-reachable host -- the
        exposure OSDEV-3961 exists to close. See OSDEV-3961.
        """
        supplied = [
            (variable, os.environ[variable])
            for _, _, variable in cls.FIXTURE_TOKENS
            if os.environ.get(variable)
        ]

        # A malformed key authenticates nothing, so make_token rejects it --
        # but only after recreate_db_structure has already torn the database
        # down. Validate the format here, before anything destructive runs,
        # in every environment including Local. See OSDEV-3961.
        malformed = [
            variable
            for variable, value in supplied
            if not TOKEN_KEY_PATTERN.match(value)
        ]
        if malformed:
            raise CommandError(
                '{} must be 40 hexadecimal characters.'.format(
                    ', '.join(malformed)
                )
            )

        if settings.ENVIRONMENT == LOCAL_ENVIRONMENT:
            return

        if supplied:
            raise CommandError(
                '{} set, but fixture tokens may only be supplied locally '
                '(DJANGO_ENV is {}). Unset them: this environment '
                'generates its tokens. See OSDEV-3961.'.format(
                    ', '.join(variable for variable, _ in supplied),
                    settings.ENVIRONMENT
                )
            )

    @staticmethod
    def make_token(user_id, is_admin, environment_variable):
        """Seed one fixture user's API token.

        The key is taken from the environment so the local stack and its
        integration tests can agree on a value without one being committed.
        Deployed environments do not set these variables, so their tokens are
        generated and unguessable (OSDEV-3961).

        The key is never echoed: this command's deployed output is published
        in a GitHub Actions log, and every consumer of these tokens reads
        them from the environment rather than from this output.
        """
        options = {
            'user_id': user_id,
            'is_admin': is_admin,
            'no_echo_key': True,
        }
        # check_supplied_tokens() has already rejected a supplied key
        # outside Local, so an env value present here is either a local
        # key or absent (the deployed case, which generates one).
        token_key = os.environ.get(environment_variable)

        if token_key:
            options['token_key'] = token_key

        call_command('make_token', **options)
