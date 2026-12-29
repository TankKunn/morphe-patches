#!/usr/bin/env python3
"""Unit tests for the fork's deterministic channel versions.

Run with: python3 -m unittest discover -s .github/scripts -p 'test_*.py'
"""
from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fork_version as fv

SCRIPT = Path(__file__).resolve().parent / "fork_version.py"

# Morphe Manager orders versions with app.morphe.patcher.patch.compareVersions
# (MorpheApp/morphe-patcher Versions.kt). It compares the leading numbers, then
# treats a suffixed version as older than the same version without one, and for
# two suffixed versions compares only the last dot-separated number of the whole
# string. Reproduced here so the tests pin the ordering clients actually use.
MANAGER_PRE_RELEASE = re.compile(r"^([\d.]+)[-._]?(dev|beta|rc|alpha|preview)", re.IGNORECASE)
MANAGER_LEADING = re.compile(r"^([\d.]+)(.*)$")


def _manager_parts(version: str):
    match = MANAGER_PRE_RELEASE.match(version) or MANAGER_LEADING.match(version)
    if not match:
        return None
    base = match.group(1)
    if not any(character.isdigit() for character in base):
        return None
    numbers = [int(part) if part.isdigit() else 0 for part in base.split(".")]
    suffix = match.group(2) or None
    return numbers, suffix


def manager_compare(left: str, right: str) -> int:
    left = left.strip().removeprefix("v").removeprefix("V")
    right = right.strip().removeprefix("v").removeprefix("V")
    if left == right:
        return 0
    left_parts = _manager_parts(left)
    right_parts = _manager_parts(right)
    if left_parts is None or right_parts is None:
        return (left > right) - (left < right)
    left_base, left_suffix = left_parts
    right_base, right_suffix = right_parts
    for index in range(max(len(left_base), len(right_base))):
        left_number = left_base[index] if index < len(left_base) else 0
        right_number = right_base[index] if index < len(right_base) else 0
        if left_number != right_number:
            return -1 if left_number < right_number else 1
    if left_suffix is None or right_suffix is None:
        if left_suffix is None and right_suffix is None:
            return 0
        return -1 if left_suffix is not None else 1
    left_last = left.rsplit(".", 1)[-1]
    right_last = right.rsplit(".", 1)[-1]
    if left_last.isdigit() and right_last.isdigit():
        return (int(left_last) > int(right_last)) - (int(left_last) < int(right_last))
    return (left > right) - (left < right)


class DevBaseTest(unittest.TestCase):
    def test_upstream_dev_version_bumps_patch_and_keeps_counter(self):
        self.assertEqual(fv.dev_base("2.9.0-dev.4"), "2.9.1-dev.4")
        self.assertEqual(fv.dev_base("3.0.0-dev.1"), "3.0.1-dev.1")
        self.assertEqual(fv.dev_base("2.4.0-dev.8"), "2.4.1-dev.8")

    def test_unreadable_upstream_version_fails(self):
        for bad in ("", "2.9.0", "2.9.0-dev", "2.9.0-dev.x", "v2.9.0-dev.4", "garbage"):
            with self.subTest(version=bad):
                with self.assertRaises(fv.VersionError):
                    fv.dev_base(bad)

    def test_cli_rejects_unreadable_upstream_version(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "dev-base", "--upstream-version", "2.9.0"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("not an X.Y.Z-dev.N version", result.stderr)


class NextDevVersionTest(unittest.TestCase):
    def test_first_dev_prerelease_for_an_upstream_move(self):
        self.assertEqual(
            fv.next_dev_version("2.9.0-dev.4", published=["2.4.0-dev.8"], upstream_changed=True),
            "2.9.1-dev.4",
        )

    def test_fork_only_change_raises_the_third_number_and_keeps_the_counter(self):
        self.assertEqual(
            fv.next_dev_version(
                "2.9.0-dev.6",
                published=["2.4.0-dev.8", "2.9.1-dev.6"],
                last_version="2.9.1-dev.6",
                upstream_changed=False,
                last_upstream_version="2.9.0-dev.6",
            ),
            "2.9.2-dev.6",
        )
        self.assertEqual(
            fv.next_dev_version(
                "2.9.0-dev.6",
                published=["2.9.1-dev.6", "2.9.2-dev.6"],
                last_version="2.9.2-dev.6",
                upstream_changed=False,
                last_upstream_version="2.9.0-dev.6",
            ),
            "2.9.3-dev.6",
        )

    def test_new_upstream_dev_tag_after_the_last_release_moves_only_the_counter(self):
        # The fork is at 2.9.1-dev.6 for the v2.9.0-dev.6 tag. The next
        # released tag v2.9.0-dev.7 derives 2.9.1-dev.7, not a fork-only raise.
        self.assertEqual(
            fv.next_dev_version(
                "2.9.0-dev.7",
                published=["2.9.1-dev.4", "2.9.1-dev.6"],
                last_version="2.9.1-dev.6",
                upstream_changed=True,
                last_upstream_version="2.9.0-dev.6",
            ),
            "2.9.1-dev.7",
        )

    def test_upstream_move_past_a_fork_only_release_keeps_the_raised_third_number(self):
        # 2.9.2-dev.6 was published for a fork-only change; upstream's dev.7
        # derives 2.9.1-dev.7, which sorts behind it under Morphe Manager, so
        # the raised third number is kept and only the counter moves.
        self.assertEqual(
            fv.next_dev_version(
                "2.9.0-dev.7",
                published=["2.9.1-dev.4", "2.9.1-dev.6", "2.9.2-dev.6"],
                last_version="2.9.2-dev.6",
                upstream_changed=True,
                last_upstream_version="2.9.0-dev.6",
            ),
            "2.9.2-dev.7",
        )

    def test_upstream_move_to_a_new_minor_raises_the_third_number(self):
        # Upstream's 2.9.1-dev.1 derives 2.9.2-dev.1, which is still behind the
        # published 2.9.2-dev.7, so the third number is raised to 2.9.3-dev.1.
        self.assertEqual(
            fv.next_dev_version(
                "2.9.1-dev.1",
                published=["2.9.2-dev.6", "2.9.2-dev.7"],
                last_version="2.9.2-dev.7",
                upstream_changed=True,
                last_upstream_version="2.9.0-dev.7",
            ),
            "2.9.3-dev.1",
        )

    def test_existing_tag_raises_the_third_number(self):
        # A tag can exist without a release; the candidate must move past it.
        self.assertEqual(
            fv.next_dev_version(
                "2.9.0-dev.6",
                published=["2.9.1-dev.4", "2.9.1-dev.6", "2.9.2-dev.6"],
                last_version="2.9.1-dev.6",
                upstream_changed=True,
                last_upstream_version="2.9.0-dev.4",
            ),
            "2.9.3-dev.6",
        )

    def test_upstream_older_than_last_synced_fails(self):
        with self.assertRaises(fv.VersionError):
            fv.next_dev_version(
                "2.9.0-dev.5",
                published=["2.9.1-dev.6"],
                last_version="2.9.1-dev.6",
                upstream_changed=True,
                last_upstream_version="2.9.0-dev.6",
            )

    def test_version_behind_the_last_published_one_fails(self):
        with self.assertRaises(fv.VersionError):
            fv.next_dev_version(
                "2.8.0-dev.2",
                published=["2.9.1-dev.4"],
                last_version="2.9.1-dev.4",
                upstream_changed=True,
            )

    def test_sync_state_ahead_of_published_releases_is_respected(self):
        # A sync commit whose release never published still recorded its version,
        # so the next run must not reuse it.
        self.assertEqual(
            fv.next_dev_version(
                "2.9.0-dev.4",
                published=["2.9.1-dev.4"],
                last_version="2.9.1-dev.5",
                upstream_changed=False,
                last_upstream_version="2.9.0-dev.4",
            ),
            "2.9.2-dev.4",
        )

    def test_published_release_without_sync_state_is_skipped(self):
        self.assertEqual(
            fv.next_dev_version(
                "2.9.0-dev.4",
                published=["2.9.1-dev.4"],
                last_version=None,
                upstream_changed=True,
            ),
            "2.9.2-dev.4",
        )

    def test_requested_sequence_is_monotonic_for_morphe_manager(self):
        steps = [
            ("2.9.0-dev.4", None, True, "2.9.1-dev.4"),
            ("2.9.0-dev.6", "2.9.0-dev.4", True, "2.9.1-dev.6"),
            ("2.9.0-dev.6", "2.9.0-dev.6", False, "2.9.2-dev.6"),
            ("2.9.0-dev.7", "2.9.0-dev.6", True, "2.9.2-dev.7"),
            ("2.9.1-dev.1", "2.9.0-dev.7", True, "2.9.3-dev.1"),
            ("3.0.0-dev.2", "2.9.1-dev.1", True, "3.0.1-dev.2"),
            ("3.2.0-dev.1", "3.0.0-dev.2", True, "3.2.1-dev.1"),
        ]
        published: list[str] = []
        last_version = None
        previous = None
        for upstream, last_upstream, upstream_changed, expected in steps:
            with self.subTest(upstream=upstream, fork_only=not upstream_changed):
                version = fv.next_dev_version(
                    upstream,
                    published=published,
                    last_version=last_version,
                    upstream_changed=upstream_changed,
                    last_upstream_version=last_upstream,
                )
                self.assertEqual(version, expected)
                if previous is not None:
                    self.assertLess(manager_compare(previous, version), 0)
                    self.assertLess(fv.compare_dev(previous, version), 0)
                published.append(version)
                last_version = version
                previous = version

    def test_cli_reads_published_versions_from_stdin(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "dev",
                "--upstream-version",
                "2.9.0-dev.6",
                "--published-file",
                "-",
                "--last-version",
                "2.9.1-dev.6",
                "--last-upstream-version",
                "2.9.0-dev.6",
                "--fork-only",
            ],
            input="v2.4.0-dev.8\nv2.9.1-dev.4\nv2.9.1-dev.6\n",
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "2.9.2-dev.6")

    def test_cli_fails_without_publishing_a_regression(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "dev",
                "--upstream-version",
                "2.8.0-dev.2",
                "--published",
                "2.9.1-dev.4",
                "--upstream-changed",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("sorts behind the last published", result.stderr)

    def test_cli_fails_when_upstream_is_older_than_last_synced(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "dev",
                "--upstream-version",
                "2.9.0-dev.5",
                "--published",
                "2.9.1-dev.6",
                "--last-version",
                "2.9.1-dev.6",
                "--last-upstream-version",
                "2.9.0-dev.6",
                "--upstream-changed",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("older than the last synced upstream dev", result.stderr)


class DevOrderingTest(unittest.TestCase):
    def test_fork_versions_sort_monotonically_for_morphe_manager(self):
        chain = [
            "2.4.0-dev.8",
            "2.9.1-dev.4",
            "2.9.1-dev.6",
            "2.9.2-dev.6",
            "2.9.2-dev.7",
            "2.9.3-dev.1",
            "3.0.1-dev.2",
            "3.2.1-dev.1",
        ]
        for older, newer in zip(chain, chain[1:]):
            with self.subTest(older=older, newer=newer):
                self.assertLess(manager_compare(older, newer), 0)
                self.assertLess(fv.compare_dev(older, newer), 0)

    def test_manager_ordering_rejects_a_second_dot_component(self):
        # The reason fork-only releases raise the third number instead of adding
        # a component: the manager reads only the last number, so 2.9.1-dev.4.1
        # sorts *below* 2.9.1-dev.4 and would be treated as older than it.
        self.assertLess(manager_compare("2.9.1-dev.4.1", "2.9.1-dev.4"), 0)
        self.assertGreater(manager_compare("2.9.1-dev.4", "2.9.1-dev.4.1"), 0)

    def test_prereleases_sort_below_the_stable_release_they_follow(self):
        self.assertLess(manager_compare("2.9.1-dev.4", "2.9.1"), 0)

    def test_predecessor_of_a_dev_version(self):
        self.assertEqual(fv.dev_predecessor("2.9.1-dev.4"), "2.9.1-dev.3")
        self.assertEqual(fv.dev_predecessor("2.9.1-dev.1"), "2.9.1-dev.0")
        with self.assertRaises(fv.VersionError):
            fv.dev_predecessor("2.9.1-dev.0")


class NextStableVersionTest(unittest.TestCase):
    def test_stable_version_is_one_patch_above_upstream(self):
        self.assertEqual(fv.next_stable_version("3.0.0"), "3.0.1")
        self.assertEqual(fv.next_stable_version("2.8.0", published=["2.8.0"]), "2.8.1")

    def test_fork_stable_releases_raise_the_floor(self):
        # The fork is at 2.8.2 while upstream's newest stable tag is 2.8.0.
        self.assertEqual(
            fv.next_stable_version("2.8.0", published=["2.8.1", "2.8.2"]),
            "2.8.3",
        )

    def test_published_version_is_never_reused(self):
        self.assertEqual(
            fv.next_stable_version("2.8.0", published=["2.8.3"]),
            "2.8.4",
        )

    def test_cli_stable_version(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "stable",
                "--upstream-version",
                "2.8.0",
                "--published",
                "2.8.1",
                "--published",
                "2.8.2",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "2.8.3")


if __name__ == "__main__":
    unittest.main()
