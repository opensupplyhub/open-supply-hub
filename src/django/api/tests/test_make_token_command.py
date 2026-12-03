from argparse import ArgumentTypeError
from unittest.mock import patch

from api.management.commands.make_token import Command, boolean_argument
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class BooleanArgumentTest(SimpleTestCase):
    """Parsing of the --is-admin flag (OSDEV-3961).

    The flag was declared type=bool. argparse applies the callable to the
    raw string, and bool('false') is True, so every command line that
    tried to decline admin rights granted staff and superuser instead.
    """

    def test_accepts_true_and_false_in_any_case(self):
        self.assertIs(boolean_argument('true'), True)
        self.assertIs(boolean_argument('True'), True)
        self.assertIs(boolean_argument('false'), False)
        self.assertIs(boolean_argument('False'), False)
        self.assertIs(boolean_argument(' FALSE '), False)

    def test_rejects_anything_it_cannot_read_as_a_boolean(self):
        # Defaulting either way on a privilege flag is worse than failing.
        for value in ('maybe', '', '1', '0', 'yes', 'no'):
            with self.assertRaises(ArgumentTypeError):
                boolean_argument(value)


class MakeTokenCommandTest(SimpleTestCase):
    """The shell source make_token builds for `shell -c`."""

    @staticmethod
    def __generated_source(**options):
        command = Command()

        with patch(
            'api.management.commands.make_token.call_command'
        ) as call:
            command.handle(**options)

        return call.call_args[0][2]

    def test_declining_admin_does_not_grant_rights(self):
        source = self.__generated_source(
            user_id=3, is_admin=False, token_key=None
        )

        self.assertIn('user.is_staff = False;', source)
        self.assertIn('user.is_superuser = False;', source)

    def test_requesting_admin_grants_rights(self):
        source = self.__generated_source(
            user_id=2, is_admin=True, token_key=None
        )

        self.assertIn('user.is_staff = True;', source)
        self.assertIn('user.is_superuser = True;', source)

    def test_an_omitted_key_is_left_for_the_model_to_generate(self):
        source = self.__generated_source(
            user_id=3, is_admin=False, token_key=None
        )

        self.assertIn('Token.objects.create(user=user)', source)

    def test_a_supplied_key_is_passed_through(self):
        # Built rather than written out: a literal 40-character hex string
        # is what the secret scanner looks for, and it cannot tell a test
        # fixture from a real token.
        key = 'ab' * 20

        source = self.__generated_source(
            user_id=3, is_admin=False, token_key=key
        )

        self.assertIn("key='{}'".format(key), source)

    def test_the_key_is_reported_by_default(self):
        # An operator minting a token by hand has no other way to read it.
        source = self.__generated_source(
            user_id=2, is_admin=True, token_key=None
        )

        self.assertIn('{token.key}', source)

    def test_the_key_is_withheld_when_the_output_is_published(self):
        # `reset_database` sets this because `deployment/run_cli_task`
        # prints the task's log stream into a public GitHub Actions log,
        # which would republish the generated superuser key (OSDEV-3961).
        source = self.__generated_source(
            user_id=2, is_admin=True, token_key=None, no_echo_key=True
        )

        self.assertNotIn('{token.key}', source)
        self.assertIn('{user.email}', source)

    def test_a_key_that_is_not_forty_hex_characters_is_rejected(self):
        # The key reaches this command from the environment and is
        # interpolated into the shell source, so a value that could carry
        # Python has to be refused rather than escaped.
        keys = (
            "'); import os; ('",
            'A' * 40,
            'abc',
            'ab' * 20 + 'c',
        )

        for key in keys:
            with self.assertRaises(CommandError):
                self.__generated_source(
                    user_id=3, is_admin=False, token_key=key
                )
