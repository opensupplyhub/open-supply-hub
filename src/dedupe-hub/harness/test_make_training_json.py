"""Tests for make_training_json.eval_overlap. Run from the harness folder: python3 -m unittest discover -p 'test_make_training_json.py'"""
import csv
import os
import tempfile
import unittest

from make_training_json import curate, drop_placeholders, eval_overlap, only_countries, parse_countries, placeholder_kind


class EvalOverlapTest(unittest.TestCase):
    """eval_overlap counts selected training pairs that also appear in the evaluation file."""

    def _eval_file(self, ids):
        """Write a small eval_set.csv holding the given match ids; return its path."""
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
        self.addCleanup(os.unlink, handle.name)
        writer = csv.writer(handle)
        writer.writerow(["match_id", "country", "pick_one", "exact_text"])
        for mid in ids:
            writer.writerow([mid, "xx", 0, 0])
        handle.close()
        return handle.name

    def test_no_overlap_is_zero(self):
        """A training selection with no pair in the evaluation file reports 0."""
        selected = [{"match_id": "1"}, {"match_id": "2"}]
        self.assertEqual(eval_overlap(selected, self._eval_file(["3", "4"])), 0)

    def test_counts_each_shared_pair(self):
        """Every training pair that is also an evaluation pair is counted once."""
        selected = [{"match_id": "1"}, {"match_id": "2"}, {"match_id": "3"}]
        self.assertEqual(eval_overlap(selected, self._eval_file(["2", "3", "9"])), 2)


class CurateMixTest(unittest.TestCase):
    """curate takes the requested number of each class, so the match to non-match mix can be changed."""

    def _rows(self):
        """A small pool: 60 matches and 60 non-matches, half of each with a long shared name prefix
        (so they count as hard), all in the training half."""
        rows = []
        for label in (0, 1):
            for i in range(60):
                hard = i % 2 == 0
                name = ("shared prefix long enough " + str(i)) if hard else ("x%d" % i)
                other = ("shared prefix long enough " + str(i) + "b") if hard else ("y%d" % i)
                rows.append({"match_id": "%d-%d" % (label, i), "label": label,
                             "left": {"name": name, "address": "a", "country": "xx"},
                             "right": {"name": other, "address": "a", "country": "xx"},
                             "confidence": float(label), "train": True})
        return rows

    def _counts(self, selected):
        """(matches, non-matches) in a selection."""
        return (sum(r["label"] == 1 for r in selected), sum(r["label"] == 0 for r in selected))

    def test_default_is_equal_classes(self):
        """With only per_class set, both classes get that many pairs."""
        _, selected = curate(self._rows(), 20, 2.0 / 3.0)
        self.assertEqual(self._counts(selected), (20, 20))

    def test_classes_can_differ(self):
        """per_match and per_distinct set each class's size on its own."""
        _, selected = curate(self._rows(), 20, 2.0 / 3.0, per_match=10, per_distinct=40)
        self.assertEqual(self._counts(selected), (10, 40))


class PlaceholderTest(unittest.TestCase):
    """Matches stamped with a confidence of exactly 1.000 are made by a person, not scored by the matcher."""

    def _row(self, mid, label, confidence, same_text):
        """One pair with a label, a recorded confidence, and item and facility text that are the same or different."""
        left = {"name": "acme", "address": "1 main st", "country": "tr"}
        right = dict(left) if same_text else {"name": "other", "address": "2 high st", "country": "tr"}
        return {"match_id": str(mid), "label": label, "confidence": confidence, "left": left, "right": right, "train": True}

    def test_kinds(self):
        """A confirmed pair at 1.000 is "identical" or "different" by its text; any other pair is not a placeholder."""
        self.assertEqual(placeholder_kind(self._row(1, 1, 1.0, True)), "identical")
        self.assertEqual(placeholder_kind(self._row(2, 1, 1.0, False)), "different")
        self.assertIsNone(placeholder_kind(self._row(3, 1, 0.62, True)))
        self.assertIsNone(placeholder_kind(self._row(4, 0, 1.0, False)))

    def _pool(self):
        """Ten ordinary matches, five identical-text placeholders, five different-text placeholders and ten non-matches."""
        rows = [self._row(i, 1, 0.6, False) for i in range(10)]
        rows += [self._row(100 + i, 1, 1.0, True) for i in range(5)]
        rows += [self._row(200 + i, 1, 1.0, False) for i in range(5)]
        rows += [self._row(300 + i, 0, 0.4, False) for i in range(10)]
        return rows

    def test_drop_removes_every_placeholder(self):
        """"drop" leaves no placeholder and keeps the other matches and every non-match."""
        kept = drop_placeholders(self._pool(), "drop")
        self.assertEqual((sum(1 for r in kept if placeholder_kind(r)), len(kept)), (0, 20))

    def test_drop_identical_keeps_the_different_text_ones(self):
        """"drop-identical" removes only the placeholders whose item and facility text are the same."""
        kept = drop_placeholders(self._pool(), "drop-identical")
        self.assertEqual(sorted(placeholder_kind(r) for r in kept if placeholder_kind(r)), ["different"] * 5)

    def test_keep_changes_nothing(self):
        """"keep" returns every pair."""
        self.assertEqual(len(drop_placeholders(self._pool(), "keep")), 30)

    def test_share_thins_placeholders_to_a_fraction_of_the_matches(self):
        """With a share of 0.2 and ten ordinary matches, at most two placeholders remain (2 of 12 is under a fifth)."""
        kept = drop_placeholders(self._pool(), "keep", share=0.2)
        self.assertLessEqual(sum(1 for r in kept if placeholder_kind(r)), 2)
        self.assertEqual(sum(1 for r in kept if r["label"] == 1 and not placeholder_kind(r)), 10)

    def test_match_type_decides_when_the_file_has_it(self):
        """With a match_type, only the four person-made types are placeholders, whatever the confidence, and the type name is returned."""
        row = self._row(1, 1, 0.5, False)
        row["match_type"] = "moderation_event_confirmed_match"
        self.assertEqual(placeholder_kind(row), "moderation_event_confirmed_match")
        row["match_type"] = "single_gazetteer_match"
        row["confidence"] = 1.0
        self.assertIsNone(placeholder_kind(row))

    def test_drop_identical_drops_the_new_facility_type_when_known(self):
        """"drop-identical" removes all_potential_matches_rejected rows, and keeps moderation-event ones, when the file has the type."""
        new_facility = self._row(1, 1, 1.0, False)
        new_facility["match_type"] = "all_potential_matches_rejected"
        moderated = self._row(2, 1, 1.0, False)
        moderated["match_type"] = "moderation_event_confirmed_match"
        self.assertEqual([r["match_id"] for r in drop_placeholders([new_facility, moderated], "drop-identical")], ["2"])

    def test_unknown_mode_is_refused(self):
        """A mode that is not keep, drop or drop-identical raises a clear error."""
        with self.assertRaises(ValueError):
            drop_placeholders(self._pool(), "sometimes")


class CountryFilterTest(unittest.TestCase):
    """parse_countries and only_countries pick one region's pairs."""

    def test_parse_handles_case_and_spaces(self):
        """Codes are lowercased and trimmed; an empty value means no filter."""
        self.assertEqual(parse_countries("CN, tw ,hk"), {"cn", "tw", "hk"})
        self.assertIsNone(parse_countries(""))
        self.assertIsNone(parse_countries(None))

    def test_only_countries_keeps_the_region(self):
        """Only rows from the listed countries are kept; with no codes every row is kept."""
        rows = [{"country": "in"}, {"country": "pk"}, {"country": "us"}]
        self.assertEqual([r["country"] for r in only_countries(rows, {"in", "pk"})], ["in", "pk"])
        self.assertEqual(len(only_countries(rows, None)), 3)


class HardSelectionTest(unittest.TestCase):
    """The hard-pair share and the way hard pairs are chosen can be changed."""

    def _rows(self):
        """40 matches and 40 non-matches. Half of each class has lookalike names (hard by probe); a further
        quarter has a recorded score that disagrees with the label (hard only by surprise)."""
        rows = []
        for label in (0, 1):
            for i in range(40):
                look = i % 2 == 0
                name = ("shared prefix long enough %d" % i) if look else ("x%d" % i)
                other = name + "b" if look else "y%d" % i
                conf = (1.0 - label) if i % 4 == 1 else float(label)        # i % 4 == 1: disagrees with the label
                rows.append({"match_id": "%d-%d" % (label, i), "label": label,
                             "left": {"name": name, "address": "a", "country": "xx"},
                             "right": {"name": other, "address": "a", "country": "xx"},
                             "confidence": conf, "train": True})
        return rows

    def test_hard_share_changes_the_mix(self):
        """A higher hard share draws more lookalike or disputed pairs into the selection."""
        low = sum(r["probe"] or r["surprise"] for r in curate(self._rows(), 10, 0.0)[1])
        high = sum(r["probe"] or r["surprise"] for r in curate(self._rows(), 10, 1.0)[1])
        self.assertLess(low, high)

    def test_no_surprise_ignores_the_recorded_score(self):
        """With use_surprise off, a pair is hard only if its names are lookalikes, so no surprise-only pair
        counts as hard and the 'hard' pool is smaller."""
        with_s = curate(self._rows(), 10, 1.0)[1]
        without = curate(self._rows(), 10, 1.0, use_surprise=False)[1]
        self.assertTrue(all(r["probe"] for r in without if r["label"] == 1))
        self.assertGreater(sum(not r["probe"] for r in with_s), sum(not r["probe"] for r in without))


if __name__ == "__main__":
    unittest.main()
