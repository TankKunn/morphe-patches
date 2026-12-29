#!/usr/bin/env python3
"""Deterministic channel versions for the fork's upstream syncs.

The dev channel used to take its version from semantic-release, which derived it
from commit types. Every sync commit and every fork feature commit therefore
ticked the prerelease counter even when upstream had not moved, so several dev
prereleases were published from one unchanged upstream version (2.4.0-dev.6,
-dev.7 and -dev.8 all came from upstream 2.9.0-dev.4).

The dev channel now derives its version from upstream's dev version instead:

    normal sync (upstream X.Y.Z-dev.N)  ->  fork X.Y.(Z+1)-dev.N

The patch is bumped past upstream's own dev version so a fork prerelease always
sorts above the upstream prerelease it was built from, and N is always
upstream's N, so the version says which upstream build it carries. A change
that comes only from the fork (upstream's commit and version unchanged) adds one
to the fork's third number and keeps N: 2.9.0-dev.6 -> 2.9.1-dev.6 -> fork-only
2.9.2-dev.6.

A raised third number is kept for later builds on the same X.Y line. When the
derived version is not newer than the last published prerelease, or its tag
already exists, the third number is raised again until it is newer and unused
(for example 2.9.0-dev.7 -> 2.9.2-dev.7, then 2.9.1-dev.1 -> 2.9.3-dev.1). An
unreadable upstream version, or an upstream version older than the last synced
one, is an error: the sync publishes nothing and opens a failure issue.

Why not append another component for fork-only releases (X.Y.Z-dev.N.M)? Morphe
Manager compares versions with app.morphe.patcher.patch.compareVersions, which
compares the leading numbers (including the third) and then only the *last*
dot-separated number of the whole string. That makes 2.9.1-dev.4.1 sort *below*
2.9.1-dev.4, so the manager would treat a fork-only prerelease as older than the
release it follows. Raising the third number keeps the manager's ordering
correct.

The stable channel rule is the same shape without a prerelease suffix: the next
stable version is one patch above the highest of upstream's stable version and
the fork's own stable releases.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass

DEV_VERSION = re.compile(r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)-dev\.(?P<counter>\d+)$")
STABLE_VERSION = re.compile(r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$")


class VersionError(ValueError):
    """A version that cannot be derived safely."""


@dataclass(frozen=True)
class DevVersion:
    major: int
    minor: int
    patch: int
    counter: int

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}-dev.{self.counter}"

    @property
    def key(self) -> tuple[int, int, int, int]:
        return (self.major, self.minor, self.patch, self.counter)

    def bumped_patch(self) -> "DevVersion":
        return DevVersion(self.major, self.minor, self.patch + 1, self.counter)

    def raised_third(self) -> "DevVersion":
        return DevVersion(self.major, self.minor, self.patch + 1, self.counter)

    def next_counter(self) -> "DevVersion":
        return DevVersion(self.major, self.minor, self.patch, self.counter + 1)

    def previous_counter(self) -> "DevVersion":
        if self.counter < 1:
            raise VersionError(f"{self} has no earlier prerelease to derive a baseline from")
        return DevVersion(self.major, self.minor, self.patch, self.counter - 1)


def parse_dev(version: str) -> DevVersion:
    """Parse an X.Y.Z-dev.N version, rejecting anything else."""
    match = DEV_VERSION.match((version or "").strip())
    if not match:
        raise VersionError(f"not an X.Y.Z-dev.N version: {version!r}")
    return DevVersion(
        int(match["major"]),
        int(match["minor"]),
        int(match["patch"]),
        int(match["counter"]),
    )


def parse_stable(version: str) -> tuple[int, int, int]:
    """Parse an X.Y.Z version, rejecting anything else."""
    match = STABLE_VERSION.match((version or "").strip())
    if not match:
        raise VersionError(f"not an X.Y.Z version: {version!r}")
    return int(match["major"]), int(match["minor"]), int(match["patch"])


def compare_dev(left: str, right: str) -> int:
    """Order two dev versions the way the fork publishes them."""
    left_version = parse_dev(left)
    right_version = parse_dev(right)
    if left_version.key == right_version.key:
        return 0
    return -1 if left_version.key < right_version.key else 1


def dev_base(upstream_version: str) -> str:
    """The fork version that carries upstream's dev version X.Y.Z-dev.N."""
    return str(parse_dev(upstream_version).bumped_patch())


def dev_predecessor(version: str) -> str:
    """The dev version just before ``version`` on the same line."""
    return str(parse_dev(version).previous_counter())


def _highest_dev(versions: list[str]) -> DevVersion | None:
    parsed = [parse_dev(version) for version in versions if version]
    if not parsed:
        return None
    return max(parsed, key=lambda version: version.key)


def next_dev_version(
    upstream_version: str,
    published: tuple[str, ...] | list[str] = (),
    last_version: str | None = None,
    upstream_changed: bool = True,
    last_upstream_version: str | None = None,
) -> str:
    """Return the dev version for the next prerelease.

    ``upstream_version`` is upstream's own dev version, ``published`` the dev
    prereleases or tags that already exist, and ``last_version`` the version
    recorded by the previous sync (it can be ahead of ``published`` when a
    release failed after its sync commit landed). ``upstream_changed`` says
    whether upstream's dev commit or version moved since that sync.
    ``last_upstream_version`` is the upstream version recorded by that sync; an
    upstream version older than it is an error instead of a silent rollback.

    A normal sync derives X.Y.(Z+1)-dev.N. A fork-only change derives
    X.Y.(Z+2)-dev.N. In both cases the third number is raised until the result
    is newer than every known prerelease and its version/tag is unused.
    """
    upstream = parse_dev(upstream_version)
    if last_upstream_version:
        previous_upstream = parse_dev(last_upstream_version)
        if upstream.key < previous_upstream.key:
            raise VersionError(
                f"upstream dev {upstream} is older than the last synced upstream dev "
                f"{previous_upstream}; refusing to publish"
            )

    published_set = {str(parse_dev(version)) for version in published if version}
    known = list(published_set)
    if last_version:
        known.append(str(parse_dev(last_version)))
    last = _highest_dev(known)

    third = upstream.patch + (1 if upstream_changed else 2)
    candidate = DevVersion(upstream.major, upstream.minor, third, upstream.counter)
    while True:
        if last is not None and (candidate.major, candidate.minor) < (last.major, last.minor):
            raise VersionError(
                f"upstream dev {upstream_version} derives {candidate}, "
                f"which sorts behind the last published dev prerelease {last}"
            )
        if str(candidate) not in published_set and (last is None or candidate.key > last.key):
            return str(candidate)
        candidate = candidate.raised_third()


def next_stable_version(
    upstream_version: str,
    published: tuple[str, ...] | list[str] = (),
    last_version: str | None = None,
) -> str:
    """Return the stable version for the next stable release."""
    known = [parse_stable(version) for version in published if version]
    if last_version:
        known.append(parse_stable(last_version))
    floor = max([parse_stable(upstream_version)] + known)
    taken = {str(version) for version in known}
    candidate = (floor[0], floor[1], floor[2] + 1)
    while ".".join(map(str, candidate)) in taken:
        candidate = (candidate[0], candidate[1], candidate[2] + 1)
    return ".".join(map(str, candidate))


def read_versions(path: str) -> list[str]:
    """Read newline-separated versions from a file, or from stdin for ``-``."""
    if path == "-":
        text = sys.stdin.read()
    else:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    return [line.strip().lstrip("v") for line in text.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    subparsers = parser.add_subparsers(dest="command", required=True)

    dev_parser = subparsers.add_parser("dev", help="Print the next dev prerelease version")
    dev_parser.add_argument("--upstream-version", required=True)
    dev_parser.add_argument("--published", action="append", default=[])
    dev_parser.add_argument("--published-file", help="Newline-separated versions, or - for stdin")
    dev_parser.add_argument("--last-version", default="")
    dev_parser.add_argument("--last-upstream-version", default="")
    dev_reason = dev_parser.add_mutually_exclusive_group(required=True)
    dev_reason.add_argument("--upstream-changed", dest="upstream_changed", action="store_true")
    dev_reason.add_argument("--fork-only", dest="upstream_changed", action="store_false")

    base_parser = subparsers.add_parser("dev-base", help="Print the fork version of an upstream dev version")
    base_parser.add_argument("--upstream-version", required=True)

    predecessor_parser = subparsers.add_parser(
        "dev-predecessor", help="Print the dev version before the given one"
    )
    predecessor_parser.add_argument("version")

    stable_parser = subparsers.add_parser("stable", help="Print the next stable version")
    stable_parser.add_argument("--upstream-version", required=True)
    stable_parser.add_argument("--published", action="append", default=[])
    stable_parser.add_argument("--published-file", help="Newline-separated versions, or - for stdin")
    stable_parser.add_argument("--last-version", default="")

    args = parser.parse_args(argv)
    try:
        if args.command == "dev":
            published = list(args.published)
            if args.published_file:
                published += read_versions(args.published_file)
            print(
                next_dev_version(
                    args.upstream_version,
                    published,
                    args.last_version or None,
                    args.upstream_changed,
                    args.last_upstream_version or None,
                )
            )
        elif args.command == "dev-base":
            print(dev_base(args.upstream_version))
        elif args.command == "dev-predecessor":
            print(dev_predecessor(args.version))
        else:
            published = list(args.published)
            if args.published_file:
                published += read_versions(args.published_file)
            print(
                next_stable_version(
                    args.upstream_version,
                    published,
                    args.last_version or None,
                )
            )
    except VersionError as error:
        print(f"fork_version: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"fork_version: cannot read published versions: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
