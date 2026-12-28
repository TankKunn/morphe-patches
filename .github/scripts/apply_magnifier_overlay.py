from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fork_features as ff

SETTINGS_PATH = ff.SETTINGS
STRINGS_PATH = ff.STRINGS
AMBIENT_CONTROLLER_PATH = ff.AMBIENT_CONTROLLER
PAGE_AMBIENT_COLORS_PATH = ff.PAGE_AMBIENT_COLORS
AMBIENT_PATCH_PATH = ff.AMBIENT_PATCH_KT
FINGERPRINTS_PATH = ff.AMBIENT_FINGERPRINTS
AMBIENT_PATCH_JAVA_PATH = ff.AMBIENT_PATCH_JAVA
PLAYER_TYPE_HOOK_PATH = ff.PLAYER_TYPE_HOOK
AMBIENT_GATE_PATH = ff.AMBIENT_GATE

# Fork-only setting: use YouTube's own Ambient mode in fullscreen in place of Enhanced Ambient mode.
AMBIENT_SETTING_NAME = ff.AMBIENT_SETTING_NAME
AMBIENT_SETTING_KEY = ff.AMBIENT_SETTING_KEY
AMBIENT_SETTING_STRINGS = ff.AMBIENT_SETTING_STRINGS


def git_show(ref: str, path: str) -> str:
    return subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def overlay_settings(source: str, destination: Path) -> None:
    old = git_show(source, "extensions/youtube/src/main/java/app/morphe/extension/youtube/settings/Settings.java")
    current = destination.read_text(encoding="utf-8")
    start_marker = "    // Magnifier appearance settings are controlled in the player Style panel."
    end_key = '"morphe_magnifier_border_color"'
    class_marker = "public class Settings extends SharedYouTubeSettings {"
    required = (
        "MAGNIFIER_ENABLED",
        "MAGNIFIER_BORDER_THICKNESS",
        "MAGNIFIER_BORDER_OPACITY",
        "MAGNIFIER_BORDER_COLOR",
    )
    # Anchor the block on the magnifier declarations themselves. The old
    # "// Video" end marker also matches "// Video description (Player)", and
    # after a sync the magnifier block is followed by whatever upstream section
    # comes first ("// Ads"), so a header-based marker can copy hundreds of
    # upstream settings into the block and duplicate them.
    start = old.find(start_marker)
    key = old.find(end_key, start) if start >= 0 else -1
    end = old.find(");", key) if key >= 0 else -1
    if start < 0 or key < 0 or end < 0:
        raise SystemExit("Magnifier settings block markers changed; refusing to overlay.")
    block = old[start:end + len(");")].rstrip()
    declarations = re.findall(
        r"(?m)^\s*public static final \w+(?:<[^>]+>)?\s+(\w+)\s*=", block
    )
    if sorted(declarations) != sorted(required):
        raise SystemExit(
            "Magnifier settings block contains unexpected declarations; refusing to overlay: "
            + ", ".join(declarations)
        )
    if "MAGNIFIER_ENABLED" not in current:
        if class_marker not in current:
            raise SystemExit("Upstream Settings class marker changed; refusing to overlay.")
        current = current.replace(class_marker, class_marker + "\n" + block + "\n\n", 1)
    else:
        for name in required:
            if current.count(f" {name} =") != 1:
                raise SystemExit(
                    f"Expected exactly one {name} declaration; refusing an unsafe overlay."
                )
        if current.count('"morphe_magnifier_enabled"') != 1:
            raise SystemExit("Expected exactly one magnifier preference key.")
    write_text(destination, current)


def unique_line_containing(text: str, needle: str, what: str) -> str:
    lines = {line for line in text.splitlines() if needle in line}
    if len(lines) != 1:
        raise SystemExit(
            f"Expected exactly one distinct source line containing {what}; found {len(lines)}; refusing to overlay."
        )
    return lines.pop()


def replace_line_once(text: str, old: str, new: str, what: str) -> str:
    lines = text.splitlines()
    matches = [index for index, line in enumerate(lines) if line == old]
    if len(matches) != 1:
        raise SystemExit(
            f"Expected exactly one {what} line to replace; found {len(matches)}; refusing to overlay."
        )
    lines[matches[0]] = new
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def replace_lines(text: str, old: str, new: str, expected: int, what: str) -> str:
    count = text.count(old)
    if count != expected:
        raise SystemExit(
            f"Expected {expected} {what} occurrences; found {count}; refusing to overlay."
        )
    return text.replace(old, new)


def slice_between(text: str, start_marker: str, end_marker: str, what: str) -> str:
    start_count = text.count(start_marker)
    if start_count != 1:
        raise SystemExit(
            f"Expected exactly one {what} start marker in the source; found {start_count}; refusing to overlay."
        )
    start = text.find(start_marker)
    end = text.find(end_marker, start + len(start_marker))
    if end < 0:
        raise SystemExit(f"Expected {what} end marker in the source; refusing to overlay.")
    return text[start:end]


def method_block(text: str, signature: str, what: str) -> str:
    lines = text.splitlines()
    starts = [index for index, line in enumerate(lines) if line == signature]
    if len(starts) != 1:
        raise SystemExit(
            f"Expected exactly one {what} method in the source; found {len(starts)}; refusing to overlay."
        )
    for end in range(starts[0] + 1, len(lines)):
        if lines[end] == "    }":
            return "\n".join(lines[starts[0]:end + 1])
    raise SystemExit(f"Unterminated {what} method in the source; refusing to overlay.")


def overlay_ambient_setting(source: str, destination: Path) -> None:
    old = git_show(source, SETTINGS_PATH)
    current = destination.read_text(encoding="utf-8")
    marker = f" {AMBIENT_SETTING_NAME} ="
    declaration = unique_line_containing(old, marker, "the fullscreen Ambient mode setting")
    for required in (f'"{AMBIENT_SETTING_KEY}"', "parent(ENHANCED_AMBIENT_MODE)"):
        if required not in declaration:
            raise SystemExit("Unexpected fullscreen Ambient mode setting declaration; refusing to overlay.")
    if marker in current:
        if current.count(marker) != 1:
            raise SystemExit("Duplicate fullscreen Ambient mode setting; refusing to overlay.")
        return
    anchor = (
        "    public static final EnumSetting<BatterySaving> ENHANCED_AMBIENT_MODE_BATTERY_SAVING = "
        "new EnumSetting<>(\"morphe_enhanced_ambient_mode_battery_saving\", BatterySaving.OFF, true, "
        "parent(ENHANCED_AMBIENT_MODE));"
    )
    if current.count(anchor) != 1:
        raise SystemExit("Ambient mode settings anchor changed; refusing to overlay.")
    write_text(destination, current.replace(anchor, anchor + "\n" + declaration, 1))


def overlay_ambient_gate_settings(destination: Path) -> None:
    """Rewrite the gate's settings mapping for the target tree's Ambient mode settings.

    Stable builds have two disable switches; upstream dev has one setting with
    NEVER/FULLSCREEN/ALWAYS. The fork's gate reads whichever the tree uses.
    """
    current = destination.read_text(encoding="utf-8")
    begin = "    // FORK_OVERLAY_SETTINGS_BEGIN\n"
    end = "    // FORK_OVERLAY_SETTINGS_END\n"
    if current.count(begin) != 1 or current.count(end) != 1:
        raise SystemExit(
            "FullscreenAmbientGate settings markers are missing or duplicated; refusing to overlay."
        )
    settings_text = Path(SETTINGS_PATH).read_text(encoding="utf-8")
    uses_where_enum = "DISABLE_AMBIENT_MODE_WHERE =" in settings_text
    if uses_where_enum:
        body = (
            "    /**\n"
            "     * Maps this build's \"Disable Ambient mode\" setting onto the handoff policy.\n"
            "     */\n"
            "    static YoutubeAmbientDisable youtubeAmbientDisable() {\n"
            "        return switch (Settings.DISABLE_AMBIENT_MODE_WHERE.get()) {\n"
            "            case ALWAYS -> YoutubeAmbientDisable.ALWAYS;\n"
            "            case FULLSCREEN -> YoutubeAmbientDisable.FULLSCREEN;\n"
            "            case NEVER -> YoutubeAmbientDisable.NEVER;\n"
            "        };\n"
            "    }\n"
        )
    else:
        for required in ("DISABLE_AMBIENT_MODE =", "DISABLE_FULLSCREEN_AMBIENT_MODE ="):
            if required not in settings_text:
                raise SystemExit(
                    "Could not identify the target tree's disable Ambient mode settings; "
                    f"missing {required}."
                )
        body = (
            "    /**\n"
            "     * Maps this build's \"Disable Ambient mode\" settings onto the handoff policy. Stable\n"
            "     * builds have two switches; upstream dev has one setting with NEVER/FULLSCREEN/ALWAYS.\n"
            "     */\n"
            "    static YoutubeAmbientDisable youtubeAmbientDisable() {\n"
            "        if (Settings.DISABLE_AMBIENT_MODE.get()) {\n"
            "            return YoutubeAmbientDisable.ALWAYS;\n"
            "        }\n"
            "        if (Settings.DISABLE_FULLSCREEN_AMBIENT_MODE.get()) {\n"
            "            return YoutubeAmbientDisable.FULLSCREEN;\n"
            "        }\n"
            "        return YoutubeAmbientDisable.NEVER;\n"
            "    }\n"
        )
    start = current.find(begin) + len(begin)
    finish = current.find(end)
    if finish < start:
        raise SystemExit("FullscreenAmbientGate settings markers are out of order; refusing to overlay.")
    write_text(destination, current[:start] + body + current[finish:])


def overlay_ambient_controller(source: str, destination: Path) -> None:
    old = git_show(source, AMBIENT_CONTROLLER_PATH)
    current = destination.read_text(encoding="utf-8")

    # 1. replacesAmbientMode() consults the live gate, so YouTube's own Ambient mode returns in fullscreen.
    replaces_marker = "FullscreenAmbientGate.replacesAmbientMode(ENABLED)"
    new_replaces = method_block(old, "    public static boolean replacesAmbientMode() {", "replacesAmbientMode")
    if replaces_marker in current:
        if current.count(replaces_marker) != 1:
            raise SystemExit("Duplicate replacesAmbientMode gate; refusing to overlay.")
    else:
        old_replaces = "    public static boolean replacesAmbientMode() {\n        return ENABLED;\n    }"
        if current.count(old_replaces) != 1:
            raise SystemExit("AmbientLightController.replacesAmbientMode() anchor changed; refusing to overlay.")
        current = current.replace(old_replaces, new_replaces, 1)

    # 2. update() asks the gate whether Enhanced Ambient mode is on for this player type.
    gate_marker = "FullscreenAmbientGate.allowsEnhancedAmbient(ENABLED, allowedHere, type)"
    new_gate_line = unique_line_containing(old, gate_marker, "the Enhanced ambient gate")
    if gate_marker in current:
        if current.count(gate_marker) != 1:
            raise SystemExit("Duplicate Enhanced ambient gate; refusing to overlay.")
    else:
        old_gate_line = "            final boolean on = allowedHere && AmbientModePatch.isAmbientModeAllowed();"
        current = replace_line_once(current, old_gate_line, new_gate_line, "Enhanced ambient gate")

    # 3. active is volatile so the decoder threads see Enhanced Ambient mode stop and restart.
    active_marker = "private static volatile boolean active;"
    new_active_line = unique_line_containing(old, active_marker, "the active declaration")
    if active_marker in current:
        if current.count(active_marker) != 1:
            raise SystemExit("Duplicate active declaration; refusing to overlay.")
    else:
        current = replace_line_once(current, "    private static boolean active;", new_active_line, "active declaration")

    # 4. The codec hooks do no work while Enhanced Ambient mode is not active.
    codec_marker = "if (!active || BATTERY_SAVING == BatterySaving.OFF"
    new_input_line = unique_line_containing(old, f"{codec_marker} || size <= 0", "the codec input gate")
    new_release_line = unique_line_containing(old, f"{codec_marker}) return;", "the codec release gates")
    if codec_marker in current:
        if current.count(codec_marker) != 4:
            raise SystemExit("Unexpected codec gates in AmbientLightController; refusing to overlay.")
    else:
        old_input_line = "            if (BATTERY_SAVING == BatterySaving.OFF || size <= 0"
        current = replace_line_once(current, old_input_line, new_input_line, "codec input gate")
        old_release_line = "            if (BATTERY_SAVING == BatterySaving.OFF) return;"
        current = replace_lines(current, old_release_line, new_release_line, 3, "codec release gates")

    write_text(destination, current)


def overlay_page_ambient_colors(source: str, destination: Path) -> None:
    old = git_show(source, PAGE_AMBIENT_COLORS_PATH)
    current = destination.read_text(encoding="utf-8")
    marker = "!FullscreenAmbientGate.isEnhancedAmbientEnabled()"
    if marker in current:
        if current.count(marker) != 1:
            raise SystemExit("Duplicate watch page Ambient mode gate; refusing to overlay.")
        return
    new_line = unique_line_containing(old, marker, "the watch page Ambient mode gate")
    old_line = "            && !AmbientLightController.replacesAmbientMode();"
    write_text(destination, replace_line_once(current, old_line, new_line, "watch page Ambient mode gate"))


def overlay_ambient_preference(source: str, destination: Path) -> None:
    old = git_show(source, AMBIENT_PATCH_PATH)
    current = destination.read_text(encoding="utf-8")
    marker = AMBIENT_SETTING_KEY
    if marker in current:
        if current.count(marker) != 1:
            raise SystemExit("Duplicate fullscreen Ambient mode preference; refusing to overlay.")
        return
    new_line = unique_line_containing(
        old, f'SwitchPreference("{AMBIENT_SETTING_KEY}"', "the fullscreen Ambient mode preference"
    )
    old_line = '                        ListPreference("morphe_enhanced_ambient_mode_battery_saving")'
    if current.count(old_line) != 1:
        raise SystemExit("Ambient mode preference anchor changed; refusing to overlay.")
    write_text(destination, current.replace(old_line, old_line + ",\n" + new_line, 1))


def overlay_fingerprints(source: str, destination: Path) -> None:
    old = git_show(source, FINGERPRINTS_PATH)
    current = destination.read_text(encoding="utf-8")
    marker = "internal object AmbientRendererStartFingerprint : Fingerprint("
    if marker in current:
        if current.count(marker) != 1:
            raise SystemExit("Duplicate Ambient renderer lifecycle fingerprints; refusing to overlay.")
        return
    block = slice_between(
        old,
        "/**\n * Holds the FrameLayout, the two CinematicImageViews and the scrim view of YouTube's Ambient",
        "/**\n * Loading state enum of [CinematicContainerRendererWithStateFingerprint].",
        "the Ambient renderer lifecycle fingerprints",
    )
    anchor = "/**\n * Loading state enum of [CinematicContainerRendererWithStateFingerprint]."
    if current.count(anchor) != 1:
        raise SystemExit("Ambient fingerprints insertion anchor changed; refusing to overlay.")
    write_text(destination, current.replace(anchor, block + anchor, 1))


def overlay_ambient_patch_kt(source: str, destination: Path) -> None:
    old = git_show(source, AMBIENT_PATCH_PATH)
    current = destination.read_text(encoding="utf-8")

    # Gate constants for YouTube's Ambient mode feature flags and renderer.
    flag_const = "private const val EXTENSION_IS_AMBIENT_MODE_FEATURE_FLAG_ENABLED ="
    renderer_const = "private const val EXTENSION_IS_AMBIENT_MODE_RENDERER_ENABLED ="
    if flag_const in current or renderer_const in current:
        if current.count(flag_const) != 1 or current.count(renderer_const) != 1:
            raise SystemExit("Partial or duplicate Ambient mode gate constants; refusing to overlay.")
    else:
        block = slice_between(
            old,
            "/**\n * `isAmbientModeFeatureFlagEnabled(true)`",
            "/**\n * CinematicContainerRenderer field 3 (presentation style) DYNAMIC_BLURRED:",
            "the Ambient mode gate constants",
        )
        anchor = '    "$EXTENSION_CLASS->disableAmbientMode(Z)Z"\n'
        if current.count(anchor) != 1:
            raise SystemExit("Ambient mode gate constant anchor changed; refusing to overlay.")
        current = current.replace(anchor, anchor + "\n" + block.rstrip("\n") + "\n", 1)

    # The feature flag and renderer gates call the fullscreen-aware extension methods.
    for constant, call_marker, what in (
        (
            "EXTENSION_IS_AMBIENT_MODE_FEATURE_FLAG_ENABLED",
            "$EXTENSION_IS_AMBIENT_MODE_FEATURE_FLAG_ENABLED",
            "feature flag gate call",
        ),
        (
            "EXTENSION_IS_AMBIENT_MODE_RENDERER_ENABLED",
            "$EXTENSION_IS_AMBIENT_MODE_RENDERER_ENABLED",
            "renderer gate call",
        ),
    ):
        matches = {
            line
            for line in old.splitlines()
            if "invoke-static" in line and call_marker in line
        }
        if len(matches) != 1:
            raise SystemExit(f"Expected exactly one source {what}; found {len(matches)}; refusing to overlay.")
        new_line = matches.pop()
        old_line = new_line.replace(f"${constant}", "$EXTENSION_IS_AMBIENT_MODE_ENABLED")
        if new_line in current:
            if current.count(new_line) != 1:
                raise SystemExit(f"Duplicate {what}; refusing to overlay.")
        else:
            current = replace_line_once(current, old_line, new_line, what)

    # Lifecycle hooks that skip YouTube's Ambient mode start outside fullscreen and clear it on stop.
    hook_marker = "shouldSkipYoutubeAmbientStart(Ljava/lang/Object;)Z"
    stop_marker = "onYoutubeAmbientRendererStop(Ljava/lang/Object;)V"
    if hook_marker in current or stop_marker in current:
        if current.count(hook_marker) != 1 or current.count(stop_marker) != 1:
            raise SystemExit("Partial or duplicate Ambient renderer lifecycle hooks; refusing to overlay.")
    else:
        block = slice_between(
            old,
            "        //\n        // Fullscreen Ambient mode handoff: gate YouTube's own Ambient mode renderer lifecycle.",
            "        //\n        // Disable fullscreen ambient mode.",
            "the Ambient renderer lifecycle hooks",
        )
        anchor = "        //\n        // Disable fullscreen ambient mode."
        if current.count(anchor) != 1:
            raise SystemExit("Ambient renderer lifecycle hook anchor changed; refusing to overlay.")
        current = current.replace(anchor, block + anchor, 1)

    write_text(destination, current)


def overlay_ambient_patch_java(source: str, destination: Path) -> None:
    old = git_show(source, AMBIENT_PATCH_JAVA_PATH)
    current = destination.read_text(encoding="utf-8")
    settings_text = Path(SETTINGS_PATH).read_text(encoding="utf-8")
    uses_where_enum = "DISABLE_AMBIENT_MODE_WHERE =" in settings_text
    if uses_where_enum:
        old_disable_return = (
            "        return Settings.DISABLE_AMBIENT_MODE_WHERE.get() != DisableAmbientMode.ALWAYS\n"
            "                && !AmbientLightController.replacesAmbientMode() && original;\n"
        )
        old_background_condition = (
            "        if (Settings.DISABLE_AMBIENT_MODE_WHERE.get() == DisableAmbientMode.FULLSCREEN\n"
            "                || AmbientLightController.replacesAmbientMode()) {\n"
        )
    else:
        for required in ("DISABLE_AMBIENT_MODE =", "DISABLE_FULLSCREEN_AMBIENT_MODE ="):
            if required not in settings_text:
                raise SystemExit(
                    f"Could not identify the Ambient mode disable settings; missing {required}."
                )
        old_disable_return = (
            "        return !Settings.DISABLE_AMBIENT_MODE.get() && "
            "!AmbientLightController.replacesAmbientMode() && original;\n"
        )
        old_background_condition = (
            "        if (Settings.DISABLE_FULLSCREEN_AMBIENT_MODE.get() || "
            "AmbientLightController.replacesAmbientMode()) {\n"
        )

    # Tell the handoff gate when the flyout menu Ambient mode toggle changes.
    toggle_match = re.search(
        r"(?m)^        app\.morphe\.extension\.youtube\.ambientlight\.FullscreenAmbientGate"
        r"\.onAmbientModeAllowedChanged\(\n                \"ambient-toggle\"\);\n",
        old,
    )
    if toggle_match is None:
        raise SystemExit("Ambient mode toggle hook missing in the source; refusing to overlay.")
    toggle_marker = "FullscreenAmbientGate.onAmbientModeAllowedChanged("
    if toggle_marker in current:
        if current.count(toggle_marker) != 1:
            raise SystemExit("Duplicate Ambient mode toggle hook; refusing to overlay.")
    else:
        anchor = "        onAmbientModeToggleChange.invoke(enabled);\n"
        if current.count(anchor) != 1:
            raise SystemExit("Ambient mode toggle hook anchor changed; refusing to overlay.")
        current = current.replace(anchor, anchor + toggle_match.group(0), 1)

    # disableAmbientMode() asks the gate whether YouTube's own Ambient mode is allowed.
    disable_signature = "    public static boolean disableAmbientMode(boolean original) {"
    new_disable = method_block(old, disable_signature, "disableAmbientMode")
    if "FullscreenAmbientGate.allowsYoutubeAmbient()" in current:
        if current.count("FullscreenAmbientGate.allowsYoutubeAmbient()") != 1:
            raise SystemExit("Duplicate disable Ambient mode gate; refusing to overlay.")
    else:
        old_disable = f"{disable_signature}\n{old_disable_return}    }}"
        if current.count(old_disable) != 1:
            raise SystemExit("disableAmbientMode() anchor changed; refusing to overlay.")
        current = current.replace(old_disable, new_disable, 1)

    # The fullscreen background follows the gate's handoff policy.
    background_condition = re.search(
        r"(?m)^        if \(app\.morphe\.extension\.youtube\.ambientlight\.FullscreenAmbientGate\n"
        r"                \.usesDefaultFullscreenBackground\(\)\) \{\n",
        old,
    )
    if background_condition is None:
        raise SystemExit("Fullscreen background gate missing in the source; refusing to overlay.")
    if ".usesDefaultFullscreenBackground()) {" in current:
        if current.count(".usesDefaultFullscreenBackground()) {") != 1:
            raise SystemExit("Duplicate fullscreen background gate; refusing to overlay.")
    else:
        if current.count(old_background_condition) != 1:
            raise SystemExit("getFullScreenBackgroundColor() anchor changed; refusing to overlay.")
        current = current.replace(old_background_condition, background_condition.group(0), 1)

    write_text(destination, current)


def overlay_player_type_hook(source: str, destination: Path) -> None:
    old = git_show(source, PLAYER_TYPE_HOOK_PATH)
    current = destination.read_text(encoding="utf-8")
    marker = "FullscreenAmbientGate.onPlayerTypeChanged("
    if marker in current:
        if current.count(marker) != 1:
            raise SystemExit("Duplicate player type change hook; refusing to overlay.")
        return
    end_marker = "                beforeType, afterType);\n"
    block = slice_between(
        old,
        "        final PlayerType beforeType = PlayerType.getCurrent();\n",
        end_marker,
        "the player type change hook",
    ) + end_marker
    anchor = "        PlayerType.setFromString(youTubePlayerType.name());\n"
    if current.count(anchor) != 1:
        raise SystemExit("Player type hook anchor changed; refusing to overlay.")
    write_text(destination, current.replace(anchor, block, 1))


def overlay_strings(source: str, destination: Path) -> None:
    old = git_show(source, STRINGS_PATH)
    current = destination.read_text(encoding="utf-8")
    names = (
        "morphe_magnifier_enabled_title",
        "morphe_magnifier_enabled_summary",
        *AMBIENT_SETTING_STRINGS,
    )
    additions: list[str] = []
    for name in names:
        pattern = rf'^\s*<string name="{re.escape(name)}">.*?</string>\s*$'
        matches = re.findall(pattern, old, flags=re.MULTILINE)
        if len(matches) != 1:
            raise SystemExit(f"Expected exactly one source string for {name}.")
        existing = len(re.findall(rf'<string name="{re.escape(name)}">', current))
        if existing == 0:
            additions.append(matches[0])
        elif existing != 1:
            raise SystemExit(f"Duplicate resource {name}; refusing to overlay.")
    if additions:
        closing = current.rfind("</resources>")
        if closing < 0:
            raise SystemExit("Could not find </resources> in YouTube strings.")
        current = current[:closing].rstrip() + "\n" + "\n".join(additions) + "\n" + current[closing:]
    write_text(destination, current)


def overlay_gradle_credentials(destination: Path) -> None:
    """Point GitHub Packages credential lookups at the fork's CI secrets.

    Older upstream settings.gradle.kts resolved the Morphe Gradle plugin from
    maven.pkg.github.com and read GITHUB_ACTOR/GITHUB_TOKEN, which a fork
    cannot use. Upstream moved the plugin to the Gradle Plugin Portal and
    removed the repository block, so there is nothing to rewrite in that case.
    When upstream does declare the registry, only the known credential
    expressions are rewritten; an unknown or partial shape still fails loudly
    so a credential change is never silently ignored.
    """
    current = destination.read_text(encoding="utf-8")
    markers = ("MORPHE_GPR_USER", "MORPHE_GPR_KEY")
    present = tuple(marker for marker in markers if marker in current)
    uses_github_packages = "GitHubPackages" in current or "maven.pkg.github.com" in current
    if not uses_github_packages:
        if present:
            raise SystemExit(
                "Fork package credential override found but upstream settings.gradle.kts "
                "no longer declares the GitHub Packages registry; remove the override."
            )
        print("Upstream settings.gradle.kts no longer uses GitHub Packages; credentials overlay skipped.")
        return
    if present:
        if len(present) != len(markers):
            missing = ", ".join(marker for marker in markers if marker not in present)
            raise SystemExit(
                f"Partial fork package credential override in settings.gradle.kts (missing {missing}); "
                "refusing an unsafe overlay."
            )
        return
    replacements = (
        (
            'username = providers.gradleProperty("gpr.user").getOrElse(System.getenv("GITHUB_ACTOR"))',
            'username = providers.gradleProperty("gpr.user")\n                    .orElse(providers.environmentVariable("MORPHE_GPR_USER"))\n                    .getOrElse(System.getenv("GITHUB_ACTOR"))',
            "MORPHE_GPR_USER",
        ),
        (
            'password = providers.gradleProperty("gpr.key").getOrElse(System.getenv("GITHUB_TOKEN"))',
            'password = providers.gradleProperty("gpr.key")\n                    .orElse(providers.environmentVariable("MORPHE_GPR_KEY"))\n                    .getOrElse(System.getenv("GITHUB_TOKEN"))',
            "MORPHE_GPR_KEY",
        ),
    )
    for old, new, marker in replacements:
        if old not in current:
            raise SystemExit(f"Upstream package credential expression changed; refusing to modify settings.gradle.kts ({marker}).")
        current = current.replace(old, new, 1)
    write_text(destination, current)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Reapply the fork's YouTube video magnifier and fullscreen Ambient mode "
            "handover to an upstream checkout."
        )
    )
    parser.add_argument(
        "--source-ref",
        required=True,
        help="Fork ref containing the reviewed fork feature source, e.g. origin/main or origin/dev",
    )
    args = parser.parse_args()
    # Fork-only files upstream never has: the magnifier (extension, patch and the
    # drawable its patch copies) and the fullscreen Ambient mode handover (policy,
    # gate and unit test). Written whole from the reviewed fork ref.
    for relative in ff.FORK_ONLY_FILES:
        write_text(Path(relative), git_show(args.source_ref, relative))
    overlay_settings(args.source_ref, Path(SETTINGS_PATH))
    overlay_strings(args.source_ref, Path(STRINGS_PATH))
    overlay_ambient_setting(args.source_ref, Path(SETTINGS_PATH))
    overlay_ambient_gate_settings(Path(AMBIENT_GATE_PATH))
    overlay_ambient_controller(args.source_ref, Path(AMBIENT_CONTROLLER_PATH))
    overlay_page_ambient_colors(args.source_ref, Path(PAGE_AMBIENT_COLORS_PATH))
    overlay_ambient_patch_java(args.source_ref, Path(AMBIENT_PATCH_JAVA_PATH))
    overlay_player_type_hook(args.source_ref, Path(PLAYER_TYPE_HOOK_PATH))
    overlay_fingerprints(args.source_ref, Path(FINGERPRINTS_PATH))
    overlay_ambient_patch_kt(args.source_ref, Path(AMBIENT_PATCH_PATH))
    overlay_ambient_preference(args.source_ref, Path(AMBIENT_PATCH_PATH))
    overlay_gradle_credentials(Path("settings.gradle.kts"))
    errors = ff.check_feature_invariants(Path("."))
    if errors:
        raise SystemExit("Fork feature overlay incomplete:\n" + "\n".join(errors))
    print(
        f"Applied fork overlay from {args.source_ref}; source revision "
        f"{subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()}."
    )


if __name__ == "__main__":
    main()
