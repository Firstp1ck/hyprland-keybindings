#!/usr/bin/env python3
"""Install or detach the user-owned Hyprland keybinding editor. No root needed."""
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
RUNTIME_FILES = ("manifest.json", "Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js", "backend.py", "keymap.py", "bridge.lua", "shell.qml", "launch.py", "icon.svg",
                 "Commons/qmldir", "Commons/Color.qml", "Commons/Style.qml",
                 "Ui/qmldir", "Ui/Button.qml", "Ui/TextField.qml", "Ui/Dropdown.qml")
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


STANDALONE_START = START.replace('/omarchy/plugins/firstpick.keybindings/bridge.lua',
                                 '/quickshell/keybindings-editor/bridge.lua')


def destination_path(mode="omarchy"):
    config, _, _ = paths()
    if mode not in {"omarchy", "standalone"}:
        raise backend.EditorError("Host mode must be omarchy or standalone.")
    return config / ("quickshell/keybindings-editor" if mode == "standalone" else "omarchy/plugins/" + PLUGIN_ID)


def desktop(mode="omarchy"):
    icon = str(destination_path(mode) / "icon.svg").replace("\\", "\\\\")
    return stock_icon_desktop(mode).replace("Icon=input-keyboard", "Icon=" + icon)


def stock_icon_desktop(mode="omarchy"):
    """The launcher entry of version 0.4.2 and earlier, which used a stock icon."""
    if mode == "omarchy":
        return DESKTOP
    command = str(destination_path(mode) / "launch.py")
    command = command.replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return DESKTOP.replace("Exec=omarchy-shell shell toggle firstpick.keybindings",
                           'Exec=python3 -B "' + command + '"')


def owns_launcher(launcher, mode="omarchy"):
    if launcher.is_symlink() or not launcher.is_file():
        return False
    return backend.read_bounded(launcher) in {desktop(mode).encode(), stock_icon_desktop(mode).encode()}


def selected_mode(value="auto"):
    if value != "auto":
        destination_path(value)
        return value
    for mode in ("omarchy", "standalone"):
        destination = destination_path(mode)
        if not destination.is_symlink() and ROOT == destination.resolve():
            return mode
    return "omarchy" if shutil.which("omarchy") else "standalone"


def add_hooks(raw, mode="omarchy"):
    if "firstpick.keybindings" in raw:
        raise backend.EditorError("Keybinding hooks already exist. Refusing to add duplicates.")
    if mode == "standalone":
        return STANDALONE_START + "\n\n" + raw + "\n\n" + FINISH + "\n"
    destination_path(mode)
    anchor = re.compile(r'^dofile\([^\n]*["\']/default/hypr/bootstrap\.lua["\'][^\n]*\)\s*$', re.M)
    matches = list(anchor.finditer(raw))
    if len(matches) != 1:
        raise backend.EditorError("Expected one Omarchy bootstrap call. Configure the loader manually for this custom setup.")
    position = matches[0].end()
    return raw[:position] + "\n\n" + START + raw[position:] + "\n\n" + FINISH + "\n"


def remove_hooks(raw, mode="omarchy"):
    if mode == "standalone":
        prefix, suffix = STANDALONE_START + "\n\n", "\n\n" + FINISH + "\n"
        if not raw.startswith(prefix) or not raw.endswith(suffix) or raw.count(STANDALONE_START) != 1 or raw.count(FINISH) != 1:
            raise backend.EditorError("Loader blocks were changed or are missing; remove them manually rather than guessing.")
        return raw[len(prefix):-len(suffix)]
    destination_path(mode)
    if raw.count(START) != 1 or raw.count(FINISH) != 1:
        raise backend.EditorError("Loader blocks were changed or are missing; remove them manually rather than guessing.")
    return raw.replace("\n\n" + START, "", 1).replace("\n\n" + FINISH + "\n", "", 1)


def live_binds():
    rows = json.loads(backend.run(["hyprctl", "-j", "binds"]))
    if not isinstance(rows, list) or not rows: raise backend.EditorError("Hyprland returned no bindings.")
    return rows


def signature(rows):
    result = Counter()
    for row in rows:
        stable = row.copy()
        dispatcher = stable.get("dispatcher", "")
        # Lua registry IDs and function addresses change across Hyprland reloads.
        if re.fullmatch(r"function: 0x[0-9a-fA-F]+", dispatcher):
            stable["dispatcher"] = "__lua"
            stable.pop("arg", None)
        elif dispatcher == "__lua" or (
            re.fullmatch(r"HL\.Dispatcher\([^()]+\)", dispatcher)
            and str(stable.get("arg", "")).isdecimal()
        ):
            stable.pop("arg", None)
        result[json.dumps(stable, sort_keys=True)] += 1
    return result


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


def reject_payload_symlinks(root):
    for name in INSTALL_FILES:
        relative = Path(name)
        for component in (root, root / relative, *(root / parent for parent in relative.parents if parent != Path("."))):
            if component.is_symlink():
                raise backend.EditorError(f"Distribution paths must not be symlinks: {component}")


def payload(root=ROOT):
    reject_payload_symlinks(root)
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


def setup_status(mode="omarchy"):
    """Read-only first-open check. A stale catalog is not proof of setup."""
    config, _, data = paths()
    destination = destination_path(mode)
    if destination.is_symlink() or ROOT != destination.resolve():
        raise backend.EditorError("Open the installed plugin, not a separate source checkout, to configure the loader.")
    raw = backend.read_bounded(config_target(config / "hypr/hyprland.lua")).decode()
    start = STANDALONE_START if mode == "standalone" else START
    if raw.count(start) == 1 and raw.count(FINISH) == 1 and raw.index(start) < raw.index(FINISH):
        return {"ok": True, "setupRequired": False}
    # Reject partial/edited hooks and unfamiliar bootstrap layouts before offering setup.
    add_hooks(raw, mode)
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


def install(setup_only=False, mode="omarchy"):
    config, _, _ = paths()
    destination = destination_path(mode)
    if setup_only and (destination.is_symlink() or ROOT != destination.resolve()):
        raise backend.EditorError("Run setup using install.py inside the installed plugin directory, after omarchy plugin add.")
    with setup_lock(config / "hypr/keybindings-editor"):
        _install(setup_only, mode)


def prepare_install(setup_only, mode):
    config, _, data = paths()
    main = config_target(config / "hypr/hyprland.lua")
    destination = destination_path(mode)
    managed = config / "hypr/keybindings-editor"
    launcher = data / "applications/omarchy-keybindings.desktop"
    commands = ("python3", "lua", "luac", "hyprctl", "qs")
    if mode == "omarchy": commands += ("omarchy", "omarchy-shell")
    for command in commands:
        if not shutil.which(command): raise backend.EditorError(f"Required command not installed: {command}")
    if destination.is_symlink() or launcher.exists() or launcher.is_symlink():
        raise backend.EditorError("Plugin symlink or launcher already exists. Refusing to overwrite it.")
    if managed.is_symlink():
        raise backend.EditorError("Managed settings directory must not be a symlink.")
    source_files = payload(ROOT)
    if destination.exists() and not setup_only:
        if (destination / ".git").exists():
            raise backend.EditorError("Git-managed plugin already exists. Run its install.py setup, not install.")
        actual = {str(p.relative_to(destination)): p.read_bytes() for p in destination.rglob("*") if p.is_file() and not p.is_symlink()}
        if source_files != actual or any(p.is_symlink() for p in destination.rglob("*")):
            raise backend.EditorError("Installed plugin differs from this project. Use update.py for a copied installation.")
    if backend.parse_state(backend.read_bounded(managed / "overrides.lua", missing=True)) != backend.EMPTY:
        raise backend.EditorError("Existing managed state is not empty. Inspect it before setup; saved bindings were not changed.")
    original = backend.read_bounded(main)
    patched = add_hooks(original.decode(), mode).encode()
    if backend.run(["hyprctl", "configerrors"]): raise backend.EditorError("Fix existing Hyprland configuration errors first.")
    before = live_binds()
    return main, original, patched, source_files, before


def _install(setup_only, mode="omarchy"):
    main, original, patched, source_files, before = prepare_install(setup_only, mode)
    config, state, data = paths()
    logical_main = config / "hypr/hyprland.lua"
    shell = config / "omarchy/shell.json"
    destination = destination_path(mode)
    managed = config / "hypr/keybindings-editor"
    catalog_dir = state / "omarchy-keybindings"
    launcher = data / "applications/omarchy-keybindings.desktop"
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    backup = catalog_dir / "install-backups" / stamp
    backup.mkdir(parents=True, mode=0o700)
    catalog_dir.chmod(0o700)
    backend.atomic_write(backup / "hyprland.lua", original)
    shell_target = config_target(shell) if mode == "omarchy" else None
    original_shell = backend.read_bounded(shell_target) if shell_target else None
    if shell_target: backend.atomic_write(backup / "shell.json", original_shell)
    backend.atomic_write(backup / "bindings-before.json", json.dumps(before).encode())
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        destination.mkdir(mode=0o700)
        for name, raw in source_files.items():
            (destination / name).parent.mkdir(parents=True, exist_ok=True)
            backend.atomic_write(destination / name, raw)
    if not setup_only:
        destination.chmod(0o700)
    managed.mkdir(mode=0o700, exist_ok=True)
    if not (managed / "overrides.lua").exists():
        backend.atomic_write(managed / "overrides.lua", backend.serialize(backend.EMPTY))
    if mode == "omarchy": backend.run(["omarchy", "plugin", "validate", str(destination)])
    backend.run(["luac", "-p", str(destination / "bridge.lua")])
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
        if not setup_only and mode == "omarchy":
            backend.run(["omarchy-shell", "shell", "rescanPlugins"])
            if config_target(shell) != shell_target or backend.read_bounded(shell_target) != original_shell:
                raise backend.EditorError("shell.json changed during installation; refusing to enable the plugin.")
            backend.run(["omarchy", "plugin", "enable", PLUGIN_ID])
            shell_after_enable = backend.read_bounded(shell_target)
        launcher.parent.mkdir(parents=True, exist_ok=True)
        if launcher.exists() or launcher.is_symlink():
            raise backend.EditorError("Launcher appeared during setup; refusing to overwrite it.")
        backend.atomic_write(launcher, desktop(mode).encode())
        launcher_written = True
        if shutil.which("update-desktop-database"):
            backend.run(["update-desktop-database", str(launcher.parent)])
        result = {"ok": True, "mode": "setup" if setup_only else "install", "plugin": str(destination), "backup": str(backup), "bindings_before": len(before), "bindings_after": len(after), "captured": len(snapshot["rows"]), "shortcuts_unchanged": True, "launcher": str(launcher)}
        backend.atomic_write(backup / "result.json", json.dumps(result, indent=2).encode())
        print(json.dumps(result, indent=2))
    except Exception as exc:
        recovery = ""
        if launcher_written and not launcher.is_symlink() and backend.read_bounded(launcher, missing=True) == desktop(mode).encode():
            launcher.unlink()
        if shell_after_enable is not None and config_target(shell) == shell_target and backend.read_bounded(shell_target) == shell_after_enable:
            backend.atomic_write(shell_target, original_shell)
        if changed and backend.read_bounded(main) == patched:
            backend.atomic_write(main, original)
            try: reload_clean(); recovery = " Original configuration restored and reloaded."
            except Exception as rollback: recovery = f" Original file restored, but reload failed: {rollback}."
        elif changed: recovery = " Config changed externally and was not overwritten."
        raise backend.EditorError(f"Installation failed: {exc}.{recovery} Backup: {backup}. Plugin files were retained for inspection.") from exc


def uninstall(mode="omarchy"):
    config, _, _ = paths()
    with setup_lock(config / "hypr/keybindings-editor"):
        _uninstall(mode)


def _uninstall(mode="omarchy"):
    config, state, data = paths()
    logical_main = config / "hypr/hyprland.lua"
    main = config_target(logical_main)
    old = backend.read_bounded(main)
    new = remove_hooks(old.decode(), mode).encode()
    backup = state / "omarchy-keybindings" / ("before-detach-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8] + ".lua")
    backup.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    backend.atomic_write(backup, old)
    if mode == "omarchy": backend.run(["omarchy", "plugin", "disable", PLUGIN_ID])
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
    if owns_launcher(launcher, mode): launcher.unlink()
    print("Loader detached. Plugin files, overrides, and backups were retained.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "status", "setup", "uninstall"],
                        help="install a copy, check setup without changes, set up an installed plugin, or detach its loader")
    parser.add_argument("--mode", choices=["auto", "omarchy", "standalone"], default="auto")
    parser.add_argument("--first-run", action="store_true", help="check whether the bundled standalone editor can install")
    args = parser.parse_args()
    if args.first_run and (args.action != "status" or args.mode != "standalone"):
        parser.error("--first-run requires status --mode standalone")
    os.umask(0o077)
    try:
        mode = selected_mode(args.mode)
        if args.first_run:
            prepare_install(False, mode)
            print(json.dumps({"ok": True, "setupRequired": True}))
        elif args.action == "status": print(json.dumps(setup_status(mode)))
        elif args.action == "uninstall": uninstall(mode)
        else: install(setup_only=args.action == "setup", mode=mode)
        return 0
    except (backend.EditorError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__": sys.exit(main())
