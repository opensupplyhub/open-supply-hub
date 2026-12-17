import os
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.config import Settings, settings

FLAGS = ('similarity_scoring_enabled', 'similarity_decision_enabled')


def build_settings(**flags):
    # Inherit every other field from the already-loaded settings and keep
    # ambient SIMILARITY_* env vars from leaking into the flags under test.
    base = settings.dict(exclude=set(FLAGS))
    with patch.dict(os.environ):
        for name in FLAGS:
            os.environ.pop(name.upper(), None)
        return Settings(**base, **flags)


class TestSimilarityFlags(unittest.TestCase):
    def test_both_flags_default_to_false(self):
        s = build_settings()
        self.assertFalse(s.similarity_scoring_enabled)
        self.assertFalse(s.similarity_decision_enabled)

    def test_flags_read_from_environment(self):
        with patch.dict(os.environ, {'SIMILARITY_SCORING_ENABLED': 'true'}):
            s = Settings(**settings.dict(exclude=set(FLAGS)))
        self.assertTrue(s.similarity_scoring_enabled)

    def test_shadow_and_new_path_only_are_valid(self):
        shadow = build_settings(similarity_scoring_enabled='true')
        self.assertTrue(shadow.similarity_scoring_enabled)
        self.assertFalse(shadow.similarity_decision_enabled)
        s = build_settings(similarity_scoring_enabled='true',
                           similarity_decision_enabled='true')
        self.assertTrue(s.similarity_decision_enabled)

    def test_decision_on_scoring_off_is_refused(self):
        with self.assertRaises(ValidationError) as ctx:
            build_settings(similarity_decision_enabled='true')
        self.assertIn('SIMILARITY_SCORING_ENABLED', str(ctx.exception))

    def test_decision_on_scoring_explicitly_off_is_refused(self):
        with self.assertRaises(ValidationError):
            build_settings(similarity_decision_enabled='true',
                           similarity_scoring_enabled='false')


if __name__ == '__main__':
    unittest.main()
