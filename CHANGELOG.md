# Changelog

## 0.4.3

- The editor has its own icon, a keycap in the style of Quickshell Music and Calendar. You see it in the app launcher, on the AppImage and in the standalone editor's header.
- For an existing standalone installation, run the new AppImage with `update`. It keeps your saved shortcuts and gives the launcher entry the new icon. A launcher entry you edited yourself stays as it is.

## 0.4.2

- The standalone editor now has the same colors, font and flat rows as Quickshell Music, Calendar and Launcher. It uses JetBrainsMono Nerd Font when that font is installed. On Omarchy the editor keeps following your active Omarchy theme.
- Shared-shortcut warnings are yellow in the standalone editor, so you can tell them apart from errors.
- For an existing standalone installation, run the new AppImage with `update` to replace the installed copy and keep your saved shortcuts.

## 0.4.1

- Open the standalone AppImage to start setup. Press **Confirm** to back up and update `hyprland.lua` and reload Hyprland. The editor opens after setup verifies that your shortcuts stayed the same.
- Choose **Not now** to close setup without touching `hyprland.lua`. If the reload fails, the installer attempts to restore and reload your original configuration.
- For an existing standalone installation, run the new AppImage with `update` to replace the installed copy and keep your saved shortcuts.

## 0.4.0

- Run the editor on Lua-based Hyprland with Quickshell, or open it as an Omarchy plugin.
- Download the Linux x86-64 AppImage and run it with `install`. It uses the system's Quickshell, Python 3, Lua, `luac`, and `hyprctl`. Use `update` with a newer download or `uninstall` to detach the loader.
- Search titles, shortcuts and categories together. Use spaces or `+` between keys, type word prefixes, and use aliases such as `win` and `control`. The result count updates as you type.
- See names and categories for bindings without descriptions. Mouse buttons and physical keycodes display readable names while the editor keeps the original key syntax for editing and export.
- Keep the main list's scrollbar visible whenever the list overflows.

Standalone setup backs up `hyprland.lua` and checks that effective shortcuts stay the same after reload. Existing Omarchy installations can use their usual update path and keep their saved settings.

## 0.3.0

- Export saved or staged keybind maps as portable `.keymap.json` files. Save to a timestamped default filename in one click, or choose another destination.
- Share a default import/export folder at `~/.config/hypr/keybindings-editor/exports/`, respecting `XDG_CONFIG_HOME`. Create it on the first successful export, not when browsing.
- Browse validated maps in a selected directory, with filenames, map names and binding counts. Refresh or choose another directory without changing bindings.
- Preview imports with Merge or Replace, resolve conflicting fields and unmatched actions, and undo an import before the next draft edit, reload or Apply.
- Preserve intentional duplicate actions and make repeated imports idempotent. Existing Lua callbacks remain on the receiving machine rather than being copied or executed as configuration.
- Reject malformed or oversized maps, stale previews, unsafe destinations and changed files. Existing exports require overwrite confirmation. Transfers support cancellation and timeouts.

Existing saved settings remain compatible. Import stays staged until Apply; Replace affects only editor customizations, not underlying Lua configuration. Old exports are not moved automatically. Review imported commands before applying them.

The new shared folder is the only configuration-directory exception for exports. Other configuration, backup, state and plugin paths remain protected. Physical picker navigation and complete accessibility/visual review have not been verified.
