# Omarchy keybinding editor

Browse Hyprland shortcuts by category, change existing bindings, and create or delete bindings in an Omarchy-themed panel.

Version 0.2.1 is a prerelease tested on Omarchy 4 with Hyprland 0.56.2 and Quickshell 0.3.1. Older `.conf`-based setups are not supported. This is a community plugin, not an official Omarchy component.

## Main Window

![Omarchy keybinding editor with category navigation, shortcut rows, search, and a shared-shortcut warning](assets/main-window.png)

Browse categories in the left sidebar or use the warning button next to search to find shared shortcuts. The panel follows your Omarchy theme.

## What you can do

- Search descriptions, shortcuts, categories, commands, and source names.
- Change a shortcut while keeping its original action, or record the combination you want.
- Reset an Omarchy-provided binding to its system-default shortcut, action, behavior, and category.
- Create a shortcut for a shell command, or replace an existing action with a command.
- Set a category and common behavior flags such as repeat or on-release.
- Delete custom bindings, disable inherited bindings, and restore originals.
- See shared-shortcut warnings without being prevented from saving.

## Open

After installation, find **Keybinding editor** in your application launcher, or run:

```sh
omarchy-shell shell toggle firstpick.keybindings
```

1. Choose a category or search for a binding.
2. Click a binding, or choose **New binding**.
3. Choose **Record shortcut**, wait for **Press your shortcut**, then press and release the combination. You can also type a shortcut such as `SUPER + SHIFT + K`.
4. Choose **Stage changes**.
5. Review the staged changes, then choose **Apply changes**.

After staging, the main list keeps the binding selected, visible, and keyboard-focused instead of returning to the top. Filters are preserved unless they would hide the edited binding.

Nothing is applied until step 5. Deletion and **Reset to system default** also remain staged until Apply. The editor shows the default shortcut for Omarchy-provided bindings; user-created bindings have no system default. Reset removes this editor's overrides, not hand-authored changes elsewhere in your config. Shared shortcuts may run more than one action, and some existing overlaps are intentional.

While recording, bare Escape or **Cancel recording** cancels without changing the field. Modified Escape can be recorded. The recorder waits until keys are released and stops on timeout, lost inhibition, or close. It requests compositor shortcut inhibition, but reserved or inhibition-bypass shortcuts may still run. Do not record destructive shortcuts just to test the editor.

Only enter shell commands you trust. The editor never runs a command as a preview, but Hyprland runs it when its shortcut is triggered. Keeping the original action is the safest choice when you only want to move a shortcut.

## Install

Requires a running Omarchy shell, Hyprland with Lua configuration, Python 3, Lua, and `luac`. The `omarchy`, `omarchy-shell`, `hyprctl`, and `qs` commands must be available. Installation runs as your normal user and does not install system packages.

The installer backs up your configuration, adds a loader, enables the user plugin, and creates an application-launcher entry. It verifies that installation leaves your current shortcuts unchanged. It preserves user-owned config symlinks within your home directory and refuses unfamiliar configurations rather than guessing.

Download and extract the **Source code** archive from the [v0.2.1 release](https://github.com/Firstp1ck/omarchy-keybindings/releases/tag/v0.2.1). Open a terminal in the extracted directory, review the installer, then run:

```sh
python3 install.py install
```

Do not install by copying only `plugin/`. The installer also sets up the Hyprland loader needed to read and save your bindings.

## Update

Download and extract the version you want from [Releases](https://github.com/Firstp1ck/omarchy-keybindings/releases). Save or discard any drafts and close the editor, then run this from the newly extracted directory:

```sh
python3 update.py
```

This backs up the installed plugin, preserves saved bindings, verifies that shortcuts are unchanged, and restarts only Omarchy's shell to avoid stale QML caches. Hyprland and applications stay running.

## Backups and recovery

- Binding-save backups: `~/.config/hypr/keybindings-editor/backups/`
- Installation backups: `~/.local/state/omarchy-keybindings/install-backups/`
- Plugin-update backups: `~/.local/state/omarchy-keybindings/update-backups/`
- Managed settings: `~/.config/hypr/keybindings-editor/overrides.lua`

Failed Apply operations restore the previous managed settings and attempt another reload. Any failed rollback reload is reported in the panel. Do not edit the managed settings file by hand. Use **Restore original** for a binding, or **Discard / reload** for unsaved changes.

To detach the loader and disable the plugin:

```sh
python3 install.py uninstall
```

This returns bindings to the underlying configuration and removes the editor's launcher entry. It keeps plugin files, saved settings, and backups for recovery.

## Limits

- The catalog covers bindings declared while your configuration loads. Later runtime-only bindings are not inventoried. Reload Hyprland to refresh the configuration catalog.
- Conflict checks compare key names, modifiers, trigger phases, submaps, and available device metadata. Physical keycodes versus symbol aliases and multiple keyboard layouts still need a manual check.
- Recording covers keyboard keys. Enter mouse bindings and AltGr/group-switch combinations manually. Unrecognized or shifted punctuation may use a physical keycode when available.
- Existing Lua actions are preserved, not editable as arbitrary Lua source. New actions use shell commands. Existing submaps and device-specific options are preserved; inherited bindings cannot be moved between submaps in this version.
- If source changes make an override stale, the editor warns and offers to remove it.
- If plugin code appears unchanged after an update, save pending edits before running `omarchy restart shell`. This restarts the bar and shell panels, not Hyprland or applications.

## Support

Report bugs through [GitHub Issues](https://github.com/Firstp1ck/omarchy-keybindings/issues). Include your Omarchy, Hyprland, and Quickshell versions and steps to reproduce. Remove private commands and paths before sharing configuration or screenshots.

For implementation details, checks, and testing limits, see [DEVELOPMENT.md](DEVELOPMENT.md).

## License

[MIT](LICENSE). Omarchy, Hyprland, and Quickshell are separate projects with their own licenses.
