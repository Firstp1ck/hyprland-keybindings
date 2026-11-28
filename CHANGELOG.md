# Changelog

## 0.4.0

- Add standalone Quickshell support for Lua-based Hyprland, including EndeavourOS, without Omarchy commands or shell modules.
- Add standalone installation, launcher, update and detach paths with the existing backup and shortcut-preservation checks.
- Keep the Omarchy plugin host, theme, loader path and saved settings compatible.
- Name and categorize bindings without descriptions using command and native dispatcher metadata, without changing saved binding identities.
- Keep the main list's scrollbar visible while its content overflows.
- Unify search across displayed titles, keybinds and sections, with word prefixes, key aliases, interchangeable spaces/`+`, stable results while typing separators, a Clear button and a result count.
- Display readable key and mouse-button names, with layout-aware physical keycodes and raw codes preserved for editing and saved maps.
- Run core and hidden QML checks without requiring an Omarchy installation; report unavailable catalog checks explicitly.

## 0.3.0

- Export saved or staged keybind maps as portable `.keymap.json` files. Save to a timestamped default filename in one click, or choose another destination.
- Share a default import/export folder at `~/.config/hypr/keybindings-editor/exports/`, respecting `XDG_CONFIG_HOME`. Create it on the first successful export, not when browsing.
- Browse validated maps in a selected directory, with filenames, map names and binding counts. Refresh or choose another directory without changing bindings.
- Preview imports with Merge or Replace, resolve conflicting fields and unmatched actions, and undo an import before the next draft edit, reload or Apply.
- Preserve intentional duplicate actions and make repeated imports idempotent. Existing Lua callbacks remain on the receiving machine rather than being copied or executed as configuration.
- Reject malformed or oversized maps, stale previews, unsafe destinations and changed files. Existing exports require overwrite confirmation. Transfers support cancellation and timeouts.

Existing saved settings remain compatible. Import stays staged until Apply; Replace affects only editor customizations, not underlying Lua configuration. Old exports are not moved automatically. Review imported commands before applying them.

The new shared folder is the only configuration-directory exception for exports. Other configuration, backup, state and plugin paths remain protected. Physical picker navigation and complete accessibility/visual review have not been verified.
