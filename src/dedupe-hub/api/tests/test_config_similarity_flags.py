import os
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.config import Settings

REQUIRED_ENV = {
    'DEDUPE_HUB_LIVE': 'True',
    'DEDUPE_HUB_NAME': 'name',
    'DEDUPE_HUB_VERSION': 'v',
    'BOOTSTRAP_SERVERS': 'kafka:9092',
    'SECURITY_PROTOCOL': 'PLAINTEXT',
    'CONSUMER_GROUP_ID': 'grp',
    'CONSUMER_CLIENT_ID': 'client',
    'TOPIC_DEDUPE_BASIC_NAME': 'topic',
    'ENV': 'Test',
    'ROLLBAR_SERVER_SIDE_ACCESS_TOKEN': '',
    'POSTGRES_HOST': 'db',
    'POSTGRES_PORT': '5432',
    'POSTGRES_USER': 'u',
    'POSTGRES_PASSWORD': 'p',
    'POSTGRES_DB': 'd',
    'GIT_COMMIT': 'abc',
}


def build_settings(**flags):
    env = dict(REQUIRED_ENV, **flags)
    with patch.dict(os.environ, env, clear=True):
        return Settings()


class TestSimilarityFlags(unittest.TestCase):
    def test_both_flags_default_to_false(self):
        s = build_settings()
        self.assertFalse(s.similarity_scoring_enabled)
        self.assertFalse(s.similarity_decision_enabled)

    def test_flags_read_from_environment(self):
        s = build_settings(SIMILARITY_SCORING_ENABLED='true')
        self.assertTrue(s.similarity_scoring_enabled)
        self.assertFalse(s.similarity_decision_enabled)

    def test_shadow_and_new_path_only_are_valid(self):
        build_settings(SIMILARITY_SCORING_ENABLED='true')
        s = build_settings(SIMILARITY_SCORING_ENABLED='true',
                           SIMILARITY_DECISION_ENABLED='true')
        self.assertTrue(s.similarity_decision_enabled)

    def test_decision_on_scoring_off_is_refused(self):
        with self.assertRaises(ValidationError) as ctx:
            build_settings(SIMILARITY_DECISION_ENABLED='true')
        self.assertIn('SIMILARITY_SCORING_ENABLED', str(ctx.exception))

    def test_decision_on_scoring_explicitly_off_is_refused(self):
        with self.assertRaises(ValidationError):
            build_settings(SIMILARITY_DECISION_ENABLED='true',
                           SIMILARITY_SCORING_ENABLED='false')


if __name__ == '__main__':
    unittest.main()
