"""Tests for the deterministic half of the review-mining loop.

Run with:

    python3 -m unittest discover -s .agent/brain -p 'test_*.py'
"""

import unittest

import mine_reviews as miner


POSTED = "2026-12-01T10:00:00Z"
LATER = "2026-12-02T10:00:00Z"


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
        "author_association": "MEMBER",
    }
    base.update(overrides)
    return base


def reply(body, login="jamesjohnson4395", association="MEMBER"):
    return {
        "id": 2,
        "body": body,
        "user": {"login": login},
        "author_association": association,
    }


class ChangedRanges(unittest.TestCase):
    def test_parses_hunk_headers_on_both_sides(self):
        patch = "@@ -1,5 +1,7 @@\n context\n@@ -40,2 +60,10 @@\n more\n"
        self.assertEqual(
            miner.changed_ranges(patch),
            [(1, 5), (1, 7), (40, 41), (60, 69)],
        )

    def test_single_line_hunk_has_no_count(self):
        self.assertEqual(
            miner.changed_ranges("@@ -3 +9 @@\n"), [(3, 3), (9, 9)]
        )

    def test_a_deletion_keeps_the_lines_it_removed(self):
        # Deleting lines 1 to 180 leaves a new-side hunk of 1 to 3. Without
        # the old side, a comment on line 140 reads as untouched even though
        # the code it pointed at is exactly what went.
        ranges = miner.changed_ranges("@@ -1,183 +1,3 @@\n")
        self.assertTrue(
            any(start <= 140 <= end for start, end in ranges)
        )

    def test_empty_patch(self):
        self.assertEqual(miner.changed_ranges(None), [])


class RegionChanged(unittest.TestCase):
    def test_line_inside_a_hunk(self):
        changed = {"a.py": [(100, 160)]}
        self.assertTrue(miner.region_changed(changed, "a.py", 140, 140))

    def test_line_within_the_drift_window(self):
        # The comment sits 10 lines past the hunk, which the window absorbs.
        changed = {"a.py": [(100, 130)]}
        self.assertTrue(miner.region_changed(changed, "a.py", 140, 140))

    def test_line_far_from_any_hunk_is_not_a_match(self):
        # This is the case that used to mislabel a dismissal as accepted,
        # because some unrelated commit touched the same file.
        changed = {"a.py": [(1, 20)]}
        self.assertFalse(miner.region_changed(changed, "a.py", 900, 900))

    def test_a_fix_at_the_start_of_a_multi_line_comment_counts(self):
        # The comment covers 100 to 200 and the fix lands at 105. Testing
        # only the last line put the fix 70 lines outside the window.
        changed = {"a.py": [(100, 110)]}
        self.assertTrue(miner.region_changed(changed, "a.py", 100, 200))

    def test_untouched_file(self):
        self.assertFalse(
            miner.region_changed({"a.py": [(1, 20)]}, "b.py", 5, 5)
        )

    def test_failed_comparison_never_counts_as_changed(self):
        self.assertFalse(miner.region_changed(None, "a.py", 5, 5))

    def test_withheld_patch_falls_back_to_file_level(self):
        self.assertTrue(miner.region_changed({"a.py": None}, "a.py", 5, 5))

    def test_a_file_level_comment_matches_any_change(self):
        self.assertTrue(
            miner.region_changed({"a.py": [(1, 2)]}, "a.py", None, None)
        )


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

    def test_comparison_operators_are_not_html(self):
        # `<[^>]+>` ate everything between two operators, so the sentence
        # that decided whether this counted as a finding came out mangled.
        body = "Keep `a <= b` because `a >= b` reverses the boundary."
        self.assertEqual(miner.strip_markup(body), body)

    def test_a_lone_angle_bracket_survives(self):
        self.assertEqual(
            miner.strip_markup("fails when n < 0 and m > 1 both hold"),
            "fails when n < 0 and m > 1 both hold",
        )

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
    def label(self, head, replies, changed):
        return miner.label_thread(head, replies, changed)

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

    def test_a_failed_comparison_says_so_rather_than_nothing_changed(self):
        # A dropped connection reads exactly like a quiet quarter otherwise,
        # and the run has no way to tell anyone its sweep was partial.
        label, evidence = self.label(comment(), [], None)
        self.assertEqual(label, "unresolved")
        self.assertIn(evidence, miner.NO_COMPARISON)

    def test_the_reason_a_comparison_failed_is_carried_through(self):
        label, evidence = miner.label_thread(
            comment(), [], None, miner.ORPHANED_ANCHOR
        )
        self.assertEqual(evidence, miner.ORPHANED_ANCHOR)

    def test_a_reply_still_decides_when_the_comparison_failed(self):
        label, _ = self.label(comment(), [reply("Fixed in abc1234.")], None)
        self.assertEqual(label, "accepted")

    def test_one_reply_that_agrees_and_declines_is_a_decline(self):
        # "Agreed" matched the acceptance pattern and outranked the decline
        # in the same sentence, inverting the stated rule.
        label, _ = self.label(
            comment(), [reply("Agreed, but leaving this as is for now.")], {}
        )
        self.assertEqual(label, "rejected")

    def test_an_outsider_cannot_accept_their_own_finding(self):
        # The thread is admitted because a member engaged with it. Without
        # filtering the verdict by author, the outsider's own "Fixed" then
        # outranks the member's decline and the finding is counted as a team
        # standard nobody on the team agreed to.
        label, _ = self.label(
            comment(author_association="NONE"),
            [
                reply("Out of scope for this PR."),
                reply(
                    "Fixed.", login="passer-by", association="NONE"
                ),
            ],
            {},
        )
        self.assertEqual(label, "rejected")

    def test_a_bot_saying_fixed_is_not_a_verdict(self):
        label, _ = self.label(
            comment(),
            [reply(
                "Fixed in abc1234.",
                login="coderabbitai[bot]",
                association="NONE",
            )],
            {},
        )
        self.assertEqual(label, "unresolved")

    def test_a_quoted_decline_above_a_fix_is_still_a_fix(self):
        label, _ = self.label(
            comment(),
            [reply("> this looks intentional\n\nFixed in abc1234.")],
            {},
        )
        self.assertEqual(label, "accepted")


class ChangesAfter(unittest.TestCase):
    """What counts as the pull request changing its own code."""

    def setUp(self):
        # Every commit these tests need is pre-cached, so a call to the API
        # means the lookup went somewhere it should not have.
        self.real_api = miner.gh_api
        miner.gh_api = self.forbidden
        self.commits = {
            1506: [
                {"sha": "aaa", "is_merge": False, "date": POSTED},
                {"sha": "mmm", "is_merge": True, "date": LATER},
                {"sha": "bbb", "is_merge": False, "date": LATER},
            ]
        }
        self.ranges = {
            "aaa": {"src/django/api/views.py": [(10, 20)]},
            "mmm": {"doc/release/RELEASE-NOTES.md": [(1, 40)]},
            "bbb": {"src/django/api/views.py": [(130, 150)]},
        }

    def tearDown(self):
        miner.gh_api = self.real_api

    def forbidden(self, path):
        raise AssertionError(f"unexpected API call: {path}")

    def after(self, anchor, number=1506, posted=POSTED):
        return miner.changes_after(
            "o/r", number, anchor, posted, self.commits, self.ranges, {}
        )

    def test_a_merge_from_main_is_not_the_authors_work(self):
        # The whole reason this stopped comparing against the pull request
        # head: a "Merge branch 'main'" commit moves RELEASE-NOTES.md, and
        # every finding in it then read as accepted.
        changed, _ = self.after("aaa")
        self.assertNotIn("doc/release/RELEASE-NOTES.md", changed)

    def test_later_commits_on_the_branch_still_count(self):
        self.assertEqual(
            self.after("aaa"),
            ({"src/django/api/views.py": [(130, 150)]}, None),
        )

    def test_commits_before_the_comment_are_not_counted(self):
        # "aaa" is the commit the comment was left on, so its own changes are
        # what the comment is about, not a response to it.
        self.assertEqual(self.after("bbb"), ({}, None))

    def test_an_orphaned_anchor_says_the_commit_is_gone(self):
        # A force push leaves the comment anchored to a commit the pull
        # request no longer lists. Rerunning will never change that, so it
        # has to read differently from a sweep that failed.
        self.assertEqual(
            self.after("gone"), (None, miner.ORPHANED_ANCHOR)
        )

    def test_an_unreadable_commit_list_is_worth_retrying(self):
        self.commits[1506] = None
        self.assertEqual(self.after("aaa"), (None, miner.UNREADABLE))

    def test_an_unreadable_commit_does_not_read_as_nothing_changed(self):
        # The commit we could not read might hold the very fix the finding
        # is about, so a partial fold would label it unresolved on evidence
        # that was never gathered.
        del self.ranges["bbb"]
        self.ranges["bbb"] = None
        self.assertEqual(self.after("aaa"), (None, miner.UNREADABLE))

    def test_work_that_predates_the_comment_is_not_a_response(self):
        # A review can be left on a commit that is not the branch tip, so a
        # commit can sit after the anchor and still have been written before
        # the reviewer said anything.
        self.commits[1506][2]["date"] = "2026-12-01T09:00:00Z"
        self.assertEqual(self.after("aaa", posted=POSTED), ({}, None))

    def test_the_result_is_cached_per_anchor_and_timestamp(self):
        # Two comments can share an anchor and still have different work
        # following them, so the timestamp belongs in the key.
        cache = {}
        miner.changes_after(
            "o/r", 1506, "aaa", POSTED, self.commits, self.ranges, cache
        )
        self.assertIn((1506, "aaa", POSTED), cache)


class FoldRanges(unittest.TestCase):
    def test_ranges_from_two_commits_are_both_kept(self):
        total = {"a.py": [(1, 5)]}
        miner.fold_ranges(total, {"a.py": [(40, 44)]})
        self.assertEqual(total, {"a.py": [(1, 5), (40, 44)]})

    def test_a_withheld_patch_widens_the_file_to_file_level(self):
        total = {"a.py": [(1, 5)]}
        miner.fold_ranges(total, {"a.py": None})
        self.assertIsNone(total["a.py"])

    def test_a_new_file_is_added(self):
        total = {}
        miner.fold_ranges(total, {"b.py": [(2, 3)]})
        self.assertEqual(total, {"b.py": [(2, 3)]})


class IsMachine(unittest.TestCase):
    def test_a_bot_account(self):
        self.assertTrue(
            miner.is_machine({"user": {"login": "coderabbitai[bot]"}})
        )

    def test_our_own_reviewer_under_a_human_account(self):
        # The findings oshub-code-review posts carry its marker but the
        # reviewer's own name. Reading them as a team member's words is how
        # the loop ends up learning from itself.
        self.assertTrue(
            miner.is_machine(
                {
                    "user": {"login": "daniellekain"},
                    "body": "<!-- oshub-code-review:3 -->\n"
                            "**oshub-code-review (blocking):** the default "
                            "is never applied when the value is empty.",
                }
            )
        )

    def test_a_person_writing_their_own_finding(self):
        self.assertFalse(miner.is_machine(comment()))


class WorthMining(unittest.TestCase):
    def test_a_team_members_finding(self):
        self.assertTrue(miner.worth_mining(comment(), []))

    def test_an_outside_comment_on_a_public_repository(self):
        # Anyone can review here, and stage 2 turns a finding's text into
        # hooks. An outsider's words do not get to steer the brain alone.
        self.assertFalse(
            miner.worth_mining(comment(author_association="NONE"), [])
        )

    def test_an_outside_comment_a_team_member_picked_up(self):
        self.assertTrue(
            miner.worth_mining(
                comment(author_association="NONE"),
                [reply("Good catch, fixing.")],
            )
        )

    def test_an_unanswered_bot_finding(self):
        self.assertFalse(
            miner.worth_mining(
                comment(
                    user={"login": "coderabbitai[bot]"},
                    author_association="NONE",
                ),
                [],
            )
        )

    def test_our_own_reviewer_needs_the_same_endorsement_as_a_bot(self):
        head = comment(
            body="<!-- oshub-code-review:1 --> the flag is read per claim."
        )
        self.assertFalse(miner.worth_mining(head, []))
        self.assertTrue(
            miner.worth_mining(head, [reply("Agreed, fixed in abc1234.")])
        )

    def test_one_machine_endorsing_another_is_not_endorsement(self):
        self.assertFalse(
            miner.worth_mining(
                comment(user={"login": "coderabbitai[bot]"},
                        author_association="NONE"),
                [reply("Good catch.", login="coderabbitai[bot]",
                       association="NONE")],
            )
        )


def finding(label, score, created_at="2026-12-01T00:00:00Z"):
    return {
        "label": label,
        "quality_score": score,
        "quality": miner.tier_for(score),
        "created_at": created_at,
        "pr": 1506,
        "path": "src/django/api/views.py",
        "body": "A finding, stated plainly.",
        "url": "https://github.com/o/r/pull/1506#discussion_r1",
    }


class OrderAndCap(unittest.TestCase):
    def test_accepted_findings_outrank_a_stronger_unresolved_one(self):
        # The cap is a cost control on the tail stage 2 never reads. A weak
        # accepted finding is one of the three strikes a rule needs; an
        # unresolved one is context.
        ordered = miner.order_findings(
            [finding("unresolved", 9), finding("accepted", 1)]
        )
        self.assertEqual(
            [f["label"] for f in ordered], ["accepted", "unresolved"]
        )

    def test_strongest_first_within_a_label(self):
        ordered = miner.order_findings(
            [finding("accepted", 2), finding("accepted", 7)]
        )
        self.assertEqual([f["quality_score"] for f in ordered], [7, 2])

    def test_the_cap_takes_the_unresolved_tail_first(self):
        kept, dropped = miner.apply_cap(
            miner.order_findings(
                [finding("accepted", 1), finding("unresolved", 9)]
            ),
            1,
        )
        self.assertEqual([f["label"] for f in kept], ["accepted"])
        self.assertEqual(dropped, {"unresolved": 1})

    def test_no_cap_keeps_everything(self):
        findings = [finding("accepted", 1)] * 3
        kept, dropped = miner.apply_cap(findings, 0)
        self.assertEqual(len(kept), 3)
        self.assertEqual(dropped, {})


class Excerpt(unittest.TestCase):
    def test_a_weak_finding_is_trimmed_harder(self):
        # Trimming the nits is what keeps every accepted finding in the pack,
        # and the nits are the recurrence a cluster is counted from.
        body = "x" * 3000
        self.assertEqual(
            len(miner.excerpt(body, "weak", 2000, 800)), 800
        )
        self.assertEqual(
            len(miner.excerpt(body, "strong", 2000, 800)), 2000
        )

    def test_a_short_finding_is_left_alone(self):
        self.assertEqual(miner.excerpt("brief", "weak", 2000, 800), "brief")


class RenderIndex(unittest.TestCase):
    def pack(self, **overrides):
        base = {
            "repo": "o/r",
            "command": "python3 .agent/brain/mine_reviews.py --out pack.json",
            "findings_digest": "abc123def456",
            "since": "2026-09-19T00:00:00Z",
            "until": None,
            "generated_from_comments": 812,
            "counts": {"accepted": 2},
            "dropped_by_label": {},
            "window_incomplete": False,
            "findings": [finding("accepted", 7)],
        }
        base.update(overrides)
        return base

    def test_every_finding_links_to_its_comment(self):
        # The pack itself is too big to commit, so this index is what a
        # reviewer actually gets to open.
        index = miner.render_index(self.pack())
        self.assertIn(
            "https://github.com/o/r/pull/1506#discussion_r1", index
        )
        self.assertIn("#1506", index)

    def test_the_command_is_stated_so_the_pack_can_be_remade(self):
        self.assertIn("--out pack.json", miner.render_index(self.pack()))

    def test_a_pipe_in_a_finding_does_not_break_the_table(self):
        hit = finding("accepted", 7)
        hit["body"] = "use `a | b` here"
        index = miner.render_index(self.pack(findings=[hit]))
        row = [line for line in index.splitlines() if "#1506" in line][0]
        self.assertEqual(row.count("|") - row.count("\\|"), 7)

    def test_an_incomplete_sweep_says_so(self):
        index = miner.render_index(self.pack(window_incomplete=True))
        self.assertIn("Incomplete", index)


if __name__ == "__main__":
    unittest.main()
