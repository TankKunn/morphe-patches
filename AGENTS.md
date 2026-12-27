# Fork maintenance

- `main` is the stable channel and `dev` is the prerelease channel. Both carry the YouTube magnifier and use separate version streams.
- Weekly syncs follow upstream stable on `main` and upstream `dev` on `dev`; approved `main` changes also trigger a stable build. Tests, bundle lint, and fork-URL/asset checks must pass before a channel moves or publishes.
- Sync workflows fetch only required refs with tag auto-follow disabled; upstream and fork reuse development tag names.
- A sync conflict or failed check must leave the previous bundle available and create a failure issue when repository Issues are enabled.
- Morphe Settings exposes one magnifier preference: `morphe_magnifier_enabled`. Border appearance stays in the player Style panel.
- Package credentials must be read-only (`read:packages`) and supplied through user-level Gradle properties for local builds or the repository Actions secrets `MORPHE_GPR_USER` / `MORPHE_GPR_KEY` for CI. `apply_magnifier_overlay.py` rewrites `settings.gradle.kts` credential lookups only while upstream resolves the Morphe Gradle plugin from GitHub Packages; upstream moved to the Gradle Plugin Portal (`software.morphe.patches`), where the override is a no-op. Never add credential values to source, workflow files, logs, or commits.
- Fork-owned automation and policy files (`.gitattributes`, `.github/scripts/apply_magnifier_overlay.py`, `.github/scripts/verify_magnifier_bundle.py`, `.github/scripts/validate_sync_tree.py`, `.github/workflows/issue_cleanup.yml`) are taken from the workflow's own ref in `upstream_sync.yml`. Any new fork-only file must be added there and to the conflict policies in `stable_sync.yml`, otherwise a sync will overwrite, drop, or conflict on it.
- The fork's `issue_cleanup.yml` must not define a `schedule` trigger: the upstream job is guarded by `github.repository_owner == 'MorpheApp'`, so scheduled runs on the fork only create skip-only noise. `validate_sync_tree.py` fails CI if the schedule or a missing credential fallback comes back.
- Do not commit APKs, bundles, signing files, local tools, device captures, or test logs.
