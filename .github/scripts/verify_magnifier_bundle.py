from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import tempfile
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fork_features as ff

PATCH_CLASS = "app/morphe/patches/youtube/layout/player/buttons/MagnifierReconPatchKt.class"
PATCH_NAME = ff.MAGNIFIER_PATCH_NAME
SETTING_KEY = ff.MAGNIFIER_SETTING_KEY
EXPECTED_STRINGS = ff.MAGNIFIER_STRINGS
# Fork-only fullscreen Ambient mode handover: the setting, its strings, the patch
# preference, the gate and the policy must all be in the bundle, or it was lost.
AMBIENT_PATCH_NAME = ff.AMBIENT_PATCH_NAME
AMBIENT_PATCH_CLASS = "app/morphe/patches/youtube/layout/hide/ambientmode/AmbientModePatchKt.class"
AMBIENT_SETTING_KEY = ff.AMBIENT_SETTING_KEY
AMBIENT_STRINGS = ff.AMBIENT_SETTING_STRINGS
AMBIENT_EXTENSION_CLASS = ff.AMBIENT_EXTENSION_CLASS.encode()
AMBIENT_POLICY_CLASS = ff.AMBIENT_POLICY_CLASS.encode()
AMBIENT_PACKAGE = "app/morphe/patches/youtube/layout/hide/ambientmode/"
AMBIENT_FINGERPRINT_CLASSES = tuple(
    f"{AMBIENT_PACKAGE}{name}.class" for name in ff.AMBIENT_FINGERPRINT_NAMES
)
AMBIENT_DIAGNOSTIC_CLASSES = tuple(
    f"{AMBIENT_PACKAGE}{name}.class" for name in ff.AMBIENT_DIAGNOSTIC_FINGERPRINT_NAMES
)
AMBIENT_PATCH_TOKENS = tuple(token.encode() for token in ff.AMBIENT_PATCH_TOKENS)
# The manifest's release date as bundle builds write it and clients parse it:
# ISO-8601 without an offset, since java.time.LocalDateTime.parse rejects both an
# offset and a trailing Z on the value clients read from here.
MANIFEST_DATE_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f")


def fail(message: str) -> None:
    raise SystemExit(f"Bundle verification failed: {message}")


def is_naive_iso_datetime(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return any(
        # ValueError covers both a mismatch and an impossible date such as
        # 2026-02-30, which no client could read back either.
        _parses(value, form) for form in MANIFEST_DATE_FORMATS
    )


def _parses(value: str, form: str) -> bool:
    try:
        datetime.strptime(value, form)
    except ValueError:
        return False
    return True


def check_source(root: Path) -> None:
    patch_source = root / ff.MAGNIFIER_PATCH
    settings_source = root / ff.SETTINGS
    string_source = root / ff.STRINGS
    ambient_patch_source = root / ff.AMBIENT_PATCH_KT
    ambient_gate_source = root / ff.AMBIENT_GATE
    ambient_policy_source = root / ff.AMBIENT_POLICY
    ambient_fingerprints_source = root / ff.AMBIENT_FINGERPRINTS
    for path in (
        patch_source,
        settings_source,
        string_source,
        ambient_patch_source,
        ambient_gate_source,
        ambient_policy_source,
        ambient_fingerprints_source,
    ):
        if not path.is_file():
            fail(f"missing source file {path.as_posix()}")
    # The same per-file invariant table the sync tree validator enforces: both
    # features must be present exactly once per anchored injection.
    errors = ff.check_feature_invariants(root)
    if errors:
        fail("; ".join(errors))
    if patch_source.read_text(encoding="utf-8").count(SETTING_KEY) != 1:
        fail("source patch must declare the one master toggle exactly once")
    if settings_source.read_text(encoding="utf-8").count(f'"{SETTING_KEY}"') != 1:
        fail("Settings.java must declare the one master toggle exactly once")
    if settings_source.read_text(encoding="utf-8").count(f'"{AMBIENT_SETTING_KEY}"') != 1:
        fail("Settings.java must declare the fullscreen Ambient mode setting exactly once")
    if ambient_patch_source.read_text(encoding="utf-8").count(AMBIENT_SETTING_KEY) != 1:
        fail("source patch must declare the fullscreen Ambient mode preference exactly once")
    ambient_gate_text = ambient_gate_source.read_text(encoding="utf-8")
    if "static boolean replacesAmbientMode(" not in ambient_gate_text:
        fail("FullscreenAmbientGate.java must gate YouTube's own Ambient mode")
    if "AmbientFullscreenPolicy." not in ambient_gate_text:
        fail("FullscreenAmbientGate.java must defer its decisions to AmbientFullscreenPolicy")
    ambient_patch_text = ambient_patch_source.read_text(encoding="utf-8")
    for token in AMBIENT_PATCH_TOKENS:
        if token.decode() not in ambient_patch_text:
            fail(f"source patch must inject {token.decode()}")
    ambient_fingerprints_text = ambient_fingerprints_source.read_text(encoding="utf-8")
    for name in ff.AMBIENT_FINGERPRINT_NAMES:
        if ambient_fingerprints_text.count(f"internal object {name} : Fingerprint(") != 1:
            fail(f"source fingerprints must declare {name} exactly once")
    for name in ff.AMBIENT_DIAGNOSTIC_FINGERPRINT_NAMES:
        if name in ambient_fingerprints_text:
            fail(f"source fingerprints must not carry diagnostic {name}")
    strings = ET.parse(string_source).getroot()
    declared = [e.attrib.get("name") for e in strings if e.tag == "string"]
    for name in EXPECTED_STRINGS + AMBIENT_STRINGS:
        if declared.count(name) != 1:
            fail(f"YouTube strings must declare {name} once")

    resources_root = root / "patches/src/main/resources/addresources"
    for xml_path in resources_root.rglob("*.xml"):
        if "music" in xml_path.parts or "reddit" in xml_path.parts:
            continue
        try:
            ET.parse(xml_path)
        except ET.ParseError as error:
            fail(f"malformed XML {xml_path.relative_to(root)}: {error}")

    # This fork's deliverable is normal YouTube. Product-specific resource
    # folders are separate Android resource qualifiers: a Music-only value
    # must not be treated as a YouTube resource (or vice versa).
    all_resource_xml = list(resources_root.rglob("*.xml"))
    youtube_resources = [p for p in all_resource_xml if "youtube" in p.parts]
    common_values = [
        p for p in all_resource_xml
        if any(part.startswith("values") for part in p.parts)
        and "music" not in p.parts and "reddit" not in p.parts
    ]
    resource_names: set[tuple[str, str]] = set()
    for xml_path in set(youtube_resources + common_values):
        if not any(part.startswith("values") for part in xml_path.parts):
            continue
        try:
            values = ET.parse(xml_path).getroot()
        except ET.ParseError:
            continue
        for element in values:
            name = element.attrib.get("name")
            if name:
                kind = element.tag.removesuffix("-array")
                resource_names.add((kind, name))
                if element.tag.endswith("-array"):
                    resource_names.add(("array", name))
    for resource_path in resources_root.rglob("*"):
        if not resource_path.is_file() or "music" in resource_path.parts or "reddit" in resource_path.parts:
            continue
        if any(part.startswith("drawable") for part in resource_path.parts):
            resource_names.add(("drawable", resource_path.name.split(".", 1)[0]))
    for xml_path in youtube_resources:
        content = xml_path.read_text(encoding="utf-8-sig")
        for kind, name in re.findall(r"@(string|array|drawable)/([A-Za-z0-9_]+)", content):
            # References to Android/target-app resources (for example
            # @string/application_name) are supplied by the APK being patched.
            if name.startswith("morphe_") and (kind, name) not in resource_names:
                fail(f"unresolved {kind} resource @{kind}/{name} in {xml_path.relative_to(root)}")
        try:
            xml_root = ET.parse(xml_path).getroot()
        except ET.ParseError:
            continue
        for element in xml_root.iter():
            class_name = element.attrib.get("class") or element.attrib.get("{http://schemas.android.com/apk/res/android}name", "")
            if not class_name.startswith("app.morphe."):
                continue
            relative = Path(*class_name.split("."))
            candidates = list(root.glob(f"**/{relative.name}.java")) + list(root.glob(f"**/{relative.name}.kt"))
            if not any(re.search(rf"\b(class|object|interface)\s+{re.escape(relative.name)}\b", p.read_text(encoding="utf-8", errors="ignore")) for p in candidates):
                fail(f"XML references missing project class {class_name}")
            # Android XML inflation needs Context and AttributeSet constructors for custom view/preference classes.
            if element.tag in ("view", "Preference", "SwitchPreference", "app.morphe.preference"):
                sources = [p.read_text(encoding="utf-8", errors="ignore") for p in candidates]
                if not any("AttributeSet" in source and "Context" in source for source in sources):
                    fail(f"XML-inflated class {class_name} has no Context/AttributeSet constructor declaration")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--patch-list", type=Path)
    parser.add_argument("--source-root", type=Path, default=Path("."))
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--expected-repo", help="Require this fork's exact release asset URL")
    parser.add_argument("--download-asset", action="store_true", help="Download the manifest asset before validating it")
    parser.add_argument("--expect-created-at", help="Require the manifest's created_at to be exactly this release date")
    args = parser.parse_args()
    bundle_path = args.bundle
    if args.manifest:
        try:
            manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
            version = manifest["version"]
            download_url = manifest["download_url"]
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
            fail(f"invalid patches-bundle.json: {error}")
        created_at = manifest.get("created_at")
        if not is_naive_iso_datetime(created_at):
            fail(f"manifest created_at is not an offset-free ISO-8601 date-time: {created_at!r}")
        if args.expect_created_at and created_at != args.expect_created_at:
            fail(f"manifest created_at is {created_at!r}, expected {args.expect_created_at!r}")
        if args.expected_repo:
            expected = f"https://github.com/{args.expected_repo}/releases/download/v{version}/patches-{version}.mpp"
            if download_url != expected:
                fail(f"manifest URL is not this fork's versioned asset URL: {download_url}")
        if args.download_asset:
            try:
                with urllib.request.urlopen(download_url, timeout=60) as response:
                    if response.status != 200:
                        fail(f"release asset returned HTTP {response.status}, expected HTTP 200")
                    payload = response.read()
                print(f"Asset HTTP: 200; size: {len(payload)} bytes; SHA-256: {hashlib.sha256(payload).hexdigest().upper()}")
                with tempfile.NamedTemporaryFile(prefix="morphe-bundle-", suffix=".mpp", delete=False) as output:
                    output.write(payload)
                    bundle_path = Path(output.name)
            except Exception as error:
                fail(f"manifest release asset could not be downloaded: {error}")
        print(f"Manifest v{version}: {download_url}")

    if bundle_path is None:
        fail("provide --bundle or --manifest with --download-asset")
    if args.patch_list:
        check_source(args.source_root)
        try:
            data = json.loads(args.patch_list.read_text(encoding="utf-8"))
            patches = data["patches"]
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
            fail(f"invalid generated patches-list.json: {error}")
        matches = [p for p in patches if p.get("name") == PATCH_NAME]
        if len(matches) != 1:
            fail(f"expected one {PATCH_NAME!r} entry in patches-list.json, found {len(matches)}")
        if not any(pkg.get("packageName") == "com.google.android.youtube" for pkg in (matches[0].get("compatiblePackages") or [])):
            fail("magnifier patch does not target normal YouTube")
        ambient_matches = [p for p in patches if p.get("name") == AMBIENT_PATCH_NAME]
        if len(ambient_matches) != 1:
            fail(f"expected one {AMBIENT_PATCH_NAME!r} entry in patches-list.json, found {len(ambient_matches)}")
        if not any(pkg.get("packageName") == "com.google.android.youtube" for pkg in (ambient_matches[0].get("compatiblePackages") or [])):
            fail("Ambient mode patch does not target normal YouTube")
        youtube_count = sum(any(pkg.get("packageName") == "com.google.android.youtube" for pkg in (p.get("compatiblePackages") or [])) for p in patches)
        print(f"Generated list: {len(patches)} total patches; {youtube_count} for normal YouTube.")

    try:
        with zipfile.ZipFile(bundle_path) as bundle:
            names = set(bundle.namelist())
            for required in (
                "META-INF/morphe/patch-classes",
                "extensions/youtube.mpe",
                PATCH_CLASS,
                AMBIENT_PATCH_CLASS,
                "addresources/values/youtube/strings.xml",
            ):
                if required not in names:
                    fail(f"MPP is missing {required}")
            # Stable bundles also ship a compiled classes.dex. Upstream dev bundles
            # package the patch classes directly beside META-INF/morphe/patch-classes
            # instead; the required class entries above verify that layout too.
            class_data = bundle.read(PATCH_CLASS)
            if class_data.count(SETTING_KEY.encode()) != 1:
                fail("compiled magnifier patch must contain the one master toggle key exactly once")
            if PATCH_NAME.encode() not in class_data:
                fail("compiled magnifier patch name is missing")
            ambient_class_data = bundle.read(AMBIENT_PATCH_CLASS)
            if ambient_class_data.count(AMBIENT_SETTING_KEY.encode()) != 1:
                fail("compiled Ambient mode patch must contain the fullscreen Ambient mode setting exactly once")
            for token in AMBIENT_PATCH_TOKENS:
                if token not in ambient_class_data:
                    fail(f"compiled Ambient mode patch is missing {token.decode()}")
            for required in AMBIENT_FINGERPRINT_CLASSES:
                if required not in names:
                    fail(f"MPP is missing {required}")
            for diagnostic in AMBIENT_DIAGNOSTIC_CLASSES:
                if diagnostic in names:
                    fail(f"MPP still contains diagnostic class {diagnostic}")
            strings_root = ET.fromstring(bundle.read("addresources/values/youtube/strings.xml"))
            bundled_strings = [e.attrib.get("name") for e in strings_root if e.tag == "string"]
            for name in EXPECTED_STRINGS + AMBIENT_STRINGS:
                if bundled_strings.count(name) != 1:
                    fail(f"MPP must contain {name} exactly once")
            for name in names:
                if name.startswith("addresources/") and "/youtube/" in name and name.endswith(".xml"):
                    try:
                        ET.fromstring(bundle.read(name))
                    except ET.ParseError as error:
                        fail(f"malformed bundled XML {name}: {error}")
            extension_dex = bundle.read("extensions/youtube.mpe")
            if not extension_dex.startswith(b"dex\n"):
                fail("YouTube extension .mpe is not a DEX file")
            if b"app/morphe/extension/youtube/videoplayer/MagnifierRecon" not in extension_dex:
                fail("YouTube extension dex does not contain MagnifierRecon")
            if AMBIENT_EXTENSION_CLASS not in extension_dex:
                fail("YouTube extension dex does not contain FullscreenAmbientGate")
            if AMBIENT_POLICY_CLASS not in extension_dex:
                fail("YouTube extension dex does not contain AmbientFullscreenPolicy")
    except (OSError, zipfile.BadZipFile) as error:
        fail(f"cannot read MPP: {error}")
    print(
        "MPP contains the magnifier and fullscreen Ambient mode patches, the single settings toggle, "
        "the Ambient gate and policy, valid XML, and the compiled YouTube extension."
    )


if __name__ == "__main__":
    main()
