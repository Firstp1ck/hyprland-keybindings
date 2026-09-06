import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_backend import b, addition
from test_keymap import row


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "settings"; self.config.mkdir()
        self.state = self.root / "state"; self.state.mkdir()
        self.calls = []
        self.store = b.Store(self.config, self.state, lambda args: self.calls.append(args))
        self.store.path.write_bytes(b.serialize(b.EMPTY))
        self.store.catalog_path.write_text(json.dumps({"version": 1, "generation": "g", "rows": [row()]}))
        self.codec = b.keymap.Codec(b.validate_state, b.text, b.keys, b.FLAGS)
        self.document = self.codec.export({**b.EMPTY, "additions": [addition()]}, [row()], "Daily map", "1")
        self.default = self.config / "exports"

    def put(self, name="daily.keymap.json", directory=None, document=None):
        directory = directory or self.default
        directory.mkdir(exist_ok=True)
        path = directory / name
        path.write_bytes(b.keymap.encoded(document or self.document))
        return path

    def listing(self, directory=""):
        return self.store.list_maps({"directory": str(directory)})

    def export_request(self, path=None, **changes):
        snap = self.store.snapshot()
        return {"revision": snap["revision"], "generation": snap["generation"], "state": copy.deepcopy(b.EMPTY),
            "path": str(path or self.default / "new.keymap.json"), "name": "Export", "source": "saved", **changes}

    def test_snapshot_authoritative_default_and_missing_listing_read_only(self):
        self.assertEqual(self.store.snapshot()["exportDirectory"], str(self.default))
        before = set(self.root.rglob("*"))
        listing = self.listing()
        self.assertEqual(listing["directory"], str(self.default))
        self.assertFalse(listing["exists"])
        self.assertEqual(listing["files"], [])
        self.assertEqual(set(self.root.rglob("*")), before)
        self.assertEqual(self.calls, [])

    def test_only_valid_regular_maps_are_listed_sorted(self):
        first = self.put("Café spaces.keymap.json")
        self.put("a.keymap.json")
        (self.default / "invalid.keymap.json").write_text('{"version":1,"version":2}')
        bad = {**self.document, "version": 99}
        self.put("future.keymap.json", document=bad)
        self.put("other.json")
        (self.default / "folder.keymap.json").mkdir()
        (self.default / "link.keymap.json").symlink_to(first)
        os.mkfifo(self.default / "pipe.keymap.json")
        listing = self.listing()
        self.assertEqual([r["filename"] for r in listing["files"]], ["a.keymap.json", "Café spaces.keymap.json"])
        self.assertEqual(listing["skipped"], 5)
        self.assertEqual(listing["files"][0]["name"], "Daily map")
        self.assertEqual(listing["files"][0]["additions"], 1)
        self.assertNotIn("command", listing["files"][0])
        self.assertEqual(self.calls, [])

    def test_empty_and_custom_directory(self):
        other = self.root / "Other maps"; other.mkdir()
        self.assertTrue(self.listing(other)["exists"])
        self.assertEqual(self.listing(other)["files"], [])
        self.put(directory=other)
        self.assertEqual(len(self.listing(other)["files"]), 1)
        self.assertFalse(self.default.exists())

    def test_bad_and_missing_custom_directories(self):
        self.put()
        link = self.root / "link"; link.symlink_to(self.default, target_is_directory=True)
        for directory in ("relative", str(self.root / "missing"), str(link), str(self.default / "daily.keymap.json")):
            with self.subTest(directory=directory), self.assertRaises((b.EditorError, OSError)):
                self.listing(directory)
        with self.assertRaises(ValueError): self.store.list_maps({"directory": "", "extra": True})

    def test_unreadable_and_oversized_maps_excluded(self):
        path = self.put()
        (self.default / "oversize.keymap.json").write_bytes(b" " * (b.MAX_BYTES + 1))
        original = b.map_read
        def unreadable(candidate, **kwargs):
            if candidate == path: raise PermissionError("denied")
            return original(candidate, **kwargs)
        with patch.object(b, "map_read", side_effect=unreadable):
            listing = self.listing()
        self.assertEqual(listing["files"], [])
        self.assertEqual(listing["skipped"], 2)

    def test_directory_limits_fail_instead_of_returning_partial_list(self):
        self.put("a.keymap.json"); self.put("b.keymap.json")
        with patch.object(b, "MAX_DIRECTORY_ENTRIES", 1), self.assertRaisesRegex(b.EditorError, "too many"):
            self.listing()
        with patch.object(b, "MAX_DIRECTORY_BYTES", 1), self.assertRaisesRegex(b.EditorError, "too much"):
            self.listing()
        with patch.object(b, "DIRECTORY_TIMEOUT", -1), self.assertRaisesRegex(b.EditorError, "timed out"):
            self.listing()

    def test_result_size_limit_is_explicit(self):
        for name in ("a.keymap.json", "b.keymap.json", "c.keymap.json"): self.put(name)
        self.assertLess(len(b.keymap.encoded(self.document)), 600)
        with patch.object(b, "MAX_BYTES", 600), self.assertRaisesRegex(b.EditorError, "response limit"):
            self.listing()

    def test_default_respects_xdg_config_home(self):
        directory = self.root / "alternate-config"
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(directory)}):
            self.assertEqual(b.Store().export_directory(), directory / "hypr/keybindings-editor/exports")
        self.assertFalse(directory.exists())

    def test_cancel_is_not_swallowed_as_invalid_file(self):
        self.put()
        with patch.object(b, "map_read", side_effect=b.TransferCancelled("cancelled")), self.assertRaises(b.TransferCancelled):
            self.listing()

    def test_failed_reads_are_charged_to_scan_budget(self):
        self.put("a.keymap.json"); self.put("b.keymap.json")
        with patch.object(b, "MAX_DIRECTORY_BYTES", b.MAX_BYTES), patch.object(b, "map_read", side_effect=OSError("unreadable")), self.assertRaisesRegex(b.EditorError, "unreadable map data"):
            self.listing()

    def test_default_export_created_only_on_commit_and_roundtrips(self):
        request = self.export_request(state={**b.EMPTY, "additions": [addition()]}, source="staged")
        before = self.store.path.read_bytes()
        check = self.store.transfer("export-check", request)
        self.assertFalse(self.default.exists())
        self.store.transfer("export-map", {**request, "preview": check["preview"], "destination": check["destination"]})
        self.assertEqual(self.default.stat().st_mode & 0o777, 0o700)
        selected = self.listing()["files"][0]
        self.assertEqual(Path(selected["path"]).stat().st_mode & 0o777, 0o600)
        preview = self.store.transfer("preview-import", {"revision": request["revision"], "generation": "g", "state": b.EMPTY,
            "path": selected["path"], "mode": "merge", "resolutions": {}, "file": selected["file"]})
        self.assertEqual(preview["blocked"], 0)
        self.assertEqual(len(preview["state"]["additions"]), 1)
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(self.calls, [])

    def test_validation_failure_does_not_create_directory(self):
        with self.assertRaises(b.EditorError): self.store.transfer("export-check", self.export_request(name=""))
        self.assertFalse(self.default.exists())
        request = self.export_request()
        check = self.store.transfer("export-check", request)
        with self.assertRaises(b.EditorError):
            self.store.transfer("export-map", {**request, "preview": "stale", "destination": check["destination"]})
        self.assertFalse(self.default.exists())

    def test_default_symlink_cannot_escape_protection(self):
        outside = self.root / "outside"; outside.mkdir()
        self.default.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(b.EditorError, "symlink"): self.listing()
        with self.assertRaisesRegex(b.EditorError, "symlink"):
            self.store.transfer("export-check", self.export_request())
        self.assertEqual(list(outside.iterdir()), [])

    def test_other_config_targets_and_nested_exports_stay_protected(self):
        self.default.mkdir(); (self.default / "nested").mkdir()
        (self.config / "backups").mkdir()
        for path in (self.config / "bad.keymap.json", self.config / "overrides.lua", self.config / "backups/bad.keymap.json", self.state / "bad.keymap.json", self.default / "nested/bad.keymap.json"):
            with self.subTest(path=path), self.assertRaises(b.EditorError):
                self.store.transfer("export-check", self.export_request(path=path))

    def test_listed_file_changed_before_selection_rejected(self):
        path = self.put()
        entry = self.listing()["files"][0]
        self.put(document={**self.document, "name": "Changed"})
        snap = self.store.snapshot()
        with self.assertRaisesRegex(b.EditorError, "changed"):
            self.store.transfer("preview-import", {"revision": snap["revision"], "generation": snap["generation"], "state": b.EMPTY,
                "path": str(path), "mode": "merge", "resolutions": {}, "file": entry["file"]})

    def test_exports_created_between_check_and_commit_not_overwritten(self):
        request = self.export_request()
        checked = self.store.transfer("export-check", request)
        self.put(name="new.keymap.json", document={**self.document, "name": "External"})
        with self.assertRaisesRegex(b.EditorError, "changed"):
            self.store.transfer("export-map", {**request, "preview": checked["preview"], "destination": checked["destination"]})
        self.assertEqual(json.loads((self.default / "new.keymap.json").read_text())["name"], "External")


if __name__ == "__main__": unittest.main()
