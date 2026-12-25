#!/usr/bin/env python3
"""Deploy this project's plugin with backups; never modify saved binding choices."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import time
import uuid
import install as installer

b = installer.backend

def editor_visible(mode):
    if mode == "standalone":
        clients = json.loads(b.run(["hyprctl", "-j", "clients"]))
        if any(client.get("initialClass") == "quickshell.keybindings" for client in clients):
            return True
    # Older standalone installs and the Omarchy plugin use a layer surface.
    layers = json.loads(b.run(["hyprctl", "-j", "layers"]))
    return any(row.get("namespace") == "omarchy-keybinding-editor"
               for monitor in layers.values() for rows in monitor["levels"].values() for row in rows)


def main(mode="omarchy"):
    os.umask(0o077)
    config, state, data = installer.paths()
    destination = installer.destination_path(mode)
    if not destination.is_dir() or destination.is_symlink():
        raise b.EditorError("Expected an installed, non-symlink user plugin directory.")
    if (destination / ".git").exists():
        raise b.EditorError("This plugin is Git-managed. Use omarchy plugin update firstpick.keybindings, then reload/check Hyprland as documented in the README.")
    installer.reject_payload_symlinks(destination)
    source_files = installer.payload(installer.ROOT)
    if mode == "omarchy": b.run(["omarchy", "plugin", "validate", str(installer.ROOT)])
    b.run(["luac", "-p", str(installer.ROOT / "bridge.lua")])
    if mode == "omarchy": b.run(["omarchy-shell", "shell", "hide", installer.PLUGIN_ID])
    else: b.run(["python3", "-B", str(destination / "launch.py"), "--close"])
    time.sleep(0.2)
    if editor_visible(mode):
        raise b.EditorError("Close the editor after saving or discarding its drafts, then retry the update.")
    store = b.Store()
    fd = os.open(store.config / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc: raise b.EditorError("An Apply operation is running. Retry after it finishes.") from exc
        if b.run(["hyprctl", "configerrors"]): raise b.EditorError("Fix existing configuration errors first.")
        original_state = b.read_bounded(store.path)
        before = installer.live_binds()
        stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
        backup = state / "omarchy-keybindings/update-backups" / stamp
        backup.mkdir(parents=True, mode=0o700)
        shutil.copytree(destination, backup / "plugin", ignore=shutil.ignore_patterns("__pycache__"))
        b.atomic_write(backup / "overrides.lua", original_state)
        b.atomic_write(backup / "bindings-before.json", json.dumps(before).encode())
        launcher = data / "applications/omarchy-keybindings.desktop"
        entry = installer.desktop(mode).encode()
        old_entry = b.read_bounded(launcher) if installer.owns_launcher(launcher, mode) else entry
        if old_entry != entry: b.atomic_write(backup / launcher.name, old_entry)
        deployed = {}
        try:
            for name in sorted(source_files, key=lambda name: (name in {"Keybindings.qml", "manifest.json"}, name)):
                target = destination / name
                old = b.read_bounded(target) if target.exists() else None
                new = source_files[name]
                if old == new: continue
                target.parent.mkdir(parents=True, exist_ok=True)
                b.atomic_write(target, new)
                deployed[name] = (old, new)
            installer.reload_clean()
            after = installer.live_binds()
            if installer.signature(before) != installer.signature(after):
                raise b.EditorError("Update changed the current shortcut set.")
            if b.read_bounded(store.path) != original_state:
                raise b.EditorError("Saved state changed externally during update; it will not be overwritten.")
            if old_entry != entry and installer.owns_launcher(launcher, mode): b.atomic_write(launcher, entry)
            snapshot = store.snapshot()
            if mode == "omarchy": b.run(["omarchy", "restart", "shell"], timeout=30)
            result = {"ok": True, "backup": str(backup), "bindings": len(after),
                      "system_defaults": sum(row.get("system_default") is True for row in snapshot["rows"]),
                      "shortcuts_unchanged": True, "saved_state_unchanged": True}
            b.atomic_write(backup / "result.json", json.dumps(result, indent=2).encode())
            print(json.dumps(result, indent=2))
        except Exception as exc:
            skipped = []
            for name, (old, new) in deployed.items():
                target = destination / name
                if b.read_bounded(target, missing=True) != new:
                    skipped.append(name); continue
                if old is None: target.unlink()
                else: b.atomic_write(target, old)
            if old_entry != entry and installer.owns_launcher(launcher, mode): b.atomic_write(launcher, old_entry)
            try:
                installer.reload_clean()
                if mode == "omarchy": b.run(["omarchy", "restart", "shell"], timeout=30)
                recovery = "Previous plugin restored and reloaded."
            except Exception as rollback:
                recovery = "Rollback reload failed: " + str(rollback)
            if skipped: recovery += " Concurrent edits were preserved in: " + ", ".join(skipped)
            raise b.EditorError(f"Update failed: {exc}. {recovery} Backup: {backup}") from exc

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["auto", "omarchy", "standalone"], default="auto")
    args = parser.parse_args()
    try: main(installer.selected_mode(args.mode))
    except (b.EditorError, OSError, ValueError) as exc:
        raise SystemExit(str(exc))
