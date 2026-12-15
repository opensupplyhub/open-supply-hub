import os

from contextlib import contextmanager
from io import StringIO
from unittest.mock import patch

from api.management.commands.reset_database import Command
from api.models import User
from django.core.management.base import CommandError
from django.db.models import Q
from django.test import SimpleTestCase, TestCase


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

    def test_the_fixture_users_keep_their_intended_privilege_locally(self):
        with token_environment():
            with patch(
                'api.management.commands.reset_database.settings'
            ) as settings:
                settings.ENVIRONMENT = 'Local'
                with patch(
                    'api.management.commands.reset_database.call_command'
                ) as call:
                    with patch.object(
                        Command, 'revoke_fixture_privileges'
                    ) as revoke:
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
        revoke.assert_not_called()


class ResetDatabaseFixturePrivilegeGuardTest(SimpleTestCase):
    """Fixture users are not admins outside a developer's machine.

    Every fixture user has the password whose hash is committed in
    api/fixtures/users.json, so a staff or superuser fixture account on a
    deployed environment is a public admin login (OSDEV-3996).
    """

    @staticmethod
    def __handle(environment_name):
        """Run handle() and return the order of the privilege-related calls.

        Each entry is ('make_token', user_id, is_admin) or ('revoke',).
        """
        steps = []

        def record_command(name, *args, **kwargs):
            if name == 'make_token':
                steps.append(
                    ('make_token', kwargs['user_id'], kwargs['is_admin'])
                )

        with token_environment():
            with patch(
                'api.management.commands.reset_database.settings'
            ) as settings:
                settings.ENVIRONMENT = environment_name
                with patch(
                    'api.management.commands.reset_database.call_command',
                    side_effect=record_command,
                ):
                    with patch.object(
                        Command,
                        'revoke_fixture_privileges',
                        autospec=True,
                        side_effect=lambda _: steps.append(('revoke',)),
                    ):
                        Command().handle()

        return steps

    def test_no_fixture_user_is_made_an_admin_off_a_developer_machine(self):
        for environment_name in ('Development', 'Test', 'Production'):
            with self.subTest(environment=environment_name):
                steps = self.__handle(environment_name)

                self.assertEqual(
                    [step for step in steps if step[0] == 'make_token'],
                    [('make_token', 2, False), ('make_token', 3, False)]
                )

    def test_privileges_are_revoked_after_every_other_step(self):
        # Revoking last means no later step can grant a privilege back.
        steps = self.__handle('Development')

        self.assertEqual(steps[-1], ('revoke',))
        self.assertEqual(steps.count(('revoke',)), 1)


class ResetDatabaseRevokeFixturePrivilegesTest(TestCase):
    """The revoke step against the real fixture users (OSDEV-3996)."""

    fixtures = ['users.json']

    def test_no_fixture_user_keeps_staff_or_superuser(self):
        privileged = Q(is_staff=True) | Q(is_superuser=True)

        # Guards the test itself: the fixture must still contain admins,
        # or the assertion below would pass without revoking anything.
        self.assertTrue(User.objects.filter(is_superuser=True).exists())
        self.assertTrue(User.objects.filter(is_staff=True).exists())

        Command(stdout=StringIO()).revoke_fixture_privileges()

        self.assertFalse(User.objects.filter(privileged).exists())

    def test_fixture_users_are_otherwise_left_alone(self):
        before = set(User.objects.values_list('email', 'is_active'))

        Command(stdout=StringIO()).revoke_fixture_privileges()

        self.assertEqual(
            set(User.objects.values_list('email', 'is_active')), before
        )


class ResetDatabaseEnvironmentGuardTest(SimpleTestCase):
    """A supplied key is honoured only on a developer's machine.

    The variable names are plausible enough that a deployed environment
    could acquire them from a shared env file or a CI secret, which would
    seed a known superuser key on an internet-reachable host -- the
    exposure OSDEV-3961 exists to close. The restriction is a property of
    the code so that a stray variable fails the run rather than being
    trusted. It is checked up front, before any destructive reset, so a
    forbidden value cannot leave the database half-rebuilt.
    """

    @staticmethod
    def __check(environment_name, **token_values):
        with token_environment(**token_values):
            with patch(
                'api.management.commands.reset_database.settings'
            ) as settings:
                settings.ENVIRONMENT = environment_name
                Command.check_supplied_tokens()

    def test_a_supplied_key_is_allowed_locally(self):
        # Does not raise.
        self.__check('Local', ADMIN_API_TOKEN='a' * 40)

    def test_a_supplied_key_is_refused_off_a_developer_machine(self):
        for environment_name in ('Development', 'Test', 'Production'):
            with self.subTest(environment=environment_name):
                with self.assertRaises(CommandError):
                    self.__check(environment_name, ADMIN_API_TOKEN='a' * 40)

    def test_the_user_token_alone_is_refused_before_any_reset(self):
        # The case that motivated moving the check: a set USER_API_TOKEN
        # must fail before recreate_db_structure, not after the admin
        # token is already created. check_supplied_tokens runs first in
        # handle() and raises here, so no reset happens.
        with self.assertRaises(CommandError):
            self.__check('Development', USER_API_TOKEN='b' * 40)

    def test_no_supplied_token_is_allowed_off_a_developer_machine(self):
        # The normal deployed case: neither variable set, nothing raised,
        # tokens will be generated.
        self.__check('Production')

    def test_handle_checks_tokens_before_recreating_the_database(self):
        # The regression this guards: validation must precede the
        # destructive calls. With a forbidden token set, handle() raises
        # and never calls recreate_db_structure.
        with token_environment(ADMIN_API_TOKEN='a' * 40):
            with patch(
                'api.management.commands.reset_database.settings'
            ) as settings:
                settings.ENVIRONMENT = 'Development'
                with patch(
                    'api.management.commands.reset_database.call_command'
                ) as call:
                    with self.assertRaises(CommandError):
                        Command().handle()
        call.assert_not_called()

    def test_a_malformed_local_key_is_refused_before_any_reset(self):
        # A local key that is not 40 hex characters authenticates nothing.
        # make_token would reject it, but only after the database had been
        # torn down. The format is validated up front, in Local too, so the
        # run fails before anything destructive happens.
        with self.assertRaises(CommandError):
            self.__check('Local', ADMIN_API_TOKEN='not-a-valid-key')

    def test_a_malformed_local_key_stops_handle_before_recreating(self):
        # The handle()-level counterpart: a malformed local token raises
        # before recreate_db_structure, so the database is never recreated.
        with token_environment(ADMIN_API_TOKEN='too-short'):
            with patch(
                'api.management.commands.reset_database.settings'
            ) as settings:
                settings.ENVIRONMENT = 'Local'
                with patch(
                    'api.management.commands.reset_database.call_command'
                ) as call:
                    with self.assertRaises(CommandError):
                        Command().handle()
        call.assert_not_called()
