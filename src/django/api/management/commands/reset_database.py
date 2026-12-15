import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command
from django.db.models import Q

from api.management.commands.make_token import TOKEN_KEY_PATTERN
from api.models import User

# Supplied fixture tokens and fixture admin rights are honoured only on a
# developer's machine. The fixture users all share one password whose hash
# is committed in api/fixtures/users.json, and some of them are staff or
# superusers, so seeding them as they are onto a host reachable from the
# internet hands out a working admin login (OSDEV-3996). A supplied token
# would likewise seed a known superuser key there (OSDEV-3961). Making the
# restriction a property of the code rather than of today's configuration
# means a stray setting cannot reopen either hole.
LOCAL_ENVIRONMENT = 'Local'


class Command(BaseCommand):
    help = ('Usage: This management command resets the database and '
            'repopulates it with fixture data.')

    # (user_id, is_admin, environment_variable) for each seeded fixture
    # token. is_admin is honoured only locally; see handle().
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

        is_local = self.is_local()

        call_command('recreate_db_structure')
        call_command('enable_switches')
        call_command('process_fixtures')
        call_command('assign_groups')
        for user_id, is_admin, variable in self.FIXTURE_TOKENS:
            # Outside Local, the "admin" fixture user still gets its token
            # and groups, but not staff or superuser (OSDEV-3996).
            self.make_token(user_id, is_admin and is_local, variable)

        if not is_local:
            # Last, so no earlier step can grant a privilege back.
            self.revoke_fixture_privileges()

    @staticmethod
    def is_local():
        return settings.ENVIRONMENT == LOCAL_ENVIRONMENT

    def revoke_fixture_privileges(self):
        """Strip staff and superuser from every user after a reset.

        users.json marks dozens of fixture users as staff and one as a
        superuser, and every one of them has the committed password, so on
        an internet-reachable host each is a public admin login. The
        database has just been rebuilt from fixtures, so every user in it
        is a fixture user. Anyone who needs admin access on a deployed
        environment should create their own account with a private
        password instead (OSDEV-3996).
        """
        revoked = User.objects.filter(
            Q(is_staff=True) | Q(is_superuser=True)
        ).update(is_staff=False, is_superuser=False)

        self.stdout.write(
            'Revoked staff and superuser rights from {} fixture users '
            '(DJANGO_ENV is {}).'.format(revoked, settings.ENVIRONMENT)
        )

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

        if cls.is_local():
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
