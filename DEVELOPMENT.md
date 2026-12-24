# Development and verification

## Standalone host

`shell.qml` hosts the same `Keybindings.qml` as the Omarchy plugin and selects `hostMode: "standalone"`. This property selects the installer mode, the header and the standalone look. The shared panel still owns draft/recording/transfer behavior. Omarchy resolves `qs.Commons` and `qs.Ui` from its shell root. The standalone root supplies those modules locally, using only Qt Quick Controls. Imports are explicitly qualified to avoid ambiguity with Qt's own types.

`install.py` and `update.py` accept `--mode omarchy|standalone|auto`. Auto selects the canonical standalone installation when invoked there, otherwise Omarchy when its command is present. Use explicit mode in scripts. Python entry points retain Omarchy defaults for existing callers. The standalone destination is `quickshell/keybindings-editor` below the config root. Omarchy paths and exact legacy hook blocks are unchanged. Standalone capture starts before user modules. Both modes retain the existing shared managed-state/catalog paths and formats, so simultaneous loaders are refused.

`Commons/Color.qml` and `Commons/Style.qml` own the standalone theme. Its values are those of Quickshell Music, Calendar and Launcher, so change them together. `Keybindings.qml` and `MapTransfer.qml` run in both hosts: read a token that Omarchy's shell does not provide only behind `standalone ?`, and leave the other branch as it is. `tests/test_theme.py` checks where those tokens are read, and `tests/qml_smoke.py` checks the panel's shared style values in Omarchy mode. Neither compares the rendered result. `shell.qml` selects Qt's Basic controls style, so a desktop-wide Qt style does not restyle the standalone editor.

`launch.py` selects its own absolute `shell.qml` path for every IPC or launch operation. It toggles an existing instance or starts one with duplicate suppression. The shell exits after a confirmed clean close. The updater requests close and refuses a pending draft or busy operation before changing files. It does not restart a user's other Quickshell configurations. The distribution payload includes nested module files explicitly; tests, Git metadata, reports and user settings are excluded.

On a fresh AppImage launch, `AppRun` starts the bundled shell in first-run mode from a private extraction. A lock in the session's runtime directory prevents repeat launches from starting another editor during setup. The panel runs the installer's read-only preflight, then calls the same locked standalone installer as the `install` command on confirmation. A verified success exits the bundled shell with a dedicated status so `launch.py` can open the canonical installed configuration. Cancelling exits without starting the installer. Normal launches and updater IPC continue to use the installed configuration path.

Source and installed payload checks reject symlinks within nested module paths. The launcher removes inherited Quickshell selection variables from its child environment, so another bar's configuration cannot override its explicit path. An updater close request leaves active recording, transfers, open transfer choices and drafts untouched. `tests/standalone_close_qml.py` exercises that request through the actual shell function with its window kept hidden.

Run `python3 tests/run.py --qml` through the host build launcher where required. Core Python/Node/Lua checks always run. Omarchy manifest and catalog CLI checks run only when their actual tools are installed, with explicit skip messages otherwise. Hidden QML fixtures use the installed Omarchy modules when available and the local standalone modules otherwise. They never modify real bindings. `tests/standalone_qml_smoke.py` checks the standalone installer-mode contract, list/edit/export screens and dirty-close confirmation. Its optional `--render-dir` requires an explicitly isolated compositor and `KEYBINDINGS_PRIVATE_COMPOSITOR=1`; it also checks the real standalone entry point and launcher IPC there. It must never be used to foreground a window on the user's desktop.

The sections below retain earlier release evidence. Their test counts and Omarchy-only assumptions describe those releases.


## Scope

Shared Quickshell panel that runs as a standalone Hyprland application or as an Omarchy shell plugin (plugin ID `firstpick.keybindings`). Standalone mode is tested on EndeavourOS with Hyprland 0.57.2 and Quickshell 0.3.2; Omarchy mode originally targeted Omarchy 4 and Hyprland 0.56.2 Lua APIs. Neither is an established minimum version. It has no downloaded dependencies, daemon, network service, or command-preview execution.

## Files and contracts

| File | Host | Responsibility |
| --- | --- | --- |
| `shell.qml` | Standalone | Standalone Quickshell root hosting `Keybindings.qml` with `hostMode: "standalone"` and IPC `toggle`/`close` |
| `launch.py` | Standalone | Opens, toggles, or closes only this editor's Quickshell instance without touching other shells |
| `Commons/*`, `Ui/*` | Standalone | Local Qt Quick Controls replacements for Omarchy's `qs.Commons` and `qs.Ui` modules |
| `manifest.json` | Omarchy | One authoritative root manifest, compatible with catalog Git installation |
| `preview.png` | Omarchy | Root marketplace preview, copied from the existing screenshot |
| `icon.svg` | Both | App icon for the launcher entry, the AppImage, the README and the standalone header |
| `Keybindings.qml` | Both | Themed panel, edit form, staging, confirmation dialogs, backend transport |
| `Model.js` | Both | Immutable edits, system-default reset, inferred categories, sorting, search, advisory conflicts |
| `MapTransfer.qml` | Both | Local file selection, map review, resolutions, Replace consent and export confirmation |
| `keymap.py` | Both | Pure versioned map validation, portable action matching and Merge/Replace planning |
| `Recorder.js` | Both | Key translation and recording states, modifier/repeat handling, release draining and cancellation |
| `bridge.lua` | Both | Capture normal binding registration, retain callbacks, rebuild changed chord groups, export catalog |
| `backend.py` | Both | Strict data validation, quoted Lua generation, locking, revision checks, backups, atomic writes and reload/rollback |
| `install.py` | Both | Read-only startup status, consented loader setup, copied installation, symlink preservation, backups, no-shortcut-change check, detach |
| `update.py` | Both | Draft-aware, backed-up standalone and copied-plugin updates; refuses Git-managed installations |

The loader contract, catalog snapshot, binding IDs, submap handling, shortcut recording, `backend.py` JSON protocol, `overrides.lua` format, save transaction, and keymap transfer contract below apply to both hosts. Only `system_default` provenance and **Reset to system default** are specific to Omarchy's `default/hypr/` directory.

The installer places capture and apply blocks around normal configuration loading in `hyprland.lua`. The capture hook wraps `hl.bind`, `hl.unbind`, `hl.define_submap`, and `hl.dsp.exec_cmd`. Calls still reach the original APIs during loading. Finish restores those APIs before applying overrides. An interrupted load has a cleanup hook for the next reload.

Original action objects remain in the compositor's memory. The panel never re-executes configuration files to reconstruct actions. Command strings are captured when constructed through `hl.dsp.exec_cmd`; opaque callbacks display as preserved original actions.

The catalog is a local snapshot, not a complete live IPC inventory. Binding IDs combine source filename, submap, original shortcut, description, options, and duplicate occurrence. They exclude source line numbers and volatile callback IDs. Changes to identity fields can orphan an override. Orphans are warned about and removable through the UI.

Submap names remain flat even for nested definitions; nesting restores the parent's registration context. Chord groups retain duplicate actions. Rebuilding the affected source and destination groups preserves order within each chord. Categories never affect dispatch.

Catalog rows now carry a `system_default` provenance boolean for source files under the active Omarchy `default/hypr/` directory. It is not part of the row ID or persisted state. Reset to system default removes the selected system row's editor patch, restoring its captured key, callback, options, and category. The UI confirms this operation and does not guess defaults for user-only rows. Defaults replaced by hand-authored Lua before the editor captures its active catalog are outside this reset operation.

Recording uses the installed `Quickshell.Wayland.ShortcutInhibitor`, bound only while the editor's recorder is active. The state sequence is arming, listening, releasing, then finished/idle. Key events are accepted only after inhibition is active; the primary key and modifiers must be released before committing the field and disabling inhibition. Bare Escape cancels; modified Escape is recordable. Timeouts are 2 seconds for inhibition and 15 seconds for recording. Loss of focus/inhibition and close discard the candidate and release the inhibitor. Compositor bypass/reserved shortcuts can still run, so this is not an input-security boundary.

Readable XKB names cover common letters, digits, navigation, functions, keypad and known media keys. Native scan-code fallback avoids guessing the layout for shifted punctuation. AltGr/group-switch combinations require manual entry. Recording is form-only, so conflicts remain advisory and no data is persisted until Stage and Apply.

`backend.py list` returns a JSON snapshot with `revision`, `generation`, `rows`, `state`, `warnings`, and `orphans`. `apply` receives `{revision, generation, state}` on stdin. State has version 1, an overrides dictionary keyed by captured ID, and an additions list. Existing-row patches can change keys, description, category, command, disabled state, and supported boolean options. New bindings require a custom ID, keys, description, category, command, submap, and options.

The generated `overrides.lua` contains a JSON metadata comment and an equivalent returned Lua table. The backend checks that both representations match its canonical serialization, and refuses hand-edited data. Three-digit byte escapes prevent Lua string injection, including Unicode and control bytes in generated IDs. Commands remain data until a binding fires.

## Save transaction

1. Validate a bounded request and take a non-blocking file lock.
2. Compare managed-file revision and catalog generation with the editor's loaded snapshot.
3. Refuse pre-existing Hyprland config errors or unknown binding IDs.
4. Save an owner-only backup and syntax-check generated Lua with `luac -p`.
5. Recheck state and generation, atomically replace the managed file, and reload.
6. Require a fresh catalog generation and empty `hyprctl configerrors`.
7. On failure, restore the previous managed file and reload. Report a failed recovery separately. Do not overwrite a concurrent external edit.

Conflicts do not enter this rejection path. The UI marks overlapping named chords by scope, trigger phase, ignore-modifier/universal flags, and known device restrictions. It does not resolve all physical-code/key-symbol equivalences or non-consuming, transparent, long-press interactions. Warning absence is not proof that a shortcut is unique on every layout.

## Keymap transfer contract

Both hosts share the same portable map format, `omarchy-keybindings-map` version 1. The envelope contains `format`, `version`, `name`, `producer`, `overrides`, and `additions`. Producer has `app: "firstpick.keybindings"` and an app version string. See the validated [example map](tests/fixtures/example-v1.keymap.json).

Each override contains `target` and `patch`. The patch reuses the existing state validators. The target contains `kind`, `path`, `occurrence`, `keys`, `submap`, `description`, `options`, `action`, and `command`. Source kind is `omarchy`, `config`, or `unknown`; paths are relative to the corresponding source root, or empty for unknown sources. Action is `command` with its original command text, or `opaque` with a null command. Additions reuse the existing fields with document-local IDs. Custom commands and descriptions remain unredacted and can contain private data.

The Lua bridge adds only `{kind, path, occurrence}` portable metadata to catalog rows. Existing IDs, callbacks, managed-state version and serialization are unchanged. The codec constructs descriptors from local catalog fields rather than treating imported provenance or IDs as authority. Auto-matching requires one exact compatible descriptor, ignoring duplicate occurrence for ambiguity detection. Multiple matches require manual selection. Manual matches must retain submap and native/device restrictions. Opaque actions always refer to the receiving machine's callback; their implementation cannot be compared.

Merge combines unrelated patch fields and requires explicit choices for conflicts, including individual boolean options. Custom additions match by content and occurrence count, not imported ID. This preserves intentional duplicates and makes repeated imports idempotent. Replace builds editor state from accepted map entries, restores base bindings when old overrides disappear, and never replaces the underlying configuration. It needs separate consent, with another acknowledgment for skipped entries in a partial replacement.

Backend snapshots include `exportDirectory`, derived from the same settings root as `overrides.lua` with an `exports` child. QML uses this authoritative value for both dialogs rather than duplicating environment-variable rules.

Backend JSON/stdin actions:

- `list-maps` accepts `{directory}`, with an empty string meaning the shared default. It returns the resolved directory, existence flag, valid file metadata and excluded-candidate count. Each row carries a content digest that selection supplies to `preview-import`. It does not read commands into the UI list, change drafts, create directories or invoke desktop commands.
- `export-check` accepts revision, generation, draft state, absolute path, map name and source `saved` or `staged`. It returns counts, a destination identity, and a preview fingerprint without writing.
- `export-map` accepts the same request plus the checked destination identity and fingerprint. It recomputes the map and rejects a changed destination or draft before writing.
- `preview-import` accepts revision, generation, draft state, absolute path, mode, resolutions and `file`, initially null. It returns candidate state, entries, effective before/after values, imported references, removals, warnings, blocked/skipped counts, a file digest, and a preview fingerprint.
- `stage-import` adds `preview`, `confirmReplace`, and `confirmPartial` to the import request. It recomputes the preview and rejects stale or unresolved results. It does not persist or reload anything. QML installs the returned state as a draft and keeps a one-level import undo.
- `apply` remains the existing activation transaction. New response types never replace the loaded snapshot. Apply input JSON also uses the stricter decoder.

Resolutions use `override-N` or `addition-N` entry keys and may contain `skip`, `target`, `fields`, or `allowSubmap`. Field decisions are `local` or `import`; option paths use `options.FLAG`. The file digest is supplied on subsequent resolution requests so choices cannot carry over to changed content. Stage fingerprints additionally bind the file identity, catalog generation, managed revision, draft and resulting preview.

Map files, transfer requests and responses are bounded to 2,000,000 bytes; collections are bounded to 5,000 entries and JSON nesting to 20 levels. Unknown structural fields/versions, duplicate object keys and non-finite numbers are rejected. Generated state must also fit the existing managed-file limit. Preview expansion can hit the response limit before the input limit; it fails clearly instead of truncating.

Export opens with a timestamped filename in the shared `exportDirectory`; it does not create directories or files on open. Save chains `export-check` and `export-map` for a new destination without another click. Existing destinations stop at explicit overwrite confirmation. The deferred continuation checks that the same preview and dialog are still active, so cancellation, invalidation or opening the picker prevents a queued write. Saved/Staged counts and privacy guidance are visible before validation. User-chosen paths survive map-name edits. A validated, consented export creates a missing default directory with mode 0700; opening or scanning the directory never creates it. Existing map and managed-state formats remain unchanged.

Import opens a nonrecursive validated directory list. The scanner considers regular `.keymap.json` files, applies the strict codec validator, and excludes invalid, unreadable, oversized and special candidates with a count. It is bounded to 5,000 directory entries, 32,000,000 attempted-read bytes, a 10-second scan deadline and the existing response-size limit. Failed reads are conservatively charged to the byte budget. Limits cause explicit failure rather than partial results. Cancellation has a distinct exception so it cannot be swallowed as an invalid file. Missing default directories produce an empty state; missing custom directories produce an error.

The browser uses a virtualized ListView, shows plain-text metadata, and clears old selections/previews when the directory changes or refreshes. No first file is automatically selected. Its `list-maps` response has explicit dispatch and participates in the existing process cancellation/deadline handling. FolderDialog allows another directory; FileDialog remains available for export destinations. Both use the installed non-native dialog backend, with text-path alternatives. Quickshell's panel interface is not a QWindow, so Qt discovers the parent through the visual item instead of an incompatible explicit parentWindow assignment. Layer keyboard exclusivity is released while the picker is open. Imported text uses plain-text controls. Cancelling a transfer or reaching its 15-second deadline terminates the backend and preserves the draft. Export may already have committed; the error directs users to inspect the destination before retrying.

IO uses bounded nonblocking regular-file reads and refuses final symlinks. Exports must end in `.keymap.json`. The only configuration-directory exception is a direct file in the dedicated exports folder; other configuration, state, backup and plugin directories remain protected. The default exports child cannot be a symlink. Its directory is created only after validation/confirmation, and may remain empty if a later IO operation fails. Temp files are owner-only, flushed and atomically committed. New files use an atomic no-clobber link. Overwrites compare inode/size/timestamps/content before confirmation and again just before replace; identity numbers travel as strings because QML numbers cannot preserve nanosecond precision. This is not a filesystem compare-and-swap against an uncooperative writer racing the final check and rename. Export to a new filename if concurrent writers are possible. Filesystem calls on stalled network mounts may also outlast process termination.

The transfer tests use temporary data and mock desktop commands. They cover format/matching rules, safe IO, freshness, duplicate imports, Merge/Replace, and the unchanged Apply rollback suite. Hidden QML tests use the real transfer backend with an isolated catalog, and a sleeping fake backend for cancellation and the actual deadline. No real shortcut command is invoked. The file picker type loads and selected-URL handling is exercised, but interactive picker navigation, screen-reader behavior and a narrow-screen visual review remain unverified.

## Checks

Requires Python 3, Node, and Lua/`luac`. When Omarchy's CLI tools are installed, `tests/run.py` also runs the manifest validator and catalog CLI smoke test; otherwise it skips them explicitly. No test installs packages.

```sh
python3 tests/run.py
```

The following also starts a separate, hidden Quickshell instance against the current Wayland session. Its copied plugin uses a fake backend, so Apply cannot touch real binding data:

```sh
python3 tests/run.py --qml
```

The unit suites contain 112 Python, 31 Node, and 16 Lua tests, 159 total. Installer tests use isolated home/config/state directories and mock all desktop commands. The offline CLI smoke test also runs the installed Omarchy add/update/remove scripts, redirects Git to a local fixture repository with network transports disabled, and exercises the real Lua bridge and backend against fake Hyprland APIs. It checks explicit setup, saved remapping across Git updates, loader detach, and removal with settings retained. No test installs or migrates the live plugin. The QML smoke test loads the actual panel with Omarchy's shared controls and inhibitor type, checks recording-to-form and reset, stages a deletion, tests JSON/stdin Apply and a rejected response, and checks inhibition timeout and cleanup. Quickshell's `PanelWindow` has no offscreen backend; the initial offscreen attempt failed, so the test uses a hidden Wayland window. A host portal app-ID warning also appears in the existing shell and does not prevent loading.

The additional hidden first-open test uses fake installer and backend executables. It verifies that cancelling does not run setup, Confirm is single-flight, a nonzero process exit cannot be treated as success even with plausible JSON, a refused setup stays visible, explicit retry works, and success loads the binding list. A second panel opens an already configured fixture without prompting. The process handler waits for exit and both output streams before processing a result; paths containing spaces are included in the fixture.

An opt-in visible test verifies real compositor inhibition, cancellation and close cleanup using a temporary panel with no writable backend and no synthetic keystrokes:

```sh
python3 tests/recording_wayland_smoke.py --visible
```

A separate visible viewport/focus regression uses 120 fixture bindings and a disabled backend:

```sh
python3 tests/staging_focus_smoke.py --visible
```

It checks scroll preservation for an edited row, following a renamed/reordered row, category/search changes, newly generated binding IDs, nonmatching conflict filters, and actual keyboard focus. Staging saves the target ID and previous scroll offset; the panel restores selection after the replacement model is laid out. Focused-row height changes trigger another visibility check because wrapped conflict text can resize after that first layout.

An optional live test saves one empty override, verifies a fresh reload, restores the original empty state, and compares all live binding descriptors except volatile Lua action IDs. It refuses to run when user overrides exist and never invokes a shortcut:

```sh
python3 tests/live_roundtrip.py --confirm-no-shortcut-changes
```

This test writes backups and reloads Hyprland twice. Do not run it as a routine unit test.

## Installation and update notes

Both hosts share locking, symlink preservation, backup locations under `~/.local/state/omarchy-keybindings/`, shortcut-signature verification, detach rollback, and copied updates through `update.py`. Standalone installs to `quickshell/keybindings-editor/`, wraps the whole `hyprland.lua` file, and asks its own instance to close via `launch.py --close` during updates without restarting other shells. Omarchy-specific notes below describe the plugin directory, `install.py setup`, the first-open prompt, and `omarchy` CLI commands.

The repository and the installed runtime now share the same root layout. The existing loader path `omarchy/plugins/firstpick.keybindings/bridge.lua` is unchanged, so copied installations do not need rewritten loader blocks or a saved-state migration. `RUNTIME_FILES` and `INSTALL_FILES` define the copied payload; source tests, Git internals, and local reports are never copied by the archive installer or updater. The MIT notice travels with copied installations.

`install.py setup` runs only from the canonical installed plugin directory. It does not copy over a catalog clone or edit its Git metadata. It acquires the same lock as Apply, rejects nonempty pre-existing settings or existing setup, saves configuration and binding snapshots, injects the existing loader blocks, and requires a fresh catalog and unchanged effective shortcut descriptors after reload. It creates a launcher and leaves the plugin's enabled state unchanged.

On first open, the panel runs `install.py status`, a read-only check of the actual loader blocks. A cached catalog alone is not considered proof of setup. Fresh installations get a confirmation dialog; configured installations proceed to the binding list, including when saved overrides exist. Partial/modified hooks or orphaned state produce an error instead of a reinstall prompt. Only the dialog's Confirm action runs `install.py setup`. Cancelling does not run setup; busy buttons prevent duplicate activation, and failures remain visible without automatic retry.

Panel-launched Python commands use `-B` to avoid bytecode writes into the watched plugin directory. Setup does not chmod that directory or rescan the running panel; both could interfere with its own setup process. Archive installation still rescans after copying files. The installer does not restart Hyprland or applications; it reloads Hyprland configuration.

`install.py install` performs copied installation using the explicit payload, configures the loader, and enables the plugin. Both setup modes preserve user-owned configuration symlinks and report failed rollback reloads. They refuse unfamiliar configurations and concurrent edits rather than guessing. They are intentionally not general-purpose merge or reinstallation tools.

`update.py` remains for copied installations, including older versions. It preserves saved state, backs up deployed files, validates and compares effective bindings, and restarts the shell. Failure tests cover restoration of the previous payload. It refuses Git-managed installations before invoking any desktop command. Catalog Git updates instead use Omarchy's updater; that tool validates the manifest but does not run this loader setup or compare effective bindings. Users must back up, review, reload, and check errors as described in the README. No automatic Git conversion or background updater is provided.

Detach backs up and removes the exact loader blocks, disables the plugin, reloads, and removes only the matching launcher. It leaves plugin files and saved choices in place. Omarchy's removal command must run only after detach succeeds; deleting the clone first does not detach the loader. Config changes made during detach or a failed reload are not blindly overwritten.

Historical version 0.2.1 installation evidence covered 211 live bindings and preserved user config symlinks. Version 0.2.2 packaging/setup is tested with isolated fixtures and a hidden QML instance, not a live reinstall. Shell caches previously required a restart after runtime updates; the README retains that instruction.

## Limits and review status

- Runtime-only bindings created after config loading are not inventoried, and their IPC-only changes are not part of the managed-file revision check. Reloading may remove those runtime-only changes.
- Arbitrary Lua source editing, legacy `.conf` configs, and inherited submap/device reassignment are outside this version.
- Live create/delete/remap actions that alter real shortcuts, multi-monitor interaction, small-screen rendering, and full keyboard-only dialog navigation were not exercised on the user's desktop. Model and bridge fixtures cover the corresponding data operations where implemented.
- Setup, copied updates, and uninstall were tested in isolated fixtures, including reload failures and rollback. Catalog add/update/remove was tested offline with the real CLI scripts and a fake compositor. These are not live-desktop migration tests.
- Actual physical keypress delivery was not automated. Pure key-event fixtures and hidden QML tests cover translation/form behavior; the visible Wayland test verifies real inhibition, cancel and close without pressing a real shortcut.
- This prerelease has not had an independent code review.

## Release checks

### AppImage

On x86-64 Linux, run `bash packaging/build-appimage.sh dist`. The build needs Bash, Python 3, curl, tar, and standard Unix tools. It verifies the downloaded build tool and AppImage runtime and packages the same payload as the standalone source installer. Keep the runtime binary, source revision, and checksums in sync when updating the pinned runtime.

Run `python3 tests/appimage_smoke.py dist/hyprland-keybindings-0.4.3-x86_64.AppImage` against the built file. The test runs the real installer and Lua bridge with isolated Hyprland and Quickshell fixtures. It checks first-run preflight, cancellation, repeat launch, rollback and retry, handoff to the installed editor, and the explicit lifecycle commands across separate AppImage invocations.

After the release checks pass, commit the release tree and tag the version in `manifest.json`. Push the commit and tag, then create a GitHub release draft using the matching changelog section. Attach the `.AppImage`, its `.sha256` file, and the AppImage runtime sources archive. Check the uploaded asset names and digest before publishing. Download the published AppImage and checksum again and verify them.

### Earlier release checks

Version 0.2.1 passed the original 73 unit tests and hidden QML smoke test. Version 0.2.2 adds isolated setup/update/removal regressions and an offline catalog CLI integration test. Version 0.2.3 adds read-only startup-status regressions and the first-open confirmation QML smoke test. Run `python3 tests/run.py --qml` to execute the full check sequence, including root `omarchy plugin validate .`. Checks target Omarchy 4, Hyprland 0.56.2, and Quickshell 0.3.1; they do not establish compatibility with other releases. Live roundtrip and visible tests were not rerun for the catalog change, and the live plugin installation was not modified.

Version 0.3.0 adds portable map import/export, one-click export, and the shared exports-directory browser. The full check sequence passes 159 unit tests plus four hidden QML checks and isolated packaging/catalog checks. The feature build was also deployed through the backed-up copied-install updater: saved settings remained byte-identical, all deployed files matched the source payload, effective shortcut descriptors were unchanged, and Hyprland reported no configuration errors. Real imported commands were not invoked. The release version metadata does not add a state migration.

Two implementation workers and two independent reviews were explicitly waived for the import/export feature; self-review is not independent review. Physical file/folder-picker navigation and full accessibility/visual review remain unverified. The existing screenshot predates the transfer controls.

Internal planning notes and local diagnostic reports are not part of the published repository.
