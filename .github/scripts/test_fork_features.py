#!/usr/bin/env python3
"""Tests for the fork feature source of truth and for reading each feature's patch apart."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fork_features as ff

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).resolve().parent / "fork_features.py"

MAGNIFIER_PATCH = ROOT / (
    "patches/src/main/kotlin/app/morphe/patches/youtube/layout/player/buttons/MagnifierReconPatch.kt"
)
AMBIENT_PATCH = ROOT / (
    "patches/src/main/kotlin/app/morphe/patches/youtube/layout/hide/ambientmode/AmbientModePatch.kt"
)

# Symbols a fork patch would name if it started to depend on the other feature's patch,
# or on the other feature's user-facing name. Either one would stop the patch from being
# applied on its own, so both stay out of the feature that does not own them.
MAGNIFIER_FOREIGN = ("ambientModePatch", "AmbientModePatch")
AMBIENT_FOREIGN = ("magnifierReconPatch", "MagnifierReconPatch", ff.MAGNIFIER_PATCH_NAME)


class FeatureSourceTest(unittest.TestCase):
    def test_tree_carries_both_features(self):
        self.assertEqual(ff.check_feature_invariants(ROOT), [])

    def test_automation_is_part_of_the_hashed_source(self):
        listed = set(ff.TRACKED_FILES)
        for path in (
            ".github/scripts/fork_features.py",
            ".github/scripts/fork_version.py",
            ".github/workflows/stable_sync.yml",
            ".github/workflows/upstream_sync.yml",
        ):
            with self.subTest(path=path):
                self.assertIn(path, listed)

    def test_list_files_command_prints_the_hashed_source(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "list-files"],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), list(ff.TRACKED_FILES))


class SingleFeaturePatchTest(unittest.TestCase):
    """Each fork feature has to patch on its own without pulling in the other."""

    def test_magnifier_patch_does_not_reference_the_ambient_patch(self):
        source = MAGNIFIER_PATCH.read_text(encoding="utf-8")
        self.assertEqual(source.count(f'name = "{ff.MAGNIFIER_PATCH_NAME}"'), 1)
        for symbol in MAGNIFIER_FOREIGN:
            with self.subTest(symbol=symbol):
                self.assertNotIn(symbol, source)

    def test_ambient_patch_does_not_reference_the_magnifier_patch(self):
        source = AMBIENT_PATCH.read_text(encoding="utf-8")
        self.assertEqual(source.count(f'name = "{ff.AMBIENT_PATCH_NAME}"'), 1)
        for symbol in AMBIENT_FOREIGN:
            with self.subTest(symbol=symbol):
                self.assertNotIn(symbol, source)

    def test_patch_names_are_distinct(self):
        self.assertNotEqual(ff.MAGNIFIER_PATCH_NAME, ff.AMBIENT_PATCH_NAME)


if __name__ == "__main__":
    unittest.main()
