import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_backend import b, addition

k = b.keymap


def row(ident="base", **changes):
    value = {"id": ident, "keys": "SUPER + K", "description": "Terminal", "options": {},
        "submap": "", "command": "terminal", "source": "/different/root/default/hypr/apps.lua",
        "portable": {"kind": "omarchy", "path": "default/hypr/apps.lua", "occurrence": 1}}
    value.update(changes)
    return value


class MapTests(unittest.TestCase):
    def setUp(self):
        self.codec = k.Codec(b.validate_state, b.text, b.keys, b.FLAGS)
        self.rows = [row()]
        self.state = {"version": 1, "overrides": {"base": {"keys": "SUPER + J"}}, "additions": [addition()]}
        self.doc = self.codec.export(self.state, self.rows, "Daily", "0.2.3")

    def plan(self, draft=None, mode="merge", choices=None, doc=None, rows=None):
        return self.codec.plan(doc or self.doc, draft if draft is not None else b.EMPTY, rows or self.rows, mode, choices or {})

    def test_versioned_example_fixture(self):
        path = Path(__file__).parent / "fixtures/example-v1.keymap.json"
        document = self.codec.validate(k.loads(path.read_bytes()))
        self.assertEqual(self.plan(doc=document)["blocked"], 0)
        self.assertEqual(len(document["additions"]), 1)

    def test_deterministic_roundtrip(self):
        self.assertEqual(self.codec.validate(k.loads(k.encoded(self.doc))), self.doc)
        result = self.plan()
        self.assertEqual(result["state"]["overrides"], self.state["overrides"])
        self.assertEqual(result["blocked"], 0)
        self.assertNotIn(b"/different/root", k.encoded(self.doc))
        self.assertNotIn(b"custom-test", k.encoded(self.doc))

    def test_strict_json(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}', b'[' * 21 + b']' * 21, b'\xff', b'x' * (k.MAX_BYTES + 1)):
            with self.subTest(raw=raw[:30]), self.assertRaises(ValueError): k.loads(raw)
        self.assertEqual(k.loads(b'{"x":"[[[\\\""}'), {"x": '[[["'})

    def test_unknown_fields_and_versions(self):
        for changes in ({"version": True}, {"version": 2}, {"extra": 1}, {"format": "lua"}, {"additions": {}}, {"producer": {"app": "other", "version": "1"}}):
            with self.subTest(changes=changes), self.assertRaises((ValueError, b.EditorError)):
                self.codec.validate({**self.doc, **changes})

    def test_bad_targets(self):
        for changes in ({"path": "/absolute"}, {"path": "../outside"}, {"occurrence": True}, {"action": "lua"}, {"options": {"bad": []}}, {"command": "bad\ncommand"}):
            doc = copy.deepcopy(self.doc); doc["overrides"][0]["target"].update(changes)
            with self.subTest(changes=changes), self.assertRaises((ValueError, b.EditorError)): self.codec.validate(doc)

    def test_cross_machine_source_is_not_identity(self):
        result = self.plan(rows=[row("other", source="/new/root/apps.lua")])
        self.assertIn("other", result["state"]["overrides"])

    def test_changed_command_requires_manual_match(self):
        result = self.plan(rows=[row(command="different")])
        self.assertEqual(result["blocked"], 1)
        fixed = self.plan(rows=[row(command="different")], choices={"override-0": {"target": "base"}})
        self.assertEqual(fixed["blocked"], 0)

    def test_ambiguous_occurrences_never_guess(self):
        rows = [row(), row("second", portable={**row()["portable"], "occurrence": 2})]
        self.assertEqual(self.plan(rows=rows)["blocked"], 1)

    def test_native_constraints_cannot_be_manually_bypassed(self):
        result = self.plan(rows=[row(options={"device": "other"})], choices={"override-0": {"target": "base"}})
        self.assertEqual(result["blocked"], 1)

    def test_opaque_warning_and_missing_metadata(self):
        rows = [row(command=None)]
        doc = self.codec.export(self.state, rows, "Opaque", "1")
        result = self.plan(rows=rows, doc=doc)
        self.assertIn("Lua action", result["entries"][0]["warning"])
        with self.assertRaises(ValueError): self.codec.export(self.state, [row(portable=None)], "Old catalog", "1")

    def test_unknown_source_requires_manual(self):
        rows = [row(portable={"kind": "unknown", "path": "", "occurrence": 1})]
        doc = self.codec.export(self.state, rows, "Unknown", "1")
        self.assertEqual(self.plan(doc=doc, rows=rows)["blocked"], 1)
        self.assertEqual(self.plan(doc=doc, rows=rows, choices={"override-0": {"target": "base"}})["blocked"], 0)

    def test_merge_field_conflicts(self):
        draft = {"version": 1, "overrides": {"base": {"keys": "SUPER + L", "category": "Keep"}}, "additions": []}
        result = self.plan(draft)
        self.assertEqual(result["blocked"], 1)
        self.assertEqual(result["state"]["overrides"]["base"]["keys"], "SUPER + L")
        resolved = self.plan(draft, choices={"override-0": {"fields": {"keys": "import"}}})
        self.assertEqual(resolved["blocked"], 0)
        self.assertEqual(resolved["state"]["overrides"]["base"], {"keys": "SUPER + J", "category": "Keep"})

    def test_merge_option_conflicts(self):
        doc = copy.deepcopy(self.doc); doc["overrides"][0]["patch"] = {"options": {"release": True}}
        draft = {"version": 1, "overrides": {"base": {"options": {"release": False, "repeating": True}}}, "additions": []}
        result = self.plan(draft, doc=doc, choices={"override-0": {"fields": {"options.release": "local"}}})
        self.assertEqual(result["blocked"], 0)
        self.assertEqual(result["state"], draft | {"additions": result["state"]["additions"]})

    def test_idempotent_intentional_duplicates_both_modes(self):
        doc = copy.deepcopy(self.doc)
        doc["additions"].append({**doc["additions"][0], "id": "custom-second"})
        for mode in ("merge", "replace"):
            first = self.plan(mode=mode, doc=doc)
            second = self.plan(first["state"], mode=mode, doc=doc)
            self.assertEqual(first["state"], second["state"])
            self.assertEqual(len(second["state"]["additions"]), 2)

    def test_colliding_id_not_identity(self):
        draft = {"version": 1, "overrides": {}, "additions": [addition(id="custom-entry-1", command="local")]}
        result = self.plan(draft)
        self.assertEqual(len(result["state"]["additions"]), 2)
        self.assertEqual(result["state"]["additions"][0]["command"], "local")

    def test_replace_empty_removes_only_editor_state(self):
        doc = self.codec.export(b.EMPTY, self.rows, "Empty", "1")
        rows_before = copy.deepcopy(self.rows)
        result = self.plan(self.state, mode="replace", doc=doc)
        self.assertEqual(result["state"], b.EMPTY)
        self.assertEqual(len(result["removals"]), 2)
        self.assertEqual(self.rows, rows_before)
        self.assertTrue(result["removals"][0]["restored"])

    def test_skip_and_unknown_submap(self):
        doc = copy.deepcopy(self.doc); doc["additions"][0]["submap"] = "resize"
        result = self.plan(doc=doc, choices={"override-0": {"skip": True}})
        self.assertEqual((result["blocked"], result["skipped"]), (1, 1))
        result = self.plan(doc=doc, choices={"addition-0": {"allowSubmap": True}})
        self.assertEqual(result["blocked"], 0)
        self.assertEqual(result["state"]["additions"][0]["submap"], "resize")

    def test_duplicate_override_target_blocks(self):
        doc = copy.deepcopy(self.doc); doc["overrides"].append(copy.deepcopy(doc["overrides"][0]))
        self.assertEqual(self.plan(doc=doc)["blocked"], 1)

    def test_effective_preview_exposes_local_action_and_changes(self):
        result = self.plan(rows=[row(command="local-command")], choices={"override-0": {"target": "base"}})
        entry = result["entries"][0]
        self.assertEqual(entry["before"]["command"], "local-command")
        self.assertEqual(entry["after"]["command"], "local-command")
        self.assertEqual(entry["after"]["keys"], "SUPER + J")
        self.assertEqual(entry["imported"]["target"]["command"], "terminal")

    def test_invalid_resolution_fields_rejected(self):
        for choice in ({"skip": "true"}, {"fields": {"options.device": "import"}}, {"target": 7}, {"extra": True}):
            with self.subTest(choice=choice), self.assertRaises(ValueError): self.plan(choices={"override-0": choice})

    def test_stale_export_blocks(self):
        with self.assertRaisesRegex(ValueError, "stale"):
            self.codec.export({**b.EMPTY, "overrides": {"gone": {}}}, self.rows, "Stale", "1")


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "config"; self.config.mkdir()
        self.state_dir = self.root / "state"; self.state_dir.mkdir()
        self.calls = []
        self.store = b.Store(self.config, self.state_dir, lambda args: self.calls.append(args))
        self.store.path.write_bytes(b.serialize(b.EMPTY))
        self.store.catalog_path.write_text(json.dumps({"version": 1, "generation": "g1", "rows": [row()]}))
        self.path = self.root / "Café spaces.keymap.json"
        self.req = {"revision": self.store.snapshot()["revision"], "generation": "g1", "state": copy.deepcopy(b.EMPTY), "path": str(self.path)}
        self.codec = k.Codec(b.validate_state, b.text, b.keys, b.FLAGS)
        self.doc = self.codec.export({**b.EMPTY, "additions": [addition()]}, [row()], "Test", "1")

    def preview(self, **changes):
        req = {**self.req, "mode": "merge", "resolutions": {}, "file": None, **changes}
        return req, self.store.transfer("preview-import", req)

    def test_export_saved_and_staged_no_live_effects(self):
        for source, count in (("saved", 0), ("staged", 1)):
            req = {**self.req, "name": "Test", "source": source, "state": {**b.EMPTY, "additions": [addition()]}}
            check = self.store.transfer("export-check", req)
            self.store.transfer("export-map", {**req, "destination": check["destination"], "preview": check["preview"]})
            self.assertEqual(len(k.loads(self.path.read_bytes())["additions"]), count)
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.calls, [])
        self.assertEqual(b.parse_state(self.store.path.read_bytes()), b.EMPTY)

    def test_import_stage_is_read_only(self):
        self.path.write_bytes(k.encoded(self.doc))
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        req, preview = self.preview()
        result = self.store.transfer("stage-import", {**req, "preview": preview["preview"], "confirmReplace": False, "confirmPartial": False})
        self.assertEqual(len(result["state"]["additions"]), 1)
        self.assertEqual(self.calls, [])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_changed_file_draft_and_generation_reject_stage(self):
        self.path.write_bytes(k.encoded(self.doc)); req, preview = self.preview()
        stage = {**req, "preview": preview["preview"], "confirmReplace": False, "confirmPartial": False}
        with self.assertRaisesRegex(b.EditorError, "changed"):
            self.store.transfer("stage-import", {**stage, "state": {**b.EMPTY, "additions": [addition(command="changed")]}})
        self.path.write_bytes(k.encoded({**self.doc, "name": "Changed"}))
        with self.assertRaisesRegex(b.EditorError, "changed"): self.store.transfer("stage-import", stage)
        with self.assertRaisesRegex(b.EditorError, "changed"): self.preview(generation="old")

    def test_replace_and_partial_require_confirmation(self):
        self.path.write_bytes(k.encoded(self.doc))
        req, result = self.preview(mode="replace", resolutions={"addition-0": {"skip": True}})
        stage = {**req, "preview": result["preview"], "confirmReplace": False, "confirmPartial": False}
        with self.assertRaisesRegex(b.EditorError, "Confirm replacement"): self.store.transfer("stage-import", stage)
        stage["confirmReplace"] = True
        with self.assertRaisesRegex(b.EditorError, "partial"): self.store.transfer("stage-import", stage)
        self.assertEqual(self.store.transfer("stage-import", {**stage, "confirmPartial": True})["state"], b.EMPTY)

    def test_export_changed_destination(self):
        self.path.write_text("old")
        req = {**self.req, "name": "Test", "source": "saved"}
        check = self.store.transfer("export-check", req)
        self.path.write_text("external")
        with self.assertRaisesRegex(b.EditorError, "changed"):
            self.store.transfer("export-map", {**req, "destination": check["destination"], "preview": check["preview"]})
        self.assertEqual(self.path.read_text(), "external")

    def test_export_write_failure_preserves_file(self):
        self.path.write_text("old")
        req = {**self.req, "name": "Test", "source": "saved"}
        check = self.store.transfer("export-check", req)
        with patch.object(b.os, "replace", side_effect=OSError("disk failure")), self.assertRaises(OSError):
            self.store.transfer("export-map", {**req, "destination": check["destination"], "preview": check["preview"]})
        self.assertEqual(self.path.read_text(), "old")
        self.assertFalse(list(self.root.glob(".keymap-export-*")))

    def test_nonregular_and_symlink(self):
        os.mkfifo(self.path)
        with self.assertRaisesRegex(b.EditorError, "regular"): b.map_read(self.path)
        self.path.unlink(); self.path.symlink_to(self.store.path)
        with self.assertRaises(OSError): b.map_read(self.path)

    def test_protected_destination_and_bad_paths(self):
        for name in (str(self.config / "bad.keymap.json"), str(self.state_dir / "bad.keymap.json"), "relative.keymap.json", str(self.root / "other.lua")):
            with self.subTest(name=name), self.assertRaises((b.EditorError, OSError)):
                self.store.transfer("export-check", {**self.req, "path": name, "name": "Test", "source": "saved"})

    def test_choices_bound_to_file_content(self):
        self.path.write_bytes(k.encoded(self.doc)); req, first = self.preview()
        self.path.write_bytes(k.encoded({**self.doc, "name": "Different map"}))
        with self.assertRaisesRegex(b.EditorError, "fresh preview"):
            self.store.transfer("preview-import", {**req, "file": first["file"], "resolutions": {"addition-0": {"skip": True}}})

    def test_identity_survives_qml_number_precision(self):
        self.path.write_text("old")
        _, identity = b.map_read(self.path)
        self.assertTrue(all(isinstance(item, str) for item in identity["stat"]))
        self.assertEqual(json.loads(json.dumps(identity)), identity)

    def test_race_during_export_validation_preserves_destination(self):
        self.path.write_text("old")
        req = {**self.req, "name": "Test", "source": "saved"}
        check = self.store.transfer("export-check", req)
        original = self.store.map_snapshot
        count = 0
        def racing(request):
            nonlocal count
            count += 1
            if count == 2: self.path.write_text("concurrent edit")
            return original(request)
        with patch.object(self.store, "map_snapshot", side_effect=racing), self.assertRaisesRegex(b.EditorError, "changed during"):
            self.store.transfer("export-map", {**req, "destination": check["destination"], "preview": check["preview"]})
        self.assertEqual(self.path.read_text(), "concurrent edit")
        self.assertFalse(list(self.root.glob(".keymap-export-*")))

    def test_missing_input_and_invalid_payload_leave_state(self):
        with self.assertRaisesRegex(b.EditorError, "missing"): self.preview()
        self.path.write_bytes(b"return os.execute('must never run')")
        with self.assertRaises(ValueError): self.preview()
        self.assertEqual(b.parse_state(self.store.path.read_bytes()), b.EMPTY)
        self.assertEqual(self.calls, [])

    def test_new_export_no_clobber_race(self):
        req = {**self.req, "name": "Test", "source": "saved"}
        check = self.store.transfer("export-check", req)
        original = b.os.link
        def racing(source, target):
            Path(target).write_text("concurrent creation")
            original(source, target)
        with patch.object(b.os, "link", side_effect=racing), self.assertRaises(FileExistsError):
            self.store.transfer("export-map", {**req, "destination": check["destination"], "preview": check["preview"]})
        self.assertEqual(self.path.read_text(), "concurrent creation")

    def test_payload_contains_map_runtime(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("installer_maps", Path(b.__file__).with_name("install.py"))
        installer = importlib.util.module_from_spec(spec); spec.loader.exec_module(installer)
        self.assertIn("keymap.py", installer.RUNTIME_FILES)
        self.assertIn("MapTransfer.qml", installer.RUNTIME_FILES)


if __name__ == "__main__": unittest.main()
