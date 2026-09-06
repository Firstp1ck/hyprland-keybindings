#!/usr/bin/env python3
"""Opt-in live save/reload test using only an empty metadata override.

No action is executed or shortcut changed. Backups are retained. Requires the
installed editor and a clean, empty override state so user edits stay untouched.
"""
import copy
import importlib.util
import json
from pathlib import Path
import sys

if sys.argv[1:] != ["--confirm-no-shortcut-changes"]:
    raise SystemExit("Pass --confirm-no-shortcut-changes to authorize a backed-up live metadata roundtrip.")
root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("installer", root / "install.py")
i = importlib.util.module_from_spec(spec); spec.loader.exec_module(i)
b = i.backend
store = b.Store()
initial = store.snapshot()
if initial["state"] != b.EMPTY: raise SystemExit("User overrides exist; live test skipped to protect them.")
before = i.signature(i.live_binds())
state = copy.deepcopy(initial["state"])
state["overrides"][initial["rows"][0]["id"]] = {}
result = None
try:
    result = store.apply({"revision": initial["revision"], "generation": initial["generation"], "state": state})
    assert result["generation"] != initial["generation"]
    assert result["state"] == state
    assert i.signature(i.live_binds()) == before, "Metadata save changed shortcuts"
finally:
    if result is not None:
        latest = store.snapshot()
        if latest["state"] != state:
            raise SystemExit("State changed externally; refusing to overwrite it during cleanup.")
        restored = store.apply({"revision": latest["revision"], "generation": latest["generation"], "state": initial["state"]})
        assert restored["state"] == initial["state"]
        assert i.signature(i.live_binds()) == before, "Metadata cleanup changed shortcuts"
        print(json.dumps({"ok": True, "save_reload_passed": True, "original_state_restored": True,
                          "shortcuts_unchanged": True, "bindings": sum(before.values())}))
