import os

from contextlib import contextmanager
from unittest.mock import patch

from api.management.commands.reset_database import Command
from django.test import SimpleTestCase


@contextmanager
def token_environment(**values):
    """Run with exactly these token variables set, and no others.

    `patch.dict` restores the whole mapping afterwards, so popping inside it
    is safe, and the rest of the environment is left alone because Django's
    settings are read from it.
    """
    with patch.dict(os.environ):
        for name in ('ADMIN_API_TOKEN', 'USER_API_TOKEN'):
            os.environ.pop(name, None)

        os.environ.update(values)

        yield


class ResetDatabaseTokenSeedingTest(SimpleTestCase):
    """How reset_database seeds the fixture users' API tokens (OSDEV-3961).

    The two keys used to be written into this command's source, which
    published a working superuser token and reseeded it onto the hosted
    Development environment on every restore-enabled deploy. They now come
    from the environment, and an environment that sets neither has to get a
    generated key rather than a predictable one.
    """

    @staticmethod
    def __seed(environment, *args):
        with token_environment(**environment):
            with patch(
                'api.management.commands.reset_database.call_command'
            ) as call:
                Command.make_token(*args)

        return call.call_args.kwargs

    def test_an_unset_variable_leaves_the_key_to_be_generated(self):
        # The deployed case. Passing no key is what lets
        # `Token.objects.create` generate one.
        options = self.__seed({}, 2, True, 'ADMIN_API_TOKEN')

        self.assertNotIn('token_key', options)
        self.assertEqual(options['user_id'], 2)
        self.assertIs(options['is_admin'], True)

    def test_the_seeded_key_is_never_echoed(self):
        # This command's deployed run is printed into a public GitHub
        # Actions log by `deployment/run_cli_task`, so a generated
        # superuser key must not reach its output (OSDEV-3961).
        options = self.__seed({}, 2, True, 'ADMIN_API_TOKEN')

        self.assertIs(options['no_echo_key'], True)

    def test_an_empty_variable_is_treated_as_unset(self):
        # `.env.sample` ships both variables empty, so a developer who
        # copied it without running `scripts/reset_database` reaches here
        # with an empty string rather than a missing key.
        options = self.__seed(
            {'ADMIN_API_TOKEN': ''}, 2, True, 'ADMIN_API_TOKEN'
        )

        self.assertNotIn('token_key', options)

    def test_a_set_variable_is_passed_through_unchanged(self):
        # Built rather than written out: a literal 40-character hex string
        # is what the secret scanner matches on.
        key = 'ab' * 20

        options = self.__seed(
            {'USER_API_TOKEN': key}, 3, False, 'USER_API_TOKEN'
        )

        self.assertEqual(options['token_key'], key)

    def test_each_variable_only_seeds_its_own_user(self):
        options = self.__seed(
            {'ADMIN_API_TOKEN': 'ab' * 20}, 3, False, 'USER_API_TOKEN'
        )

        self.assertNotIn('token_key', options)

    def test_the_fixture_users_keep_their_intended_privilege(self):
        with token_environment():
            with patch(
                'api.management.commands.reset_database.call_command'
            ) as call:
                Command().handle()

        seeded = [
            seed for seed in call.call_args_list
            if seed.args[:1] == ('make_token',)
        ]

        self.assertEqual(
            [(seed.kwargs['user_id'], seed.kwargs['is_admin'])
             for seed in seeded],
            [(2, True), (3, False)]
        )
