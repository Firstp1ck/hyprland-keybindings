# Development and verification

## Scope

Native Omarchy shell panel, plugin ID `firstpick.keybindings`. The implementation targets the installed Omarchy 4 / Hyprland 0.56.2 Lua APIs. It has no downloaded dependencies, daemon, network service, or command-preview execution.

## Files and contracts

| File | Responsibility |
| --- | --- |
| `plugin/Keybindings.qml` | Native themed panel, edit form, staging, confirmation dialogs, backend transport |
| `plugin/Model.js` | Immutable edits, system-default reset, inferred categories, sorting, search, advisory conflicts |
| `plugin/Recorder.js` | Key translation and recording states, modifier/repeat handling, release draining and cancellation |
| `plugin/bridge.lua` | Capture normal binding registration, retain callbacks, rebuild changed chord groups, export catalog |
| `plugin/backend.py` | Strict data validation, quoted Lua generation, locking, revision checks, backups, atomic writes and reload/rollback |
| `install.py` | Backed-up installation, user-owned symlink preservation, no-shortcut-change check, detach |
| `update.py` | Draft-aware, backed-up plugin updates with saved-state and shortcut preservation checks |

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

## Checks

Requires Python 3, Node, Lua/luac, and Omarchy's manifest validator. No test installs packages.

```sh
python3 tests/run.py
```

The following also starts a separate, hidden Quickshell instance against the current Wayland session. Its copied plugin uses a fake backend, so Apply cannot touch real binding data:

```sh
python3 tests/run.py --qml
```

The pure suites contain 27 Python, 31 Node, and 15 Lua tests, 73 total. The QML smoke test loads the actual panel with Omarchy's shared controls and inhibitor type, checks recording-to-form and reset, stages a deletion, tests JSON/stdin Apply and a rejected response, and checks inhibition timeout and cleanup. Quickshell's `PanelWindow` has no offscreen backend; the initial offscreen attempt failed, so the test uses a hidden Wayland window. A host portal app-ID warning also appears in the existing shell and does not prevent loading.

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

Installation was verified against 211 live bindings, with all 211 captured and no changes to effective shortcut descriptors. Both `hyprland.lua` and `shell.json` symlinks remained intact. No existing branch was switched.

The current installer is deliberately conservative: it will not overwrite divergent plugin code or active hooks. It can resume a failed initial installation only when copied code matches and managed settings are empty. Updates use `python3 update.py`. It refuses an editor left open with drafts, takes the same save lock, backs up the installed plugin and managed state, deploys dependencies before the QML entrypoint, reloads and compares current bindings, checks saved-state bytes, then restarts the shell. Failed updates attempt to restore previous plugin files without overwriting concurrent changes. Its success path was verified live; failure branches were not fault-injected. There is no automatic background updater.

Omarchy's plugin watcher did not invalidate cached QML types during this session. The entrypoint was renamed from `Panel.qml` to `Keybindings.qml` while testing, then the shell was restarted to verify the final code. Hyprland and applications remained running. The obsolete initial panel is retained only with local install backup evidence, not as an active plugin entrypoint.

## Limits and review status

- Runtime-only bindings created after config loading are not inventoried, and their IPC-only changes are not part of the managed-file revision check. Reloading may remove those runtime-only changes.
- Arbitrary Lua source editing, legacy `.conf` configs, and inherited submap/device reassignment are outside this version.
- Live create/delete/remap actions that alter real shortcuts, multi-monitor interaction, small-screen rendering, and full keyboard-only dialog navigation were not exercised on the user's desktop. Model and bridge fixtures cover the corresponding data operations where implemented.
- Uninstall was tested as an exact loader-text round trip, not executed on the installed desktop.
- Actual physical keypress delivery was not automated. Pure key-event fixtures and hidden QML tests cover translation/form behavior; the visible Wayland test verifies real inhibition, cancel and close without pressing a real shortcut.
- This prerelease has not had an independent code review.

## Release checks

Version 0.2.1 passed 27 Python tests, 31 Node tests, 15 Lua bridge tests, Lua syntax validation, Omarchy manifest validation, and the hidden Wayland QML smoke test on Omarchy 4, Hyprland 0.56.2, and Quickshell 0.3.1. These checks do not establish compatibility with other releases. The live roundtrip and visible tests were not rerun for publication; existing user bindings were left unchanged.

Internal planning notes and local diagnostic reports are not part of the published repository.
