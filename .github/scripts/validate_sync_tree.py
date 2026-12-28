#!/usr/bin/env python3
"""Validate normalized tracked text and reject unresolved merge artifacts."""
import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fork_features as ff

TEXT_SUFFIXES = {".yml", ".yaml", ".py", ".md", ".kts", ".kt", ".java", ".xml", ".sh", ".bat"}
MARKERS = (b"+<<<<<<< ", b"+=======", b"+>>>>>>> ")
SCHEDULE_TRIGGER = re.compile(r"(?m)^[ \t]+schedule[ \t]*:")

def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args])

def validate_fork_policies() -> int:
    """Checks for fork-only invariants the upstream syncs must preserve."""
    cleanup = Path(".github/workflows/issue_cleanup.yml")
    if cleanup.exists():
        # The cleanup job only runs when the owner is MorpheApp, so a scheduled
        # trigger on the fork creates skip-only runs. PR #35 removed it and both
        # sync workflows keep the fork copy; fail here if it ever comes back.
        triggers = cleanup.read_text(encoding="utf-8").split("\njobs:", 1)[0]
        if SCHEDULE_TRIGGER.search(triggers):
            print("Fork issue_cleanup.yml must not define a schedule trigger", file=sys.stderr)
            return 1
    settings = Path("settings.gradle.kts")
    if settings.exists():
        text = settings.read_text(encoding="utf-8")
        uses_github_packages = "GitHubPackages" in text or "maven.pkg.github.com" in text
        has_fork_credentials = "MORPHE_GPR_USER" in text and "MORPHE_GPR_KEY" in text
        # apply_magnifier_overlay.py rewrites the credentials when upstream
        # still uses GitHub Packages; a tree that needs it but lacks the
        # fallbacks would fail every CI build on the fork.
        if uses_github_packages and not has_fork_credentials:
            print(
                "settings.gradle.kts uses GitHub Packages without MORPHE_GPR_USER/MORPHE_GPR_KEY fallbacks",
                file=sys.stderr,
            )
            return 1
    settings_java = Path(
        "extensions/youtube/src/main/java/app/morphe/extension/youtube/settings/Settings.java"
    )
    if settings_java.exists():
        # The magnifier overlay injects four MAGNIFIER_* settings into
        # upstream's Settings.java. A bad block boundary once duplicated
        # hundreds of upstream declarations and only failed in the later
        # Gradle compile; catch it during prepare instead.
        names = re.findall(
            r"(?m)^\s*public static final \w+(?:<[^>]+>)?\s+(\w+)\s*=",
            settings_java.read_text(encoding="utf-8"),
        )
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            print(
                "Duplicate Settings.java declarations: " + ", ".join(duplicates),
                file=sys.stderr,
            )
            return 1
    # Both fork features must be present exactly once per anchored injection.
    # apply_magnifier_overlay.py rewrites these files after every upstream sync;
    # a missing or duplicated marker means the overlay lost or doubled a feature.
    errors = ff.check_feature_invariants(Path("."))
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--conflicts-only", action="store_true")
    args = parser.parse_args()
    if git("ls-files", "-u").strip():
        print("Unmerged index paths remain", file=sys.stderr)
        return 1
    changed = git("diff", "--cached", "--diff-filter=U", "--name-only").strip()
    if changed:
        print("Unmerged staged paths remain", file=sys.stderr)
        return 1
    diff = git("diff", "--cached", "--unified=0")
    for line in diff.splitlines():
        if any(line.startswith(marker) for marker in MARKERS):
            print("Conflict marker found in staged changes", file=sys.stderr)
            return 1
    if validate_fork_policies() != 0:
        return 1
    if not args.conflicts_only:
        paths = git("ls-files", "-z").decode().split("\0")
        bad = [p for p in paths if p and Path(p).suffix.lower() in TEXT_SUFFIXES and b"\r" in Path(p).read_bytes()]
        if bad:
            print("CR byte found in tracked text files:\n" + "\n".join(bad), file=sys.stderr)
            return 1
    print("Sync tree validation passed")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
