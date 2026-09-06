#!/usr/bin/env python3
"""Install or detach the user-owned Omarchy keybinding editor. No root needed."""
from __future__ import annotations
import argparse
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
spec = importlib.util.spec_from_file_location("backend", ROOT / "plugin/backend.py")
backend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backend)
PLUGIN_ID = "firstpick.keybindings"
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


def install():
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
    if destination.is_symlink() or launcher.exists():
        raise backend.EditorError("Plugin symlink or launcher already exists. Refusing to overwrite it.")
    if destination.exists():
        expected = {p.name: p.read_bytes() for p in (ROOT / "plugin").iterdir() if p.is_file()}
        actual = {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()}
        if expected != actual:
            raise backend.EditorError("Installed plugin differs from this project. Refusing to overwrite it.")
    if managed.is_symlink() or (managed.exists() and backend.parse_state(backend.read_bounded(managed / "overrides.lua")) != backend.EMPTY):
        raise backend.EditorError("Existing managed state is not empty. Inspect it before installing.")
    original = backend.read_bounded(main)
    patched = add_hooks(original.decode()).encode()
    if backend.run(["hyprctl", "configerrors"]): raise backend.EditorError("Fix existing Hyprland configuration errors first.")
    before = live_binds()
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    backup = catalog_dir / "install-backups" / stamp
    backup.mkdir(parents=True, mode=0o700)
    catalog_dir.chmod(0o700)
    backend.atomic_write(backup / "hyprland.lua", original)
    backend.atomic_write(backup / "shell.json", backend.read_bounded(shell))
    backend.atomic_write(backup / "bindings-before.json", json.dumps(before).encode())
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        shutil.copytree(ROOT / "plugin", destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    destination.chmod(0o700)
    managed.mkdir(mode=0o700, exist_ok=True)
    if not (managed / "overrides.lua").exists():
        backend.atomic_write(managed / "overrides.lua", backend.serialize(backend.EMPTY))
    backend.run(["omarchy", "plugin", "validate", str(destination)])
    changed = False
    try:
        if config_target(logical_main) != main or backend.read_bounded(main) != original:
            raise backend.EditorError("hyprland.lua changed during installation. No loader was written.")
        backend.atomic_write(main, patched)
        changed = True
        reload_clean()
        after = live_binds()
        if signature(before) != signature(after): raise backend.EditorError("Installation changed the effective shortcut set.")
        snapshot = backend.Store().snapshot()
        if len(snapshot["rows"]) != len(before):
            raise backend.EditorError(f"Catalog captured {len(snapshot['rows'])} of {len(before)} bindings. Refusing an incomplete installation.")
        backend.run(["omarchy-shell", "shell", "rescanPlugins"])
        backend.run(["omarchy", "plugin", "enable", PLUGIN_ID])
        launcher.parent.mkdir(parents=True, exist_ok=True)
        backend.atomic_write(launcher, DESKTOP.encode())
        if shutil.which("update-desktop-database"):
            backend.run(["update-desktop-database", str(launcher.parent)])
        result = {"ok": True, "plugin": str(destination), "backup": str(backup), "bindings_before": len(before), "bindings_after": len(after), "captured": len(snapshot["rows"]), "shortcuts_unchanged": True, "launcher": str(launcher)}
        backend.atomic_write(backup / "result.json", json.dumps(result, indent=2).encode())
        print(json.dumps(result, indent=2))
    except Exception as exc:
        recovery = ""
        if changed and backend.read_bounded(main) == patched:
            backend.atomic_write(main, original)
            try: reload_clean(); recovery = " Original configuration restored and reloaded."
            except Exception as rollback: recovery = f" Original file restored, but reload failed: {rollback}."
        elif changed: recovery = " Config changed externally and was not overwritten."
        raise backend.EditorError(f"Installation failed: {exc}.{recovery} Backup: {backup}. Plugin files were retained for inspection.") from exc


def uninstall():
    config, state, data = paths()
    main = config_target(config / "hypr/hyprland.lua")
    old = backend.read_bounded(main)
    new = remove_hooks(old.decode()).encode()
    backup = state / "omarchy-keybindings" / ("before-detach-" + time.strftime("%Y%m%d-%H%M%S") + ".lua")
    backend.atomic_write(backup, old)
    backend.run(["omarchy", "plugin", "disable", PLUGIN_ID])
    if backend.read_bounded(main) != old: raise backend.EditorError("hyprland.lua changed during detach. No loader removed.")
    backend.atomic_write(main, new)
    try: reload_clean()
    except Exception:
        if backend.read_bounded(main) == new:
            backend.atomic_write(main, old)
            reload_clean()
        raise
    launcher = data / "applications/omarchy-keybindings.desktop"
    if launcher.exists() and backend.read_bounded(launcher) == DESKTOP.encode(): launcher.unlink()
    print("Loader detached and plugin disabled. Plugin files, overrides, and backups were retained.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "uninstall"])
    args = parser.parse_args()
    os.umask(0o077)
    try:
        install() if args.action == "install" else uninstall()
        return 0
    except (backend.EditorError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__": sys.exit(main())
