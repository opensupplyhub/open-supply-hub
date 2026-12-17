"""Tests for the deterministic half of the review-mining loop.

Run with:

    python3 -m unittest discover -s .agent/brain -p 'test_*.py'
"""

import unittest

import mine_reviews as miner


def comment(**overrides):
    base = {
        "id": 1,
        "pull_request_url": "https://api.github.com/repos/o/r/pulls/1506",
        "original_commit_id": "aaa",
        "path": "src/django/api/views.py",
        "line": 140,
        "body": "A finding long enough to count as a reviewable claim, "
                "stated plainly.",
        "user": {"login": "daniellekain"},
    }
    base.update(overrides)
    return base


def reply(body, login="jamesjohnson4395"):
    return {"id": 2, "body": body, "user": {"login": login}}


class ChangedRanges(unittest.TestCase):
    def test_parses_hunk_headers(self):
        patch = "@@ -1,5 +1,7 @@\n context\n@@ -40,2 +60,10 @@\n more\n"
        self.assertEqual(miner.changed_ranges(patch), [(1, 7), (60, 69)])

    def test_single_line_hunk_has_no_count(self):
        self.assertEqual(miner.changed_ranges("@@ -3 +9 @@\n"), [(9, 9)])

    def test_empty_patch(self):
        self.assertEqual(miner.changed_ranges(None), [])


class RegionChanged(unittest.TestCase):
    def test_line_inside_a_hunk(self):
        changed = {"a.py": [(100, 160)]}
        self.assertTrue(miner.region_changed(changed, "a.py", 140))

    def test_line_within_the_drift_window(self):
        # The comment sits 10 lines past the hunk, which the window absorbs.
        changed = {"a.py": [(100, 130)]}
        self.assertTrue(miner.region_changed(changed, "a.py", 140))

    def test_line_far_from_any_hunk_is_not_a_match(self):
        # This is the case that used to mislabel a dismissal as accepted,
        # because some unrelated commit touched the same file.
        changed = {"a.py": [(1, 20)]}
        self.assertFalse(miner.region_changed(changed, "a.py", 900))

    def test_untouched_file(self):
        self.assertFalse(miner.region_changed({"a.py": [(1, 20)]}, "b.py", 5))

    def test_failed_comparison_never_counts_as_changed(self):
        self.assertFalse(miner.region_changed(None, "a.py", 5))

    def test_withheld_patch_falls_back_to_file_level(self):
        self.assertTrue(miner.region_changed({"a.py": None}, "a.py", 5))


class IsFinding(unittest.TestCase):
    def test_substantial_comment_is_a_finding(self):
        self.assertTrue(miner.is_finding("x" * 120))

    def test_short_dismissal_is_not(self):
        self.assertFalse(miner.is_finding("not worried about this detail."))
        self.assertFalse(miner.is_finding("I'm not worried about this?"))

    def test_short_acknowledgement_is_not(self):
        self.assertFalse(miner.is_finding("Fixed."))
        self.assertFalse(miner.is_finding("Confirmed!"))
        self.assertFalse(miner.is_finding("lgtm"))

    def test_short_but_substantive_question_survives(self):
        self.assertTrue(
            miner.is_finding("Should this be `&&` rather than `||`?")
        )

    def test_empty_body(self):
        self.assertFalse(miner.is_finding(""))


class StripMarkup(unittest.TestCase):
    def test_removes_html_comments_and_tags(self):
        body = (
            "<!-- marker --><picture><img src='x'></picture> "
            "**Real point** here"
        )
        self.assertEqual(miner.strip_markup(body), "**Real point** here")

    def test_removes_badge_images(self):
        self.assertEqual(
            miner.strip_markup("![badge](https://x/y.svg) text"), "text"
        )


class ScoreFinding(unittest.TestCase):
    def score(self, text, replies=(), association="MEMBER"):
        return miner.score_finding(text, list(replies), association)

    def test_a_reasoned_finding_outranks_a_bare_assertion(self):
        reasoned, _, _ = self.score(
            "`ZoneSetDownloadHelper` caches an entry for every facility and "
            "never evicts one, which is bounded per request but not in "
            "`export_csv`, because that holds one serializer across the whole "
            "batch loop, so memory grows until the export fails. " * 2
        )
        bare, _, _ = self.score("This looks wrong to me.")
        self.assertGreater(reasoned, bare)

    def test_a_patch_counts_for_something(self):
        with_patch, signals, _ = self.score(
            "This drops the value.\n```suggestion\nreturn value\n```"
        )
        without, _, _ = self.score("This drops the value.")
        self.assertGreater(with_patch, without)
        self.assertIn("came with a patch", signals)

    def test_self_declared_nit_is_penalised_not_dropped(self):
        plain, _, _ = self.score("The caller never uses this argument at all.")
        nit, signals, _ = self.score(
            "nit: the caller never uses this argument at all."
        )
        self.assertLess(nit, plain)
        self.assertIn("author marked it low severity", signals)

    def test_a_backticked_identifier_is_not_a_self_declared_nit(self):
        # `style` as a prop name was read as the author calling their own
        # finding a nit, which rated a correctness bug weak and disqualified
        # its whole cluster from promotion.
        score, signals, tier = self.score(
            "The `style` prop here overrides the theme token on every "
            "render for all users, so the override never takes effect."
        )
        self.assertNotIn("author marked it low severity", signals)
        self.assertNotEqual(tier, "weak")

    def test_severity_label_is_read_even_when_not_a_prefix(self):
        # CodeRabbit writes "**Minor**" and the review skill writes
        # "(nit):" a few characters in. Both are the author rating their own
        # finding, so neither should slip past as full weight.
        _, signals, _ = self.score(
            "**oshub-code-review (nit):** the flag is read per claim."
        )
        self.assertIn("author marked it low severity", signals)

    def test_high_severity_label_lifts_the_score(self):
        high, signals, _ = self.score("**Major** this drops writes silently.")
        low, _, _ = self.score("this drops writes silently.")
        self.assertGreater(high, low)
        self.assertIn("flagged high severity", signals)

    def test_hedging_lowers_the_score(self):
        hedged, signals, _ = self.score(
            "Not blocking, but the default is never applied when empty."
        )
        firm, _, _ = self.score(
            "The default is never applied when the value is empty."
        )
        self.assertLess(hedged, firm)

    def test_score_never_goes_negative(self):
        score, _, tier = self.score("nit: optional style, not blocking")
        self.assertGreaterEqual(score, 0)
        self.assertEqual(tier, "weak")

    def test_tiers_follow_the_thresholds(self):
        # Assert each boundary, so moving a threshold breaks this. Checking
        # one arbitrary score passes no matter what the thresholds become.
        self.assertEqual(miner.tier_for(miner.STRONG + 1), "strong")
        self.assertEqual(miner.tier_for(miner.STRONG), "strong")
        self.assertEqual(miner.tier_for(miner.STRONG - 1), "useful")
        self.assertEqual(miner.tier_for(miner.USEFUL), "useful")
        self.assertEqual(miner.tier_for(miner.USEFUL - 1), "weak")
        self.assertEqual(miner.tier_for(0), "weak")

    def test_thresholds_are_ordered(self):
        self.assertGreater(miner.STRONG, miner.USEFUL)


class IsoDay(unittest.TestCase):
    def test_accepts_a_real_date(self):
        self.assertEqual(miner.iso_day("2026-11-09"), "2026-11-09")

    def test_rejects_a_nonsense_date(self):
        # Windows are compared as strings, so an unvalidated bad date matches
        # nothing and the run reports zero findings, which reads exactly like
        # a quiet month. It has to fail instead.
        for bad in ("banana1234", "2026-13-01", "2026-11-9", "11-09-2026"):
            with self.assertRaises(miner.argparse.ArgumentTypeError):
                miner.iso_day(bad)


class ReplyMatching(unittest.TestCase):
    """Each of these mislabelled real threads before it was fixed."""

    def test_quoted_text_is_not_read_as_the_replier(self):
        # GitHub's reply box quotes the comment being answered, so the other
        # person's words were being scored as the replier's position.
        body = "> this looks intentional to me\n\nFixed in abc1234."
        text = miner.reply_text(body)
        self.assertTrue(miner.ACCEPTED_REPLY.match(text))
        self.assertIsNone(miner.REJECTED_REPLY.search(text))

    def test_as_is_does_not_match_inside_as_issue(self):
        body = "Good point, same as issues we hit before, will update"
        self.assertIsNone(miner.REJECTED_REPLY.search(body))

    def test_as_is_still_matches_a_real_decline(self):
        self.assertTrue(miner.REJECTED_REPLY.search("Leaving as is for now."))


class LabelThread(unittest.TestCase):
    def setUp(self):
        self.heads = {1506: "zzz"}

    def label(self, head, replies, changed):
        cache = {("aaa", "zzz"): changed}
        return miner.label_thread("o/r", head, replies, self.heads, cache)

    def test_nearby_edit_means_accepted(self):
        changed = {"src/django/api/views.py": [(130, 150)]}
        label, _ = self.label(comment(), [], changed)
        self.assertEqual(label, "accepted")

    def test_reply_saying_fixed_means_accepted(self):
        label, evidence = self.label(
            comment(), [reply("Fixed in abc1234.")], {}
        )
        self.assertEqual(label, "accepted")
        self.assertEqual(evidence, "reply says fixed")

    def test_decline_beats_a_nearby_edit(self):
        # Code around a declined finding often moves for unrelated reasons, so
        # the team's own word has to win.
        label, _ = self.label(
            comment(),
            [reply("Keeping this as is, the export path is unaffected.")],
            {"src/django/api/views.py": [(130, 150)]},
        )
        self.assertEqual(label, "rejected")

    def test_a_fix_reply_beats_a_decline_elsewhere_in_the_thread(self):
        label, _ = self.label(
            comment(),
            [reply("Out of scope for this PR."), reply("Fixed in abc1234.")],
            {},
        )
        self.assertEqual(label, "accepted")

    def test_silence_is_unresolved_not_accepted(self):
        label, _ = self.label(comment(), [], {})
        self.assertEqual(label, "unresolved")

    def test_one_reply_that_agrees_and_declines_is_a_decline(self):
        # "Agreed" matched the acceptance pattern and outranked the decline
        # in the same sentence, inverting the stated rule.
        label, _ = self.label(
            comment(), [reply("Agreed, but leaving this as is for now.")], {}
        )
        self.assertEqual(label, "rejected")

    def test_a_quoted_decline_above_a_fix_is_still_a_fix(self):
        label, _ = self.label(
            comment(),
            [reply("> this looks intentional\n\nFixed in abc1234.")],
            {},
        )
        self.assertEqual(label, "accepted")


if __name__ == "__main__":
    unittest.main()
