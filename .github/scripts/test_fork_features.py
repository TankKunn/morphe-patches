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
UPSTREAM_SYNC = ROOT / ".github/workflows/upstream_sync.yml"

MAGNIFIER_PATCH = ROOT / (
    "patches/src/main/kotlin/app/morphe/patches/youtube/layout/player/buttons/MagnifierReconPatch.kt"
)
AMBIENT_PATCH = ROOT / (
    "patches/src/main/kotlin/app/morphe/patches/youtube/layout/hide/ambientmode/AmbientModePatch.kt"
)


def workflow_ref_checkout_paths():
    """Paths upstream_sync.yml copies out of the workflow's own ref into dev."""
    command = 'git checkout "$GITHUB_SHA" --'
    paths: list[str] = []
    collecting = False
    for raw in UPSTREAM_SYNC.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not collecting:
            if not line.startswith(command):
                continue
            collecting = True
            line = line[len(command) :].strip()
        continued = line.endswith("\\")
        token = line[:-1].strip() if continued else line
        if token:
            paths.append(token)
        if not continued:
            break
    return paths

# Symbols a fork patch would name if it started to depend on the other feature's patch,
# or on the other feature's user-facing name. Either one would stop the patch from being
# applied on its own, so both stay out of the feature that does not own them.
MAGNIFIER_FOREIGN = ("ambientModePatch", "AmbientModePatch")
AMBIENT_FOREIGN = ("magnifierReconPatch", "MagnifierReconPatch", ff.MAGNIFIER_PATCH_NAME)


class FeatureSourceTest(unittest.TestCase):
    def test_tree_carries_both_features(self):
        self.assertEqual(ff.check_feature_invariants(ROOT), [])

    def test_hash_covers_only_what_the_bundle_builds(self):
        """A release must only be published when its .mpp could differ.

        The overlay scripts and the extension unit test change how a tree is
        produced or checked, never the bytes the build packages, so they stay
        out of the source hash; a CI-only commit must not mint a version.
        """
        built = (set(ff.FORK_ONLY_FILES) | set(ff.UPSTREAM_OWNED_FILES)) - set(
            ff.UNBUILT_FEATURE_FILES
        )
        self.assertEqual(set(ff.PUBLISHED_FILES), built)
        for path in ff.OVERLAY_FILES + ff.UNBUILT_FEATURE_FILES:
            with self.subTest(path=path):
                self.assertNotIn(path, ff.PUBLISHED_FILES)

    def test_automation_still_travels_with_the_sync(self):
        """Unhashed automation is still checked out, or dev cannot apply it."""
        checked_out = set(workflow_ref_checkout_paths())
        for path in ff.OVERLAY_FILES:
            with self.subTest(path=path):
                self.assertIn(path, checked_out)

    def test_list_files_command_prints_the_hashed_source(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "list-files"],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), list(ff.PUBLISHED_FILES))
        self.assertNotIn(".github/", result.stdout)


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
