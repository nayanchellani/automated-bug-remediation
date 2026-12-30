"""Offline unit coverage of release/environment incident identity."""
import hashlib
import unittest
from types import SimpleNamespace

from app.core.fingerprint import compute_fingerprint, scope_fingerprint


class ScopeFingerprintTests(unittest.TestCase):
    def setUp(self):
        frame = SimpleNamespace(
            in_app=True, file="src/app.py", line=14, function="load"
        )
        self.raw, _ = compute_fingerprint("ValueError", "item 123 failed", [frame])

    def test_environments_separate_and_deduplicate(self):
        production = scope_fingerprint(self.raw, "v1", "production")
        self.assertEqual(production, scope_fingerprint(self.raw, "v1", "production"))
        self.assertNotEqual(production, scope_fingerprint(self.raw, "v1", "staging"))
        self.assertNotEqual(production, scope_fingerprint(self.raw, "v2", "production"))

    def test_missing_and_blank_environment(self):
        unlabeled = scope_fingerprint(self.raw, None, None)
        for value in ("", "  ", "\t", None):
            with self.subTest(value=value):
                self.assertEqual(unlabeled, scope_fingerprint(self.raw, "", value))
        self.assertNotEqual(unlabeled, scope_fingerprint(self.raw, None, "production"))

    def test_whitespace_normalized_case_preserved(self):
        expected = scope_fingerprint(self.raw, "v1", "production")
        self.assertEqual(expected, scope_fingerprint(self.raw, " v1 ", " production "))
        self.assertNotEqual(expected, scope_fingerprint(self.raw, "v1", "Production"))

    def test_labels_are_encoded_independently(self):
        self.assertNotEqual(
            scope_fingerprint(self.raw, "v1:staging", "worker"),
            scope_fingerprint(self.raw, "v1", "staging:worker"),
        )
        self.assertEqual(len(scope_fingerprint(self.raw, "版本1", "预发布")), 64)

    def test_new_events_are_separate_from_legacy_groups(self):
        legacy = hashlib.sha256(f"v2:{self.raw}:v1".encode()).hexdigest()
        for env in (None, "production", "staging"):
            self.assertNotEqual(legacy, scope_fingerprint(self.raw, "v1", env))

    def test_distinct_error_groups_remain_distinct(self):
        other, _ = compute_fingerprint("TypeError", "unavailable", [])
        self.assertNotEqual(
            scope_fingerprint(self.raw, "v1", "production"),
            scope_fingerprint(other, "v1", "production"),
        )
