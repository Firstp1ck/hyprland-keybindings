#!/usr/bin/env python3
"""Install or detach the user-owned Omarchy keybinding editor. No root needed."""
from __future__ import annotations
import argparse
import contextlib
import fcntl
from collections import Counter
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("backend", ROOT / "backend.py")
backend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backend)
PLUGIN_ID = "firstpick.keybindings"
RUNTIME_FILES = ("manifest.json", "Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js", "backend.py", "keymap.py", "bridge.lua")
INSTALL_FILES = RUNTIME_FILES + ("install.py", "update.py", "LICENSE")
START = '''-- BEGIN firstpick.keybindings capture
local keybindings_editor
local keybindings_editor_path = (os.getenv("XDG_CONFIG_HOME") or os.getenv("HOME") .. "/.config") .. "/omarchy/plugins/firstpick.keybindings/bridge.lua"
local keybindings_editor_file = io.open(keybindings_editor_path, "r")
if keybindings_editor_file then
  keybindings_editor_file:close()
  keybindings_editor = dofile(keybindings_editor_path)
  keybindings_editor.start()
end
-- END firstpick.keybindings capture'''
FINISH = '''-- BEGIN firstpick.keybindings apply
if keybindings_editor then keybindings_editor.finish() end
-- END firstpick.keybindings apply'''
DESKTOP = '''[Desktop Entry]
Type=Application
Name=Keybinding editor
Comment=Edit Hyprland shortcuts by category
Exec=omarchy-shell shell toggle firstpick.keybindings
Icon=input-keyboard
Terminal=false
Categories=Settings;DesktopSettings;
Keywords=Omarchy;Hyprland;keyboard;shortcuts;keybindings;
X-Omarchy-Keybindings=true
'''


def add_hooks(raw):
    if "firstpick.keybindings" in raw:
        raise backend.EditorError("Keybinding hooks already exist. Refusing to add duplicates.")
    anchor = re.compile(r'^dofile\([^\n]*["\']/default/hypr/bootstrap\.lua["\'][^\n]*\)\s*$', re.M)
    matches = list(anchor.finditer(raw))
    if len(matches) != 1:
        raise backend.EditorError("Expected one Omarchy bootstrap call. Configure the loader manually for this custom setup.")
    position = matches[0].end()
    return raw[:position] + "\n\n" + START + raw[position:] + "\n\n" + FINISH + "\n"


def remove_hooks(raw):
    if raw.count(START) != 1 or raw.count(FINISH) != 1:
        raise backend.EditorError("Loader blocks were changed or are missing; remove them manually rather than guessing.")
    return raw.replace("\n\n" + START, "", 1).replace("\n\n" + FINISH + "\n", "", 1)


def live_binds():
    rows = json.loads(backend.run(["hyprctl", "-j", "binds"]))
    if not isinstance(rows, list) or not rows: raise backend.EditorError("Hyprland returned no bindings.")
    return rows


def signature(rows):
    return Counter(json.dumps({k: v for k, v in row.items() if k != "arg" or row.get("dispatcher") != "__lua"}, sort_keys=True) for row in rows)


def reload_clean():
    out = backend.run(["hyprctl", "reload"])
    if out not in ("", "ok"): raise backend.EditorError("Reload failed: " + out)
    errors = backend.run(["hyprctl", "configerrors"])
    if errors: raise backend.EditorError("Configuration errors: " + errors)


def paths():
    home = Path.home()
    config = Path(os.getenv("XDG_CONFIG_HOME", home / ".config"))
    state = Path(os.getenv("XDG_STATE_HOME", home / ".local/state"))
    data = Path(os.getenv("XDG_DATA_HOME", home / ".local/share"))
    return config, state, data


def config_target(path):
    target = path.resolve(strict=True)
    if not target.is_relative_to(Path.home()) or target.stat().st_uid != os.getuid():
        raise backend.EditorError(f"Config target must be owned by you and inside your home: {target}")
    return target


def payload(root=ROOT):
    files = {}
    for name in INSTALL_FILES:
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise backend.EditorError(f"Missing or symlinked distribution file: {path}")
        files[name] = backend.read_bounded(path)
    try:
        if json.loads(files["manifest.json"])["id"] != PLUGIN_ID:
            raise ValueError("unexpected plugin ID")
    except (ValueError, KeyError, TypeError) as exc:
        raise backend.EditorError("Distribution manifest does not identify this plugin.") from exc
    return files


@contextlib.contextmanager
def setup_lock(managed):
    if managed.is_symlink():
        raise backend.EditorError("Managed settings directory must not be a symlink.")
    managed.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(managed / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise backend.EditorError("Another setup, update, or Apply operation is running.") from exc
        yield


def setup_status():
    """Read-only first-open check. A stale catalog is not proof of setup."""
    config, _, data = paths()
    destination = config / "omarchy/plugins" / PLUGIN_ID
    if destination.is_symlink() or ROOT != destination.resolve():
        raise backend.EditorError("Open the installed plugin, not a separate source checkout, to configure the loader.")
    raw = backend.read_bounded(config_target(config / "hypr/hyprland.lua")).decode()
    if raw.count(START) == 1 and raw.count(FINISH) == 1 and raw.index(START) < raw.index(FINISH):
        return {"ok": True, "setupRequired": False}
    # Reject partial/edited hooks and unfamiliar bootstrap layouts before offering setup.
    add_hooks(raw)
    managed = config / "hypr/keybindings-editor"
    if managed.is_symlink():
        raise backend.EditorError("Managed settings directory must not be a symlink.")
    if backend.parse_state(backend.read_bounded(managed / "overrides.lua", missing=True)) != backend.EMPTY:
        raise backend.EditorError("Saved binding choices exist without an active loader. Follow the README recovery instructions; automatic setup will not overwrite them.")
    launcher = data / "applications/omarchy-keybindings.desktop"
    if launcher.exists() or launcher.is_symlink():
        raise backend.EditorError("An existing launcher conflicts with initial setup. Follow the README recovery instructions.")
    payload(ROOT)
    return {"ok": True, "setupRequired": True}


def install(setup_only=False):
    config, _, _ = paths()
    destination = config / "omarchy/plugins" / PLUGIN_ID
    if setup_only and (destination.is_symlink() or ROOT != destination.resolve()):
        raise backend.EditorError("Run setup using install.py inside the installed plugin directory, after omarchy plugin add.")
    with setup_lock(config / "hypr/keybindings-editor"):
        _install(setup_only)


def _install(setup_only):
    config, state, data = paths()
    logical_main = config / "hypr/hyprland.lua"
    main = config_target(logical_main)
    shell = config / "omarchy/shell.json"
    destination = config / "omarchy/plugins" / PLUGIN_ID
    managed = config / "hypr/keybindings-editor"
    catalog_dir = state / "omarchy-keybindings"
    launcher = data / "applications/omarchy-keybindings.desktop"
    for command in ("python3", "lua", "luac", "hyprctl", "omarchy", "omarchy-shell", "qs"):
        if not shutil.which(command): raise backend.EditorError(f"Required command not installed: {command}")
    if destination.is_symlink() or launcher.exists() or launcher.is_symlink():
        raise backend.EditorError("Plugin symlink or launcher already exists. Refusing to overwrite it.")
    source_files = payload(ROOT)
    if destination.exists() and not setup_only:
        if (destination / ".git").exists():
            raise backend.EditorError("Git-managed plugin already exists. Run its install.py setup, not install.")
        actual = {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file() and not p.is_symlink()}
        if source_files != actual or any(p.is_symlink() for p in destination.iterdir()):
            raise backend.EditorError("Installed plugin differs from this project. Use update.py for a copied installation.")
    if backend.parse_state(backend.read_bounded(managed / "overrides.lua", missing=True)) != backend.EMPTY:
        raise backend.EditorError("Existing managed state is not empty. Inspect it before setup; saved bindings were not changed.")
    original = backend.read_bounded(main)
    patched = add_hooks(original.decode()).encode()
    if backend.run(["hyprctl", "configerrors"]): raise backend.EditorError("Fix existing Hyprland configuration errors first.")
    before = live_binds()
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    backup = catalog_dir / "install-backups" / stamp
    backup.mkdir(parents=True, mode=0o700)
    catalog_dir.chmod(0o700)
    backend.atomic_write(backup / "hyprland.lua", original)
    shell_target = config_target(shell)
    original_shell = backend.read_bounded(shell_target)
    backend.atomic_write(backup / "shell.json", original_shell)
    backend.atomic_write(backup / "bindings-before.json", json.dumps(before).encode())
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        destination.mkdir(mode=0o700)
        for name, raw in source_files.items():
            backend.atomic_write(destination / name, raw)
    if not setup_only:
        destination.chmod(0o700)
    managed.mkdir(mode=0o700, exist_ok=True)
    if not (managed / "overrides.lua").exists():
        backend.atomic_write(managed / "overrides.lua", backend.serialize(backend.EMPTY))
    backend.run(["omarchy", "plugin", "validate", str(destination)])
    previous_catalog = backend.read_bounded(catalog_dir / "catalog.json", missing=True)
    changed = False
    launcher_written = False
    shell_after_enable = None
    try:
        if config_target(logical_main) != main or backend.read_bounded(main) != original:
            raise backend.EditorError("hyprland.lua changed during installation. No loader was written.")
        backend.atomic_write(main, patched)
        changed = True
        reload_clean()
        after = live_binds()
        if signature(before) != signature(after): raise backend.EditorError("Installation changed the effective shortcut set.")
        snapshot = backend.Store().snapshot()
        if backend.read_bounded(catalog_dir / "catalog.json") == previous_catalog:
            raise backend.EditorError("The loader did not produce a fresh catalog after reload.")
        if len(snapshot["rows"]) != len(before):
            raise backend.EditorError(f"Catalog captured {len(snapshot['rows'])} of {len(before)} bindings. Refusing an incomplete installation.")
        if config_target(logical_main) != main or backend.read_bounded(main) != patched:
            raise backend.EditorError("hyprland.lua changed after reload; setup was not completed.")
        # A running panel may invoke setup. Do not rescan/unload that panel.
        if not setup_only:
            backend.run(["omarchy-shell", "shell", "rescanPlugins"])
            if config_target(shell) != shell_target or backend.read_bounded(shell_target) != original_shell:
                raise backend.EditorError("shell.json changed during installation; refusing to enable the plugin.")
            backend.run(["omarchy", "plugin", "enable", PLUGIN_ID])
            shell_after_enable = backend.read_bounded(shell_target)
        launcher.parent.mkdir(parents=True, exist_ok=True)
        if launcher.exists() or launcher.is_symlink():
            raise backend.EditorError("Launcher appeared during setup; refusing to overwrite it.")
        backend.atomic_write(launcher, DESKTOP.encode())
        launcher_written = True
        if shutil.which("update-desktop-database"):
            backend.run(["update-desktop-database", str(launcher.parent)])
        result = {"ok": True, "mode": "setup" if setup_only else "install", "plugin": str(destination), "backup": str(backup), "bindings_before": len(before), "bindings_after": len(after), "captured": len(snapshot["rows"]), "shortcuts_unchanged": True, "launcher": str(launcher)}
        backend.atomic_write(backup / "result.json", json.dumps(result, indent=2).encode())
        print(json.dumps(result, indent=2))
    except Exception as exc:
        recovery = ""
        if launcher_written and not launcher.is_symlink() and backend.read_bounded(launcher, missing=True) == DESKTOP.encode():
            launcher.unlink()
        if shell_after_enable is not None and config_target(shell) == shell_target and backend.read_bounded(shell_target) == shell_after_enable:
            backend.atomic_write(shell_target, original_shell)
        if changed and backend.read_bounded(main) == patched:
            backend.atomic_write(main, original)
            try: reload_clean(); recovery = " Original configuration restored and reloaded."
            except Exception as rollback: recovery = f" Original file restored, but reload failed: {rollback}."
        elif changed: recovery = " Config changed externally and was not overwritten."
        raise backend.EditorError(f"Installation failed: {exc}.{recovery} Backup: {backup}. Plugin files were retained for inspection.") from exc


def uninstall():
    config, _, _ = paths()
    with setup_lock(config / "hypr/keybindings-editor"):
        _uninstall()


def _uninstall():
    config, state, data = paths()
    logical_main = config / "hypr/hyprland.lua"
    main = config_target(logical_main)
    old = backend.read_bounded(main)
    new = remove_hooks(old.decode()).encode()
    backup = state / "omarchy-keybindings" / ("before-detach-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8] + ".lua")
    backup.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    backend.atomic_write(backup, old)
    backend.run(["omarchy", "plugin", "disable", PLUGIN_ID])
    if config_target(logical_main) != main or backend.read_bounded(main) != old:
        raise backend.EditorError("hyprland.lua changed during detach. No loader removed.")
    backend.atomic_write(main, new)
    try: reload_clean()
    except Exception as exc:
        if backend.read_bounded(main) != new:
            raise backend.EditorError(f"Detach failed: {exc}. Config changed externally and was not overwritten. Backup: {backup}") from exc
        backend.atomic_write(main, old)
        try: reload_clean()
        except Exception as rollback:
            raise backend.EditorError(f"Detach failed: {exc}. Original file restored, but rollback reload failed: {rollback}. Backup: {backup}") from exc
        raise backend.EditorError(f"Detach failed: {exc}. Original loader restored; plugin remains disabled. Backup: {backup}") from exc
    launcher = data / "applications/omarchy-keybindings.desktop"
    if launcher.exists() and not launcher.is_symlink() and backend.read_bounded(launcher) == DESKTOP.encode(): launcher.unlink()
    print("Loader detached and plugin disabled. Plugin files, overrides, and backups were retained.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "status", "setup", "uninstall"],
                        help="install a copy, check setup without changes, set up an installed plugin, or detach its loader")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.action == "status": print(json.dumps(setup_status()))
        elif args.action == "uninstall": uninstall()
        else: install(setup_only=args.action == "setup")
        return 0
    except (backend.EditorError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__": sys.exit(main())
