#!/usr/bin/env python3
"""Local JSON/stdin interface. Commands in bindings are data, never executed here."""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import signal
import subprocess
import sys
import tempfile
import time
import uuid

# Resolve the bundled module even when install.py loads this file by absolute path.
import importlib.util
_map_spec = importlib.util.spec_from_file_location("keybindings_map", Path(__file__).with_name("keymap.py"))
keymap = importlib.util.module_from_spec(_map_spec)
_map_spec.loader.exec_module(keymap)

MAX_BYTES = 2_000_000
MAX_DIRECTORY_ENTRIES = 5000
MAX_DIRECTORY_BYTES = 32_000_000
DIRECTORY_TIMEOUT = 10
FLAGS = {"locked", "release", "click", "drag", "long_press", "repeating", "non_consuming", "auto_consuming", "mouse", "transparent", "ignore_mods", "dont_inhibit", "submap_universal", "allow_input_capture"}
MODS = {"SUPER", "SHIFT", "CTRL", "ALT", "MOD2", "MOD3", "MOD5"}
ALIASES = {"CONTROL": "CTRL", "WIN": "SUPER", "LOGO": "SUPER"}
ORDER = ["SUPER", "CTRL", "ALT", "SHIFT", "MOD2", "MOD3", "MOD5"]
EMPTY = {"version": 1, "overrides": {}, "additions": []}
HEADER = "-- omarchy-keybindings-json: "


class EditorError(Exception):
    pass


class TransferCancelled(EditorError):
    pass


def keyboard_names(devices):
    """Resolve physical XKB codes using each keyboard's configured active layout."""
    lib = ctypes.CDLL("libxkbcommon.so.0")

    class Names(ctypes.Structure):
        _fields_ = [(field, ctypes.c_char_p) for field in ("rules", "model", "layout", "variant", "options")]

    pointer, uint = ctypes.c_void_p, ctypes.c_uint32
    signatures = {
        "xkb_context_new": ([ctypes.c_int], pointer),
        "xkb_context_unref": ([pointer], None),
        "xkb_keymap_new_from_names": ([pointer, ctypes.POINTER(Names), ctypes.c_int], pointer),
        "xkb_keymap_unref": ([pointer], None),
        "xkb_keymap_key_get_syms_by_level": ([pointer, uint, uint, uint, ctypes.POINTER(ctypes.POINTER(uint))], ctypes.c_int),
        "xkb_keysym_get_name": ([uint, ctypes.c_void_p, ctypes.c_size_t], ctypes.c_int),
        "xkb_keysym_to_utf32": ([uint], uint),
    }
    for name, (arguments, result) in signatures.items():
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = arguments, result
    context = lib.xkb_context_new(0)
    if not context: return {}
    result = {"default": {}, "devices": {}, "symbols": {}}
    cache = {}
    try:
        keyboards = devices.get("keyboards", [])
        for device in keyboards:
            if not device.get("layout"): continue
            fields = tuple(str(device.get(field) or "") for field, _ in Names._fields_)
            layout = max(0, int(device.get("active_layout_index", 0)))
            identity = (fields, layout)
            if identity not in cache:
                # Empty strings avoid inheriting unrelated XKB_DEFAULT_* environment values.
                names = Names(*(field.encode() for field in fields))
                keymap_ptr = lib.xkb_keymap_new_from_names(context, ctypes.byref(names), 0)
                mapping = {}
                if keymap_ptr:
                    try:
                        for code in range(8, 256):
                            syms = ctypes.POINTER(uint)()
                            if lib.xkb_keymap_key_get_syms_by_level(keymap_ptr, code, layout, 0, ctypes.byref(syms)) != 1:
                                continue
                            buffer = ctypes.create_string_buffer(128)
                            if lib.xkb_keysym_get_name(syms[0], buffer, len(buffer)) <= 0: continue
                            symbol = buffer.value.decode("ascii")
                            point = lib.xkb_keysym_to_utf32(syms[0])
                            char = chr(point) if 32 < point <= 0x10ffff else ""
                            name = char if char and char.isprintable() and not symbol.startswith("KP_") else symbol
                            mapping["code:" + str(code)] = name
                            if char and char.isprintable(): result["symbols"][symbol] = char
                    finally:
                        lib.xkb_keymap_unref(keymap_ptr)
                cache[identity] = mapping
            result["devices"][device.get("name", "")] = cache[identity]
            if device.get("main"): result["default"] = cache[identity]
        if not result["default"] and keyboards:
            result["default"] = result["devices"].get(keyboards[0].get("name", ""), {})
        return result
    finally:
        lib.xkb_context_unref(context)


def live_keyboard_names():
    try:
        return keyboard_names(json.loads(run(["hyprctl", "-j", "devices"], timeout=2)))
    except (EditorError, OSError, AttributeError, ValueError, KeyError, TypeError):
        # Optional display metadata must never block editing or Apply.
        return {}


def text(value, label, limit=4096, empty=True):
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise EditorError(f"{label} must be text without control characters, at most {limit} characters.")
    if not empty and not value.strip():
        raise EditorError(f"{label} is required.")
    return value


def keys(value):
    text(value, "Shortcut", 200, False)
    parts = [p.strip() for p in value.split("+")]
    mods = [ALIASES.get(p.upper(), p.upper()) for p in parts[:-1]]
    if any(m not in MODS for m in mods) or len(set(mods)) != len(mods):
        raise EditorError("Use modifiers such as SUPER + CTRL + SHIFT, followed by one key.")
    key = parts[-1]
    if not re.fullmatch(r"(?:[A-Za-z0-9_]+|code:[0-9]{1,3}|mouse:[0-9]{1,4}|switch:(?:on:|off:)?[A-Za-z0-9_-]+)", key):
        raise EditorError("Use an XKB key name such as Return, space, XF86AudioMute, code:10, or mouse:272.")
    if key.upper() in MODS or key.upper() in ALIASES:
        raise EditorError("A modifier alone is not a key. Use SUPER_L, SHIFT_L, or another key name.")
    if key.startswith("code:") and not 8 <= int(key[5:]) <= 255:
        raise EditorError("Keycodes must be between 8 and 255.")
    return " + ".join([m for m in ORDER if m in mods] + [key])


def validate_options(value):
    if not isinstance(value, dict) or set(value) - FLAGS:
        raise EditorError("Unknown binding option.")
    if any(type(v) is not bool for v in value.values()):
        raise EditorError("Binding flags must be booleans.")
    return value.copy()


def validate_state(value):
    if not isinstance(value, dict) or set(value) != {"version", "overrides", "additions"} or type(value["version"]) is not int or value["version"] != 1:
        raise EditorError("Unsupported editor state format.")
    overrides, additions = value["overrides"], value["additions"]
    if not isinstance(overrides, dict) or not isinstance(additions, list) or len(overrides) + len(additions) > 5000:
        raise EditorError("Invalid or oversized binding collection.")
    result = {"version": 1, "overrides": {}, "additions": []}
    for ident, patch in overrides.items():
        # IDs contain field separators generated by the bridge, not executable data.
        if not isinstance(ident, str) or not ident or len(ident) > 10000 or not isinstance(patch, dict):
            raise EditorError("Invalid binding identity or override.")
        if set(patch) - {"keys", "description", "category", "command", "disabled", "options"}:
            raise EditorError("Unknown override field.")
        checked = {}
        for name, val in patch.items():
            if name == "keys": checked[name] = keys(val)
            elif name == "options": checked[name] = validate_options(val)
            elif name == "disabled":
                if type(val) is not bool: raise EditorError("Disabled must be a boolean.")
                checked[name] = val
            else: checked[name] = text(val, name.title(), 4096 if name == "command" else 200, name == "description")
        result["overrides"][ident] = checked
    seen = set()
    for row in additions:
        required = {"id", "keys", "description", "category", "command", "submap", "options"}
        if not isinstance(row, dict) or set(row) != required:
            raise EditorError("Invalid new binding fields.")
        ident = text(row["id"], "New binding ID", 80, False)
        if not re.fullmatch(r"custom-[a-zA-Z0-9-]+", ident) or ident in seen:
            raise EditorError("Duplicate or invalid new binding ID.")
        seen.add(ident)
        submap = text(row["submap"], "Submap", 100)
        if submap and not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", submap):
            raise EditorError("Submaps use letters, numbers, underscores, hyphens, and / for nesting.")
        result["additions"].append({"id": ident, "keys": keys(row["keys"]),
            "description": text(row["description"], "Description", 200, False),
            "category": text(row["category"], "Category", 200, False),
            "command": text(row["command"], "Command", 4096, False),
            "submap": submap, "options": validate_options(row["options"])})
    return result


def lua(value):
    if value is None: return "nil"
    if type(value) is bool: return "true" if value else "false"
    if type(value) is int: return str(value)
    if isinstance(value, str):
        # Three-digit byte escapes cannot absorb a following digit.
        return '"' + ''.join(f"\\{b:03d}" if b < 32 or b >= 127 or b in (34, 92) else chr(b) for b in value.encode("utf-8")) + '"'
    if isinstance(value, list): return "{" + ",".join(lua(v) for v in value) + "}"
    if isinstance(value, dict): return "{" + ",".join("[" + lua(k) + "]=" + lua(v) for k, v in sorted(value.items())) + "}"
    raise EditorError("Unsupported Lua data value.")


def serialize(state):
    state = validate_state(state)
    return (HEADER + json.dumps(state, ensure_ascii=True, separators=(",", ":"), sort_keys=True) + "\n"
            + "-- Managed data. Use the keybinding editor; manual changes are rejected.\nreturn " + lua(state) + "\n").encode()


def parse_state(raw):
    if not raw: return json.loads(json.dumps(EMPTY))
    try:
        first = raw.decode().splitlines()[0]
        if not first.startswith(HEADER): raise ValueError("header")
        state = validate_state(json.loads(first[len(HEADER):]))
        if serialize(state) != raw:
            raise EditorError("Managed file was edited outside the editor. Restore its backup before saving.")
        return state
    except (UnicodeError, ValueError, IndexError) as exc:
        raise EditorError("Managed binding data is corrupt; no files were changed.") from exc


def read_bounded(path, missing=False):
    try:
        with path.open("rb") as file:
            raw = file.read(MAX_BYTES + 1)
    except FileNotFoundError:
        if missing: return b""
        raise EditorError(f"Missing {path}. Complete the loader setup in the README if newly installed, then reload Hyprland.")
    if len(raw) > MAX_BYTES: raise EditorError(f"File is too large: {path}")
    return raw


def revision(raw): return hashlib.sha256(raw).hexdigest()


def atomic_write(path, raw):
    if path.is_symlink(): raise EditorError(f"Refusing to replace symlink: {path}")
    fd, name = tempfile.mkstemp(prefix=".keybindings-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            os.fchmod(file.fileno(), 0o600)
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        with contextlib.suppress(FileNotFoundError): os.unlink(name)


def run(args, timeout=8):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise EditorError(f"Command failed: {args[0]}: {exc}") from exc
    if result.returncode:
        raise EditorError(f"{args[0]} exited {result.returncode}: {(result.stderr or result.stdout).strip()[:1500]}")
    return result.stdout.strip()


def map_read(path, missing=False):
    """Never block opening a FIFO, and do not follow a final-component symlink."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        if missing: return None, None
        raise EditorError("Map file is missing.")
    with os.fdopen(fd, "rb") as file:
        before = os.fstat(file.fileno())
        if not stat.S_ISREG(before.st_mode): raise EditorError("Choose a regular map file.")
        raw = file.read(MAX_BYTES + 1)
        after = os.fstat(file.fileno())
    if len(raw) > MAX_BYTES: raise EditorError("Map file exceeds the 2 MB limit.")
    # QML numbers cannot roundtrip nanosecond timestamps or large inode numbers.
    signature = lambda s: [str(v) for v in (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)]
    if signature(before) != signature(after): raise EditorError("Map file changed while reading. Try again.")
    return raw, {"stat": signature(after), "digest": revision(raw)}


def map_path(value):
    text(value, "Map path", 4096, False)
    path = Path(value)
    if not path.is_absolute() or path.suffix != ".json" or not path.name.endswith(".keymap.json"):
        raise EditorError("Choose an absolute local path ending in .keymap.json.")
    # Resolve the parent only so a final symlink cannot disappear before checking it.
    return path.parent.resolve(strict=True) / path.name


class Store:
    def __init__(self, config=None, state_dir=None, runner=run):
        home = Path.home()
        self.config = Path(config) if config else Path(os.getenv("XDG_CONFIG_HOME", home / ".config")) / "hypr/keybindings-editor"
        self.state_dir = Path(state_dir) if state_dir else Path(os.getenv("XDG_STATE_HOME", home / ".local/state")) / "omarchy-keybindings"
        self.path = self.config / "overrides.lua"
        self.catalog_path = self.state_dir / "catalog.json"
        self.runner = runner

    def export_directory(self):
        # Resolve the settings root, never the new child: an exports symlink is not trusted.
        return self.config.resolve() / "exports"

    def export_path(self, value):
        text(value, "Map path", 4096, False)
        raw = Path(value)
        if not raw.is_absolute() or not raw.name.endswith(".keymap.json"):
            raise EditorError("Choose an absolute local path ending in .keymap.json.")
        default = self.export_directory()
        anchored_parent = raw.parent.parent.resolve(strict=True) / raw.parent.name
        if anchored_parent == default:
            if default.is_symlink() or default.exists() and not default.is_dir():
                raise EditorError("The exports directory must be a real directory, not a symlink or file.")
            path = default / raw.name
        else:
            path = map_path(value)
        if path.parent == default:
            if default.is_symlink(): raise EditorError("The exports directory must not be a symlink.")
            return path
        home_config = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config")).resolve()
        protected = (self.config.resolve(), self.state_dir.resolve(), home_config, Path(__file__).resolve().parent)
        if any(path.is_relative_to(root) for root in protected):
            raise EditorError("Export to the dedicated exports folder or outside application and configuration directories.")
        return path

    def list_maps(self, request):
        keymap.fields(request, {"directory"}, "directory request")
        value = text(request["directory"], "Map directory", 4096)
        path = Path(value) if value else self.export_directory()
        if not path.is_absolute(): raise EditorError("Choose an absolute local directory.")
        if path.is_symlink(): raise EditorError("Choose a real directory, not a symlink.")
        path = path.resolve()
        result = {"ok": True, "action": "list-maps", "directory": str(path), "files": [], "skipped": 0, "exists": path.is_dir()}
        if not path.exists() and path == self.export_directory(): return result
        if not path.is_dir(): raise EditorError("Map directory is missing or is not a directory.")
        codec = keymap.Codec(validate_state, text, keys, FLAGS)
        deadline = time.monotonic() + DIRECTORY_TIMEOUT
        total = 0
        with os.scandir(path) as entries:
            for index, entry in enumerate(entries):
                if index >= MAX_DIRECTORY_ENTRIES:
                    raise EditorError("Directory has too many entries. Choose a smaller directory.")
                if time.monotonic() > deadline:
                    raise EditorError("Directory scan timed out. Choose a smaller directory.")
                if not entry.name.endswith(".keymap.json"): continue
                attempted_read = False
                size = 0
                try:
                    text(entry.name, "Map filename", 255, False)
                    if not entry.is_file(follow_symlinks=False):
                        result["skipped"] += 1
                        continue
                    size = entry.stat(follow_symlinks=False).st_size
                    if size > MAX_BYTES:
                        result["skipped"] += 1
                        continue
                    # Bound attempted reads, including files that grow or fail validation.
                    total += size
                    if total > MAX_DIRECTORY_BYTES:
                        raise OverflowError("Directory contains too much map data. Choose a smaller directory.")
                    attempted_read = True
                    raw, _ = map_read(Path(entry.path))
                    attempted_read = False
                    total += max(0, len(raw) - size)
                    if total > MAX_DIRECTORY_BYTES:
                        raise OverflowError("Directory contains too much map data. Choose a smaller directory.")
                    document = codec.validate(keymap.loads(raw))
                    result["files"].append({"filename": entry.name, "path": str(path / entry.name),
                        "name": document["name"], "producer": document["producer"],
                        "overrides": len(document["overrides"]), "additions": len(document["additions"]),
                        "file": revision(raw)})
                except TransferCancelled:
                    raise
                except OverflowError as exc:
                    raise EditorError(str(exc)) from exc
                except (EditorError, OSError, ValueError, TypeError, KeyError):
                    if attempted_read:
                        total += max(0, MAX_BYTES + 1 - size)
                        if total > MAX_DIRECTORY_BYTES:
                            raise EditorError("Directory contains too much unreadable map data. Choose a smaller directory.")
                    result["skipped"] += 1
                if time.monotonic() > deadline:
                    raise EditorError("Directory scan timed out. Choose a smaller directory.")
        result["files"].sort(key=lambda row: (row["filename"].casefold(), row["filename"]))
        if len(keymap.encoded(result)) > MAX_BYTES:
            raise EditorError("Directory list exceeds the response limit. Choose a smaller directory.")
        return result

    def catalog(self):
        try: data = json.loads(read_bounded(self.catalog_path))
        except (ValueError, UnicodeError) as exc: raise EditorError("Binding catalog is corrupt. Reload Hyprland.") from exc
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("rows"), list) or not isinstance(data.get("generation"), str):
            raise EditorError("Invalid binding catalog. Reload Hyprland.")
        return data

    def snapshot(self):
        raw = read_bounded(self.path, missing=True)
        state, catalog = parse_state(raw), self.catalog()
        warnings = []
        ids = {row["id"] for row in catalog["rows"]}
        orphans = sorted(set(state["overrides"]) - ids)
        if orphans: warnings.append(f"{len(orphans)} override(s) no longer match the configuration. Review or reset these stale overrides.")
        return {"ok": True, "revision": revision(raw), "generation": catalog["generation"],
                "rows": catalog["rows"], "state": state, "warnings": warnings, "orphans": orphans,
                "exportDirectory": str(self.export_directory())}

    def map_snapshot(self, request):
        snapshot = self.snapshot()
        if request["revision"] != snapshot["revision"] or request["generation"] != snapshot["generation"]:
            raise EditorError("Bindings changed since this preview loaded. Reload before importing or exporting.")
        return snapshot

    def transfer(self, action, request):
        common = {"revision", "generation", "state", "path"}
        importing = action in ("preview-import", "stage-import")
        extra = {"mode", "resolutions", "file"} if importing else {"name", "source"}
        if action == "stage-import": extra |= {"preview", "confirmReplace", "confirmPartial"}
        if action == "export-map": extra |= {"destination", "preview"}
        keymap.fields(request, common | extra, "map request")
        snap = self.map_snapshot(request)
        draft = validate_state(request["state"])
        codec = keymap.Codec(validate_state, text, keys, FLAGS)
        path = map_path(request["path"]) if importing else self.export_path(request["path"])
        if importing:
            raw, identity = map_read(path)
            if request["file"] is not None and request["file"] != revision(raw):
                raise EditorError("Map file changed. Start a fresh preview and review all choices again.")
            result = codec.plan(keymap.loads(raw), draft, snap["rows"], request["mode"], request["resolutions"])
            if len(serialize(result["state"])) > MAX_BYTES:
                raise EditorError("Imported state exceeds the managed-file limit.")
            result["file"] = revision(raw)
            result["preview"] = keymap.digest({"revision": snap["revision"], "generation": snap["generation"],
                "draft": draft, "file": identity, "path": str(path), "result": result})
            if action == "stage-import":
                if request["preview"] != result["preview"]:
                    raise EditorError("File, choices, or draft changed. Review a fresh preview before staging.")
                if result["blocked"]: raise EditorError("Resolve or skip blocked entries before staging.")
                if type(request["confirmReplace"]) is not bool or type(request["confirmPartial"]) is not bool:
                    raise EditorError("Invalid replacement confirmation.")
                if request["mode"] == "replace" and not request["confirmReplace"]:
                    raise EditorError("Confirm replacement of editor customizations first.")
                if request["mode"] == "replace" and result["skipped"] and not request["confirmPartial"]:
                    raise EditorError("Confirm the losses in this partial replacement first.")
            self.map_snapshot(request)
            result.update(ok=True, action=action)
            if len(keymap.encoded(result)) > MAX_BYTES: raise EditorError("Preview exceeds the response limit. Use a smaller map.")
            return result
        if request["source"] not in ("saved", "staged"): raise EditorError("Choose Saved map or Staged map.")
        state = snap["state"] if request["source"] == "saved" else draft
        if len(serialize(state)) > MAX_BYTES: raise EditorError("Exported state exceeds the managed-file limit.")
        version = json.loads(Path(__file__).with_name("manifest.json").read_text())["version"]
        document = codec.export(state, snap["rows"], request["name"], version)
        raw = keymap.encoded(document) + b"\n"
        if len(raw) > MAX_BYTES: raise EditorError("Export exceeds the file size limit.")
        _, destination = map_read(path, missing=True)
        preview = keymap.digest({"document": document, "path": str(path), "destination": destination,
            "revision": snap["revision"], "generation": snap["generation"], "draft": draft})
        result = {"ok": True, "action": action, "destination": destination, "preview": preview,
            "path": str(path), "overrides": len(document["overrides"]), "additions": len(document["additions"]),
            "disabled": sum(e["patch"].get("disabled") is True for e in document["overrides"])}
        if action == "export-check": return result
        if request["destination"] != destination or request["preview"] != preview:
            raise EditorError("Export destination or map changed. Review export again.")
        if path.parent == self.export_directory():
            # Only a validated, consented export may create this one dedicated child.
            self.map_snapshot(request)
            try: path.parent.mkdir(mode=0o700)
            except FileExistsError: pass
            if path.parent.is_symlink() or not path.parent.is_dir():
                raise EditorError("The exports directory must be a real directory.")
        # Write all data before the final checks; errors before commit leave the old file intact.
        fd, temp = tempfile.mkstemp(prefix=".keymap-export-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as file:
                os.fchmod(file.fileno(), 0o600)
                file.write(raw); file.flush(); os.fsync(file.fileno())
            self.map_snapshot(request)
            if map_read(path, missing=True)[1] != destination:
                raise EditorError("Export destination changed during save. Nothing was replaced.")
            if destination is None:
                # Atomic no-clobber commit for a new destination.
                os.link(temp, path)
            else:
                os.replace(temp, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try: os.fsync(directory)
            finally: os.close(directory)
        finally:
            with contextlib.suppress(FileNotFoundError): os.unlink(temp)
        return result

    def validate_reload(self, previous_generation):
        output = self.runner(["hyprctl", "reload"])
        if output and output != "ok": raise EditorError(f"Hyprland rejected reload: {output[:1000]}")
        deadline = time.monotonic() + 3
        while True:
            errors = self.runner(["hyprctl", "configerrors"])
            if errors.strip(): raise EditorError(f"Hyprland configuration errors: {errors[:2000]}")
            if self.catalog()["generation"] != previous_generation: return
            if time.monotonic() >= deadline: raise EditorError("The keybinding loader did not finish after reload.")
            time.sleep(0.05)

    def apply(self, request):
        if not isinstance(request, dict) or set(request) != {"revision", "generation", "state"}:
            raise EditorError("Invalid Apply request.")
        state = validate_state(request["state"])
        if not self.config.is_dir(): raise EditorError("Plugin is not installed.")
        lock_path = self.config / ".lock"
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as lock:
            try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc: raise EditorError("Another editor is saving. Try again when it finishes.") from exc
            snapshot = self.snapshot()
            if request["revision"] != snapshot["revision"] or request["generation"] != snapshot["generation"]:
                raise EditorError("Bindings changed since this editor loaded. Discard/reload, then reapply your edits.")
            old = read_bounded(self.path, missing=True)
            new = serialize(state)
            if len(new) > MAX_BYTES: raise EditorError("Managed state exceeds the file size limit.")
            ids = {row["id"] for row in snapshot["rows"]}
            existing_orphans = set(snapshot["state"]["overrides"]) - ids
            if set(state["overrides"]) - ids - existing_orphans:
                raise EditorError("An edited binding is no longer in the catalog. Reload first.")
            if self.runner(["hyprctl", "configerrors"]).strip():
                raise EditorError("Hyprland already has configuration errors. Fix them before applying bindings.")
            if new == old: return snapshot
            backup_dir = self.config / "backups"
            backup_dir.mkdir(mode=0o700, exist_ok=True)
            backup = backup_dir / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8] + ".lua")
            atomic_write(backup, old or serialize(EMPTY))
            # Verify the Lua syntax without evaluating any commands or user config.
            fd, temp = tempfile.mkstemp(suffix=".lua", dir=self.config)
            try:
                with os.fdopen(fd, "wb") as file: file.write(new)
                self.runner(["luac", "-p", temp])
            finally: os.unlink(temp)
            if read_bounded(self.path, missing=True) != old or self.catalog()["generation"] != snapshot["generation"]:
                raise EditorError("Configuration changed during validation. Nothing was applied.")
            atomic_write(self.path, new)
            try:
                self.validate_reload(snapshot["generation"])
                result = self.snapshot()
                result["backup"] = str(backup)
                return result
            except Exception as exc:
                # Never overwrite a third-party edit made while reload was running.
                if read_bounded(self.path, missing=True) != new:
                    raise EditorError(f"Apply failed: {exc}. Managed file also changed externally; not overwritten. Backup: {backup}") from exc
                atomic_write(self.path, old or serialize(EMPTY))
                try:
                    generation = self.catalog()["generation"]
                    self.validate_reload(generation)
                except Exception as rollback:
                    raise EditorError(f"Apply failed: {exc}. Previous data restored, but rollback reload failed: {rollback}. Backup: {backup}") from exc
                raise EditorError(f"Apply failed and was rolled back: {exc}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["list", "apply", "list-maps", "export-check", "export-map", "preview-import", "stage-import"])
    args = parser.parse_args()
    os.umask(0o077)
    if args.action not in ("list", "apply"):
        def cancelled(signum, frame):
            raise TransferCancelled("Transfer cancelled. Check the destination if an export had already committed.")
        signal.signal(signal.SIGTERM, cancelled)
    try:
        store = Store()
        if args.action == "list": result = store.snapshot()
        else:
            raw = sys.stdin.buffer.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES: raise EditorError("Request is too large.")
            request = keymap.loads(raw)
            if args.action == "apply": result = store.apply(request)
            elif args.action == "list-maps": result = store.list_maps(request)
            else: result = store.transfer(args.action, request)
        if args.action in ("list", "apply"): result["keyNames"] = live_keyboard_names()
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except (EditorError, OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    sys.exit(main())
