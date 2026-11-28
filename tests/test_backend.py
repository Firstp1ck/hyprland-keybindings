import copy
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("backend", ROOT / "backend.py")
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


def addition(**changes):
    row = {"id": "custom-test", "keys": "SUPER + K", "description": "Test", "category": "Custom", "command": "printf harmless", "submap": "", "options": {}}
    row.update(changes)
    return row


class KeyboardNameTests(unittest.TestCase):
    def test_real_xkb_layouts_and_main_device(self):
        devices = {"keyboards": [
            {"name": "us", "layout": "us"},
            {"name": "swiss", "layout": "ch", "variant": "de_nodeadkeys", "options": "numpad:pc", "main": True},
        ]}
        names = b.keyboard_names(devices)
        self.assertEqual(names["default"]["code:29"], "z")
        self.assertEqual(names["devices"]["us"]["code:29"], "y")
        self.assertEqual(names["default"]["code:49"], "§")
        self.assertEqual(names["default"]["code:94"], "<")
        self.assertEqual(names["default"]["code:104"], "KP_Enter")
        self.assertTrue(names["devices"]["us"]["code:87"].startswith("KP_"))

    def test_selected_layout_group(self):
        names = b.keyboard_names({"keyboards": [{"name": "multi", "layout": "us,ch", "variant": ",de_nodeadkeys", "active_layout_index": 1, "main": True}]})
        self.assertEqual(names["default"]["code:29"], "z")

    def test_optional_metadata_failure_does_not_block_editor(self):
        with mock.patch.object(b, "run", side_effect=b.EditorError("compositor unavailable")):
            self.assertEqual(b.live_keyboard_names(), {})
        with mock.patch.object(b.ctypes, "CDLL", side_effect=OSError("library unavailable")):
            with mock.patch.object(b, "run", return_value='{"keyboards": []}'):
                self.assertEqual(b.live_keyboard_names(), {})


class ValidationTests(unittest.TestCase):
    def test_modifier_order_and_alias(self):
        self.assertEqual(b.keys("shift+control+win+K"), "SUPER + CTRL + SHIFT + K")

    def test_bad_shortcuts(self):
        for value in ["", "SUPER", "SUPER + SUPER + K", "OTHER + K", "K\n", "code:999", "SUPER + x\"); os.execute('bad')", "SUPER + +", "SUPER + a,b"]:
            with self.subTest(value=value), self.assertRaises(b.EditorError): b.keys(value)

    def test_special_keys(self):
        for value in ["XF86AudioMute", "mouse:272", "SUPER + code:10", "switch:on:Lid Switch"]:
            if " " in value and value.startswith("switch"):
                with self.assertRaises(b.EditorError): b.keys(value)
            else: self.assertEqual(b.keys(value), value)

    def test_reject_invalid_state(self):
        states = [None, [], {}, {**b.EMPTY, "version": True}, {**b.EMPTY, "extra": 1}, {**b.EMPTY, "overrides": []}, {**b.EMPTY, "additions": [addition(options={"release": "yes"})]}, {**b.EMPTY, "additions": [addition(command="")]}, {**b.EMPTY, "additions": [addition(), addition()]}, {**b.EMPTY, "overrides": {"x": {"command": "hello\nworld"}}}]
        for state in states:
            with self.subTest(state=state), self.assertRaises(b.EditorError): b.validate_state(state)

    def test_state_roundtrip_and_nonexecution(self):
        state = {"version": 1, "overrides": {"source\x1fid": {"keys": "SUPER + K", "description": "Café 中文", "command": "printf '\"\\'; touch /not-executed"}}, "additions": [addition()]}
        raw = b.serialize(state)
        self.assertEqual(b.parse_state(raw), state)
        self.assertIn(b"\\031", raw)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.lua"
            path.write_bytes(raw)
            result = subprocess.run(["lua", "-e", "local s=dofile(os.getenv('STATE_FILE')); assert(s.overrides['source'..string.char(31)..'id'].description == 'Café 中文'); assert(s.additions[1].command == 'printf harmless')"], env={**os.environ, "STATE_FILE": str(path)}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_manual_lua_edit_rejected(self):
        raw = b.serialize(b.EMPTY)
        with self.assertRaises(b.EditorError): b.parse_state(raw + b"os.execute('bad')\n")
        with self.assertRaises(b.EditorError): b.parse_state(b"-- broken")

    def test_empty_state(self): self.assertEqual(b.parse_state(b""), b.EMPTY)

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, link = Path(tmp) / "target", Path(tmp) / "link"
            target.write_text("keep")
            link.symlink_to(target)
            with self.assertRaises(b.EditorError): b.atomic_write(link, b"replace")
            self.assertEqual(target.read_text(), "keep")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config, self.state_dir = self.root / "config", self.root / "state"
        self.config.mkdir(); self.state_dir.mkdir()
        self.generation = 1
        self.commands = []
        self.reload_failures = 0
        self.preexisting_error = False
        self.store = b.Store(self.config, self.state_dir, self.runner)
        b.atomic_write(self.store.path, b.serialize(b.EMPTY))
        self.catalog()

    def catalog(self):
        self.store.catalog_path.write_text(json.dumps({"version": 1, "generation": str(self.generation), "rows": [{"id": "original", "keys": "SUPER + K", "description": "Original", "options": {}, "submap": "", "source": "fixture.lua"}]}))

    def runner(self, command):
        self.commands.append(command)
        if command == ["hyprctl", "configerrors"]: return "existing error" if self.preexisting_error else ""
        if command == ["hyprctl", "reload"]:
            if self.reload_failures:
                self.reload_failures -= 1
                raise b.EditorError("simulated reload failure")
            self.generation += 1; self.catalog(); return "ok"
        if command[0] == "luac": return b.run(command)
        raise AssertionError(command)

    def request(self, state=None):
        snap = self.store.snapshot()
        return {"revision": snap["revision"], "generation": snap["generation"], "state": state or {**b.EMPTY, "additions": [addition()]}}

    def test_apply_backup_and_mode(self):
        old = self.store.path.read_bytes()
        result = self.store.apply(self.request())
        self.assertTrue(result["ok"])
        self.assertEqual(Path(result["backup"]).read_bytes(), old)
        self.assertEqual(self.store.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(result["state"]["additions"]), 1)

    def test_conflicts_do_not_block(self):
        state = {**b.EMPTY, "additions": [addition(), addition(id="custom-second")]}
        result = self.store.apply(self.request(state))
        self.assertEqual(len(result["state"]["additions"]), 2)

    def test_stale_revision(self):
        req = self.request(); req["revision"] = "old"
        with self.assertRaisesRegex(b.EditorError, "changed since"): self.store.apply(req)
        self.assertEqual(self.commands, [])

    def test_stale_generation(self):
        req = self.request(); self.generation += 1; self.catalog()
        with self.assertRaisesRegex(b.EditorError, "changed since"): self.store.apply(req)

    def test_unknown_override(self):
        req = self.request({**b.EMPTY, "overrides": {"missing": {"disabled": True}}})
        with self.assertRaisesRegex(b.EditorError, "no longer"): self.store.apply(req)

    def test_orphan_visible_and_removable(self):
        b.atomic_write(self.store.path, b.serialize({**b.EMPTY, "overrides": {"gone": {"disabled": True}}}))
        snap = self.store.snapshot()
        self.assertEqual(snap["orphans"], ["gone"])
        self.assertTrue(snap["warnings"])
        result = self.store.apply(self.request(copy.deepcopy(b.EMPTY)))
        self.assertEqual(result["orphans"], [])

    def test_preexisting_errors_do_not_write(self):
        old = self.store.path.read_bytes(); self.preexisting_error = True
        with self.assertRaisesRegex(b.EditorError, "already has"): self.store.apply(self.request())
        self.assertEqual(self.store.path.read_bytes(), old)

    def test_failed_reload_rolls_back(self):
        old = self.store.path.read_bytes(); self.reload_failures = 1
        with self.assertRaisesRegex(b.EditorError, "was rolled back"): self.store.apply(self.request())
        self.assertEqual(self.store.path.read_bytes(), old)
        self.assertEqual(self.commands.count(["hyprctl", "reload"]), 2)

    def test_failed_rollback_is_reported(self):
        old = self.store.path.read_bytes(); self.reload_failures = 2
        with self.assertRaisesRegex(b.EditorError, "rollback reload failed"): self.store.apply(self.request())
        self.assertEqual(self.store.path.read_bytes(), old)

    def test_lock_contention(self):
        with (self.config / ".lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(b.EditorError, "Another editor"): self.store.apply(self.request())

    def test_noop_does_not_reload(self):
        self.store.apply(self.request(copy.deepcopy(b.EMPTY)))
        self.assertNotIn(["hyprctl", "reload"], self.commands)

    def test_external_write_during_reload_not_overwritten(self):
        runner = self.store.runner
        def racing(command):
            if command == ["hyprctl", "reload"]:
                self.store.path.write_bytes(b"external edit")
                raise b.EditorError("raced")
            return runner(command)
        self.store.runner = racing
        with self.assertRaisesRegex(b.EditorError, "not overwritten"): self.store.apply(self.request())
        self.assertEqual(self.store.path.read_bytes(), b"external edit")

    def test_missing_catalog(self):
        self.store.catalog_path.unlink()
        with self.assertRaisesRegex(b.EditorError, "Missing"): self.store.snapshot()


if __name__ == "__main__": unittest.main()
