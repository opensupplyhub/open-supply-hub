import os

from django.core.management.base import BaseCommand
from django.core.management import call_command


class Command(BaseCommand):
    help = ('Usage: This management command resets the database and '
            'repopulates it with fixture data.')

    def handle(self, *args, **options):
        call_command('recreate_db_structure')
        call_command('enable_switches')
        call_command('process_fixtures')
        call_command('assign_groups')
        self.make_token(2, True, 'ADMIN_API_TOKEN')
        self.make_token(3, False, 'USER_API_TOKEN')

    @staticmethod
    def make_token(user_id, is_admin, environment_variable):
        """Seed one fixture user's API token.

        The key is taken from the environment so the local stack and its
        integration tests can agree on a value without one being committed.
        Deployed environments do not set these variables, so their tokens are
        generated and unguessable (OSDEV-3961).
        """
        options = {'user_id': user_id, 'is_admin': is_admin}
        token_key = os.environ.get(environment_variable)

        if token_key:
            options['token_key'] = token_key

        call_command('make_token', **options)
