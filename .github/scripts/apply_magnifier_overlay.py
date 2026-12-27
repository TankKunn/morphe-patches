from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path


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


def overlay_strings(source: str, destination: Path) -> None:
    old = git_show(source, "patches/src/main/resources/addresources/values/youtube/strings.xml")
    current = destination.read_text(encoding="utf-8")
    names = ("morphe_magnifier_enabled_title", "morphe_magnifier_enabled_summary")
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
    parser = argparse.ArgumentParser(description="Reapply only the fork's YouTube magnifier overlay to an upstream checkout.")
    parser.add_argument("--source-ref", required=True, help="Fork ref containing the reviewed magnifier source, e.g. origin/dev")
    args = parser.parse_args()
    # The patch copies this patch-owned drawable with
    # copyResources("videomagnifier", ResourceGroup("drawable", "morphe_video_magnifier.xml")).
    # Upstream never has it, so the sync must reapply it as part of the magnifier overlay.
    files = (
        "extensions/youtube/src/main/java/app/morphe/extension/youtube/videoplayer/MagnifierRecon.java",
        "patches/src/main/kotlin/app/morphe/patches/youtube/layout/player/buttons/MagnifierReconPatch.kt",
        "patches/src/main/resources/videomagnifier/drawable/morphe_video_magnifier.xml",
    )
    for relative in files:
        write_text(Path(relative), git_show(args.source_ref, relative))
    overlay_settings(
        args.source_ref,
        Path("extensions/youtube/src/main/java/app/morphe/extension/youtube/settings/Settings.java"),
    )
    overlay_strings(
        args.source_ref,
        Path("patches/src/main/resources/addresources/values/youtube/strings.xml"),
    )
    overlay_gradle_credentials(Path("settings.gradle.kts"))
    print(f"Applied magnifier overlay from {args.source_ref}; source revision {subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()}.")


if __name__ == "__main__":
    main()
