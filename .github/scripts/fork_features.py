#!/usr/bin/env python3
"""Shared definition of the fork-only YouTube features carried through syncs.

Both the stable and dev upstream sync workflows read this module: it lists every
file the overlay writes or edits, hashes them so an unchanged upstream is
recognised as such, and holds the invariants the sync validators enforce. A
change to either feature belongs here, so the workflows and validators never
drift apart again.
"""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

# --- Paths written whole by the overlay (upstream never has them). ---
MAGNIFIER_RECON = "extensions/youtube/src/main/java/app/morphe/extension/youtube/videoplayer/MagnifierRecon.java"
MAGNIFIER_PATCH = "patches/src/main/kotlin/app/morphe/patches/youtube/layout/player/buttons/MagnifierReconPatch.kt"
MAGNIFIER_DRAWABLE = "patches/src/main/resources/videomagnifier/drawable/morphe_video_magnifier.xml"
AMBIENT_POLICY = "extensions/youtube/src/main/java/app/morphe/extension/youtube/ambientlight/AmbientFullscreenPolicy.java"
AMBIENT_GATE = "extensions/youtube/src/main/java/app/morphe/extension/youtube/ambientlight/FullscreenAmbientGate.java"
AMBIENT_GATE_TEST = (
    "extensions/youtube/src/test/java/app/morphe/extension/youtube/ambientlight/FullscreenAmbientPolicyTest.java"
)
FORK_ONLY_FILES = (
    MAGNIFIER_RECON,
    MAGNIFIER_PATCH,
    MAGNIFIER_DRAWABLE,
    AMBIENT_POLICY,
    AMBIENT_GATE,
    AMBIENT_GATE_TEST,
)

# --- Upstream-owned files the overlay edits in place with anchored changes. ---
SETTINGS = "extensions/youtube/src/main/java/app/morphe/extension/youtube/settings/Settings.java"
STRINGS = "patches/src/main/resources/addresources/values/youtube/strings.xml"
AMBIENT_POLICY_UPSTREAM = (
    "extensions/youtube/src/main/java/app/morphe/extension/youtube/ambientlight/AmbientLightPolicy.java"
)
AMBIENT_CONTROLLER = (
    "extensions/youtube/src/main/java/app/morphe/extension/youtube/ambientlight/AmbientLightController.java"
)
PAGE_AMBIENT_COLORS = (
    "extensions/youtube/src/main/java/app/morphe/extension/youtube/ambientlight/PageAmbientColors.java"
)
AMBIENT_PATCH_JAVA = (
    "extensions/youtube/src/main/java/app/morphe/extension/youtube/patches/AmbientModePatch.java"
)
PLAYER_TYPE_HOOK = "extensions/youtube/src/main/java/app/morphe/extension/youtube/patches/PlayerTypeHookPatch.java"
AMBIENT_PATCH_KT = "patches/src/main/kotlin/app/morphe/patches/youtube/layout/hide/ambientmode/AmbientModePatch.kt"
AMBIENT_FINGERPRINTS = (
    "patches/src/main/kotlin/app/morphe/patches/youtube/layout/hide/ambientmode/Fingerprints.kt"
)
UPSTREAM_OWNED_FILES = (
    SETTINGS,
    STRINGS,
    AMBIENT_POLICY_UPSTREAM,
    AMBIENT_CONTROLLER,
    PAGE_AMBIENT_COLORS,
    AMBIENT_PATCH_JAVA,
    PLAYER_TYPE_HOOK,
    AMBIENT_PATCH_KT,
    AMBIENT_FINGERPRINTS,
)

FEATURE_FILES = FORK_ONLY_FILES + UPSTREAM_OWNED_FILES

# --- Feature sources that never reach the published bundle: the extension unit
# test only runs in CI, so editing it cannot change a single byte of the .mpp. ---
UNBUILT_FEATURE_FILES = (AMBIENT_GATE_TEST,)

# Every file whose bytes are compiled or copied into the published .mpp: the
# extension and patch sources the overlay writes, and the upstream-owned files
# it edits in place. Only these are hashed, so the source hash answers exactly
# one question - would a release built from this tree differ from the last one?
# Automation is deliberately absent: the overlay scripts produce the bytes of
# these files, so a script edit that leaves them untouched (a workflow change, a
# comment, a new validation) does not change what a release builds and must not
# publish one. Hash inputs that the build never reads made every CI-only commit
# on main mint a fresh stable version.
PUBLISHED_FILES = tuple(
    path for path in FEATURE_FILES if path not in UNBUILT_FEATURE_FILES
)

# --- Automation that carries the features through a sync. Unhashed for the
# reason above, but still needed to apply the overlay, so upstream_sync.yml
# checks every one of them out from the workflow's own ref; the test suite keeps
# that list and this one in step. ---
OVERLAY_FILES = (
    ".github/scripts/fork_features.py",
    ".github/scripts/fork_version.py",
    ".github/scripts/apply_magnifier_overlay.py",
    ".github/scripts/validate_sync_tree.py",
    ".github/scripts/verify_magnifier_bundle.py",
    ".github/workflows/stable_sync.yml",
    ".github/workflows/upstream_sync.yml",
)

# --- Feature identifiers shared by the overlay, the validators and the bundle check. ---
MAGNIFIER_PATCH_NAME = "Video magnifier"
MAGNIFIER_SETTING_KEY = "morphe_magnifier_enabled"
MAGNIFIER_SETTING_NAMES = (
    "MAGNIFIER_ENABLED",
    "MAGNIFIER_BORDER_THICKNESS",
    "MAGNIFIER_BORDER_OPACITY",
    "MAGNIFIER_BORDER_COLOR",
)
MAGNIFIER_STRINGS = ("morphe_magnifier_enabled_title", "morphe_magnifier_enabled_summary")

AMBIENT_PATCH_NAME = "Ambient mode"
AMBIENT_SETTING_NAME = "ENHANCED_AMBIENT_MODE_USE_YOUTUBE_AMBIENT_IN_FULLSCREEN"
AMBIENT_SETTING_KEY = "morphe_enhanced_ambient_mode_use_youtube_ambient_in_fullscreen"
AMBIENT_SETTING_STRINGS = (f"{AMBIENT_SETTING_KEY}_title", f"{AMBIENT_SETTING_KEY}_summary")
AMBIENT_EXTENSION_CLASS = "Lapp/morphe/extension/youtube/ambientlight/FullscreenAmbientGate;"
AMBIENT_POLICY_CLASS = "Lapp/morphe/extension/youtube/ambientlight/AmbientFullscreenPolicy;"
AMBIENT_PATCH_TOKENS = (
    "isYoutubeAmbientFeatureFlagEnabled",
    "isYoutubeAmbientRendererEnabled",
    "shouldSkipYoutubeAmbientStart",
    "onYoutubeAmbientRendererStop",
    "patch_ambientStart",
    "patch_ambientStop",
)
AMBIENT_FINGERPRINT_NAMES = (
    "CinematicAmbientViewStateFingerprint",
    "AmbientRendererStopFingerprint",
    "AmbientRendererStartFingerprint",
)
AMBIENT_DIAGNOSTIC_FINGERPRINT_NAMES = (
    "StatusBarPositionDataFingerprint",
    "AmbientRendererMapperFingerprint",
    "AmbientFrameSinkFingerprint",
)

# Counted occurrences that must hold in every synced tree and every bundle source.
# A missing or duplicated injection of either feature fails the sync here.
FEATURE_INVARIANTS: dict[str, tuple[tuple[str, int], ...]] = {
    # Magnifier.
    MAGNIFIER_RECON: (
        ("public final class MagnifierRecon", 1),
        ("public static void onPlayerControlsInitialized(View controlsView)", 1),
        ("public static void onVideoIdChanged(String videoId)", 1),
        ("Settings.MAGNIFIER_ENABLED.get()", 6),
        ("debug.morphe.magnifier", 0),
    ),
    MAGNIFIER_PATCH: (
        (f'name = "{MAGNIFIER_PATCH_NAME}"', 1),
        (f'SwitchPreference("{MAGNIFIER_SETTING_KEY}"', 1),
        ('copyResources(\n                    "videomagnifier",', 1),
        ("MAGNIFIER_RECON_CLASS", 5),
    ),
    MAGNIFIER_DRAWABLE: (
        ("<vector", 1),
    ),
    # Fullscreen Ambient mode handover.
    SETTINGS: (
        ("ENHANCED_AMBIENT_MODE_USE_YOUTUBE_AMBIENT_IN_FULLSCREEN =", 1),
        (f'"{AMBIENT_SETTING_KEY}"', 1),
        (f'"{MAGNIFIER_SETTING_KEY}"', 1),
        *((f" {name} =", 1) for name in MAGNIFIER_SETTING_NAMES),
    ),
    STRINGS: (
        *((f'name="{name}"', 1) for name in MAGNIFIER_STRINGS),
        *((f'name="{name}"', 1) for name in AMBIENT_SETTING_STRINGS),
    ),
    AMBIENT_POLICY: (
        ("static boolean allowsYoutubeAmbient(", 1),
        ("static boolean allowsYoutubeAmbientInFullscreen(", 1),
        ("static boolean usesDefaultFullscreenBackground(", 1),
        ("static boolean usesYoutubeAmbientInFullscreen(", 1),
        ("static boolean allowsYoutubeAmbientFeatureFlag(", 1),
    ),
    # Upstream owns this file; the fork's policy must stay out of it.
    AMBIENT_POLICY_UPSTREAM: (
        ("allowsYoutubeAmbient(", 0),
        ("allowsYoutubeAmbientInFullscreen(", 0),
        ("usesDefaultFullscreenBackground(", 0),
        ("usesYoutubeAmbientInFullscreen(", 0),
        ("allowsYoutubeAmbientFeatureFlag(", 0),
    ),
    AMBIENT_CONTROLLER: (
        ("FullscreenAmbientGate.replacesAmbientMode(ENABLED)", 1),
        ("FullscreenAmbientGate.allowsEnhancedAmbient(ENABLED, allowedHere, type)", 1),
        ("private static volatile boolean active;", 1),
        ("if (!active || BATTERY_SAVING == BatterySaving.OFF || size <= 0", 1),
        ("if (!active || BATTERY_SAVING == BatterySaving.OFF) return;", 3),
        ("if (BATTERY_SAVING == BatterySaving.OFF) return;", 0),
        ("final boolean on = allowedHere && AmbientModePatch.isAmbientModeAllowed();", 0),
    ),
    PAGE_AMBIENT_COLORS: (
        ("!FullscreenAmbientGate.isEnhancedAmbientEnabled()", 1),
        ("AmbientLightController.replacesAmbientMode()", 0),
    ),
    AMBIENT_PATCH_JAVA: (
        ("FullscreenAmbientGate.onAmbientModeAllowedChanged(", 1),
        ("FullscreenAmbientGate.allowsYoutubeAmbient()", 1),
        (".usesDefaultFullscreenBackground()) {", 1),
        ("getYoutubeAmbientDisable", 0),
        ("YoutubeAmbientDisable", 0),
        ("import app.morphe.extension.youtube.ambientlight.FullscreenAmbientGate;", 0),
    ),
    PLAYER_TYPE_HOOK: (
        ("FullscreenAmbientGate.onPlayerTypeChanged(", 1),
        ("final PlayerType beforeType = PlayerType.getCurrent();", 1),
        ("beforeType, afterType);", 1),
    ),
    AMBIENT_GATE: (
        ("public enum YoutubeAmbientDisable {", 0),
        ("static YoutubeAmbientDisable youtubeAmbientDisable()", 1),
        ("FORK_OVERLAY_SETTINGS_BEGIN", 1),
        ("FORK_OVERLAY_SETTINGS_END", 1),
        ("static boolean replacesAmbientMode(", 1),
        ("static boolean allowsEnhancedAmbient(", 1),
        ("static boolean isEnhancedAmbientEnabled()", 1),
        ("public static boolean allowsYoutubeAmbient()", 1),
        ("public static boolean usesDefaultFullscreenBackground()", 1),
        ("public static boolean isYoutubeAmbientFeatureFlagEnabled(", 1),
        ("public static boolean isYoutubeAmbientRendererEnabled(", 1),
        ("public static void onPlayerTypeChanged(", 1),
        ("public static boolean shouldSkipYoutubeAmbientStart(", 1),
        ("public static void onYoutubeAmbientRendererStop(", 1),
        ("public static void onAmbientModeAllowedChanged(String source)", 1),
        ('BRIDGE_START = "patch_ambientStart"', 1),
        ('BRIDGE_STOP = "patch_ambientStop"', 1),
    ),
    AMBIENT_PATCH_KT: (
        (f'"{AMBIENT_SETTING_KEY}"', 1),
        (f'SwitchPreference("{AMBIENT_SETTING_KEY}"', 1),
        ("private const val EXTENSION_IS_AMBIENT_MODE_FEATURE_FLAG_ENABLED =", 1),
        ("private const val EXTENSION_IS_AMBIENT_MODE_RENDERER_ENABLED =", 1),
        (f'"{AMBIENT_EXTENSION_CLASS}->isYoutubeAmbientFeatureFlagEnabled(Z)Z"', 1),
        (f'"{AMBIENT_EXTENSION_CLASS}->isYoutubeAmbientRendererEnabled(Z)Z"', 1),
        ("invoke-static { v$register }, $EXTENSION_IS_AMBIENT_MODE_FEATURE_FLAG_ENABLED", 1),
        ("invoke-static { v0 }, $EXTENSION_IS_AMBIENT_MODE_RENDERER_ENABLED", 1),
        ("invoke-static { v$register }, $EXTENSION_IS_AMBIENT_MODE_ENABLED", 0),
        ("invoke-static { v0 }, $EXTENSION_IS_AMBIENT_MODE_ENABLED", 0),
        ("shouldSkipYoutubeAmbientStart(Ljava/lang/Object;)Z", 1),
        ("onYoutubeAmbientRendererStop(Ljava/lang/Object;)V", 1),
        ("CinematicAmbientViewStateFingerprint.matchOrNull()", 1),
        ("AmbientRendererStopFingerprint.matchOrNull()", 1),
        ("AmbientRendererStartFingerprint.matchOrNull()", 1),
        ("if (ambientRendererStop != null && ambientRendererStart != null) {", 1),
        ('name = "patch_ambientStart"', 1),
        ('name = "patch_ambientStop"', 1),
        ("$ambientStartMethodName()V", 1),
        ("$ambientStopMethodName()V", 1),
    ),
    AMBIENT_FINGERPRINTS: (
        *((f"internal object {name} : Fingerprint(", 1) for name in AMBIENT_FINGERPRINT_NAMES),
        *((name, 0) for name in AMBIENT_DIAGNOSTIC_FINGERPRINT_NAMES),
        ("Temporary fullscreen-handoff", 0),
    ),
    AMBIENT_GATE_TEST: (
        ("AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(", 11),
        ("AmbientFullscreenPolicy.allowsYoutubeAmbientFeatureFlag(", 6),
    ),
}


def check_feature_invariants(root: Path = Path(".")) -> list[str]:
    """Return one message per missing, duplicated or forbidden feature marker."""
    errors: list[str] = []
    for relative, requirements in FEATURE_INVARIANTS.items():
        path = root / relative
        if not path.is_file():
            errors.append(f"Fork feature file missing: {relative}")
            continue
        text = path.read_text(encoding="utf-8")
        for needle, expected in requirements:
            actual = text.count(needle)
            if actual != expected:
                errors.append(
                    f"Fork feature overlay wrong in {relative}: "
                    f"expected {expected} of {needle!r}, found {actual}"
                )
    return errors


def read_file_bytes(ref: str | None, path: str) -> bytes:
    """Read a tracked file from a git ref, or from the index when ref is None."""
    source = f"{ref}:{path}" if ref else f":{path}"
    result = subprocess.run(["git", "show", source], capture_output=True)
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(f"Cannot read {source} from git: {detail}")
    return result.stdout


def read_file(ref: str | None, path: str) -> str:
    return read_file_bytes(ref, path).decode("utf-8")


def source_hash(ref: str | None) -> str:
    """Hash the fork feature sources that ship in the built bundle.

    Only PUBLISHED_FILES are read: automation and the extension unit test change
    how the tree is produced or checked, never what the .mpp contains, so they
    must not make the sync publish a release on their own. Paths are hashed with
    their content so a rename or reorder is also a change. ``ref=None`` reads the
    index, which is the tree about to be committed.
    """
    digest = hashlib.sha256()
    for path in PUBLISHED_FILES:
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(read_file_bytes(ref, path))
        digest.update(b"\0")
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Fork feature source of truth for upstream syncs.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    hash_parser = subparsers.add_parser("source-hash", help="Print the fork feature source hash")
    hash_parser.add_argument("--ref", help="Git ref to hash (for example origin/main); omit for the index")
    subparsers.add_parser("list-files", help="Print every file covered by the source hash")
    check_parser = subparsers.add_parser("check", help="Check the feature invariants of a tree")
    check_parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()
    if args.command == "source-hash":
        print(source_hash(args.ref))
        return 0
    if args.command == "list-files":
        for path in PUBLISHED_FILES:
            print(path)
        return 0
    errors = check_feature_invariants(args.root)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("Fork feature invariants passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
