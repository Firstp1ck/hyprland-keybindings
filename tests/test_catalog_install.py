"""Isolated installer/update tests. Every desktop command is a fixture, not IPC."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("catalog_installer", ROOT / "install.py")
i = importlib.util.module_from_spec(spec)
spec.loader.exec_module(i)
with mock.patch.dict("sys.modules", {"install": i}):
    spec = importlib.util.spec_from_file_location("catalog_updater", ROOT / "update.py")
    u = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(u)

CONFIG = '''-- personal configuration
dofile((os.getenv("OMARCHY_PATH") or "/usr/share/omarchy") .. "/default/hypr/bootstrap.lua")
require("default.hypr.omarchy")
require("hypr.bindings")
'''


class CatalogInstallationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="keybindings-setup-test-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.config, self.state, self.data = [self.home / name for name in ("config", "state", "data")]
        self.main = self.config / "hypr/hyprland.lua"
        self.shell = self.config / "omarchy/shell.json"
        self.destination = self.config / "omarchy/plugins" / i.PLUGIN_ID
        self.managed = self.config / "hypr/keybindings-editor"
        self.launcher = self.data / "applications/omarchy-keybindings.desktop"
        self.catalog = self.state / "omarchy-keybindings/catalog.json"
        self.main.parent.mkdir(parents=True)
        self.shell.parent.mkdir(parents=True)
        self.main.write_text(CONFIG)
        self.shell.write_text('{"plugins": [], "version": 1}\n')
        self.env = {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.config),
                    "XDG_STATE_HOME": str(self.state), "XDG_DATA_HOME": str(self.data)}
        for patch in (mock.patch.dict(os.environ, self.env), mock.patch.object(Path, "home", return_value=self.home),
                      mock.patch.object(i.backend, "run", side_effect=self.run_command),
                      mock.patch.object(i.shutil, "which", return_value="fixture-command"),
                      mock.patch.object(u.time, "sleep"), contextlib.redirect_stdout(io.StringIO())):
            self.enterContext(patch)
        self.commands = []
        self.binds = [{"dispatcher": "__lua", "arg": "1", "key": "K", "modmask": 64, "description": "Fixture"}]
        self.reloads = 0
        self.reload_failures = 0
        self.after_reload = None
        self.failure_command = None
        self.config_errors = ""

    def write_catalog(self, rows=None):
        self.catalog.parent.mkdir(parents=True, exist_ok=True)
        self.catalog.write_text(json.dumps({"version": 1, "generation": str(self.reloads),
            "rows": rows if rows is not None else [{"id": "fixture", "keys": "SUPER + K", "system_default": True}]}))

    def run_command(self, command, **kwargs):
        self.commands.append(command)
        if command == self.failure_command:
            raise i.backend.EditorError("fixture command failed")
        if command == ["hyprctl", "configerrors"]:
            return self.config_errors
        if command == ["hyprctl", "-j", "binds"]:
            return json.dumps(self.binds)
        if command == ["hyprctl", "-j", "layers"]:
            return "{}"
        if command == ["hyprctl", "reload"]:
            self.reloads += 1
            if self.reload_failures:
                self.reload_failures -= 1
                raise i.backend.EditorError("fixture reload failed")
            if i.START in self.main.read_text():
                self.write_catalog()
            if self.after_reload:
                self.after_reload()
            return "ok"
        if command == ["omarchy", "plugin", "enable", i.PLUGIN_ID]:
            self.shell.write_text(json.dumps({"plugins": [{"id": i.PLUGIN_ID}], "version": 1}))
        return ""

    def clone_fixture(self, git=True):
        self.destination.mkdir(parents=True)
        for name, raw in i.payload(ROOT).items():
            (self.destination / name).parent.mkdir(parents=True, exist_ok=True)
            (self.destination / name).write_bytes(raw)
        if git:
            (self.destination / ".git").mkdir()
            (self.destination / ".git/HEAD").write_text("ref: refs/heads/main\n")
        self.enterContext(mock.patch.object(i, "ROOT", self.destination))

    def setup_loader(self):
        i.install(setup_only=True)

    def saved_state(self):
        self.managed.mkdir(parents=True, exist_ok=True)
        state = {"version": 1, "overrides": {"fixture": {"keys": "SUPER + J"}}, "additions": []}
        raw = i.backend.serialize(state)
        (self.managed / "overrides.lua").write_bytes(raw)
        return raw

    def assert_untouched_config(self):
        self.assertEqual(self.main.read_text(), CONFIG)
        self.assertFalse(self.launcher.exists())

    def test_catalog_setup_preserves_clone_shell_and_shortcuts(self):
        self.clone_fixture()
        before = {p.name: p.read_bytes() for p in self.destination.iterdir() if p.is_file()}
        shell = self.shell.read_bytes()
        self.setup_loader()
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.destination.iterdir() if p.is_file()})
        self.assertEqual((self.destination / ".git/HEAD").read_text(), "ref: refs/heads/main\n")
        self.assertEqual(self.shell.read_bytes(), shell)
        self.assertEqual(self.main.read_text(), i.add_hooks(CONFIG))
        self.assertEqual(self.launcher.read_text(), i.desktop())
        self.assertEqual(i.backend.Store().snapshot()["state"], i.backend.EMPTY)
        backups = list((self.state / "omarchy-keybindings/install-backups").iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "hyprland.lua").read_text(), CONFIG)
        self.assertEqual((backups[0] / "shell.json").read_bytes(), shell)
        self.assertTrue(json.loads((backups[0] / "result.json").read_text())["shortcuts_unchanged"])
        self.assertNotIn(["omarchy", "plugin", "enable", i.PLUGIN_ID], self.commands)
        self.assertNotIn(["omarchy-shell", "shell", "rescanPlugins"], self.commands)

    def test_fresh_status_is_read_only(self):
        self.clone_fixture()
        before = {p.relative_to(self.home): p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        self.assertEqual(i.setup_status(), {"ok": True, "setupRequired": True})
        after = {p.relative_to(self.home): p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertFalse(self.managed.exists())
        self.assertEqual(self.commands, [])

    def test_configured_status_does_not_reinstall_saved_choices(self):
        self.clone_fixture()
        self.setup_loader()
        saved = self.saved_state()
        self.commands.clear()
        self.assertEqual(i.setup_status(), {"ok": True, "setupRequired": False})
        self.assertEqual((self.managed / "overrides.lua").read_bytes(), saved)
        self.assertEqual(self.commands, [])

    def test_status_does_not_use_cached_catalog_as_setup_evidence(self):
        self.clone_fixture()
        self.write_catalog()
        self.assertTrue(i.setup_status()["setupRequired"])
        self.assertEqual(self.commands, [])

    def test_status_rejects_partial_or_edited_loader(self):
        self.clone_fixture()
        for raw in (CONFIG + i.START, i.add_hooks(CONFIG).replace("keybindings_editor.start()", "keybindings_editor.other()")):
            with self.subTest(raw=raw):
                self.main.write_text(raw)
                with self.assertRaisesRegex(i.backend.EditorError, "hooks already exist"):
                    i.setup_status()
                self.assertEqual(self.main.read_text(), raw)
        self.assertEqual(self.commands, [])

    def test_status_refuses_orphaned_saved_choices(self):
        self.clone_fixture()
        saved = self.saved_state()
        with self.assertRaisesRegex(i.backend.EditorError, "Saved binding choices exist"):
            i.setup_status()
        self.assertEqual((self.managed / "overrides.lua").read_bytes(), saved)
        self.assertEqual(self.commands, [])

    def test_status_refuses_foreign_launcher(self):
        self.clone_fixture()
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_text("user launcher")
        with self.assertRaisesRegex(i.backend.EditorError, "existing launcher conflicts"):
            i.setup_status()
        self.assertEqual(self.launcher.read_text(), "user launcher")
        self.assertEqual(self.commands, [])

    def test_status_refuses_noninstalled_source(self):
        with self.assertRaisesRegex(i.backend.EditorError, "Open the installed plugin"):
            i.setup_status()
        self.assertFalse(self.managed.exists())
        self.assertEqual(self.commands, [])

    def test_status_refuses_managed_settings_symlink(self):
        self.clone_fixture()
        target = self.home / "other-settings"
        target.mkdir()
        self.managed.symlink_to(target)
        with self.assertRaisesRegex(i.backend.EditorError, "must not be a symlink"):
            i.setup_status()
        self.assertEqual(list(target.iterdir()), [])

    def test_setup_refuses_source_checkout(self):
        with self.assertRaisesRegex(i.backend.EditorError, "inside the installed"):
            self.setup_loader()
        self.assert_untouched_config()
        self.assertFalse(self.managed.exists())

    def test_setup_refuses_existing_saved_choices(self):
        self.clone_fixture()
        original = self.saved_state()
        with self.assertRaisesRegex(i.backend.EditorError, "not empty"):
            self.setup_loader()
        self.assertEqual((self.managed / "overrides.lua").read_bytes(), original)
        self.assert_untouched_config()

    def test_setup_refuses_existing_launcher(self):
        self.clone_fixture()
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_text("user launcher")
        with self.assertRaisesRegex(i.backend.EditorError, "launcher already"):
            self.setup_loader()
        self.assertEqual(self.launcher.read_text(), "user launcher")
        self.assertEqual(self.main.read_text(), CONFIG)

    def test_setup_refuses_repeat_without_overwriting(self):
        self.clone_fixture()
        self.setup_loader()
        main = self.main.read_bytes()
        with self.assertRaises(i.backend.EditorError):
            self.setup_loader()
        self.assertEqual(self.main.read_bytes(), main)
        self.assertEqual(self.main.read_text().count(i.START), 1)

    def test_setup_preserves_configuration_symlinks(self):
        self.clone_fixture()
        for path in (self.main, self.shell):
            target = self.home / path.name
            path.rename(target)
            path.symlink_to(target)
        self.setup_loader()
        self.assertTrue(self.main.is_symlink())
        self.assertTrue(self.shell.is_symlink())
        self.assertEqual(self.main.read_text(), i.add_hooks(CONFIG))

    def test_setup_refuses_settings_symlink(self):
        self.clone_fixture()
        target = self.home / "other-settings"
        target.mkdir()
        self.managed.symlink_to(target)
        with self.assertRaisesRegex(i.backend.EditorError, "must not be a symlink"):
            self.setup_loader()
        self.assert_untouched_config()
        self.assertEqual(list(target.iterdir()), [])

    def test_setup_takes_same_lock_as_apply(self):
        self.clone_fixture()
        with i.setup_lock(self.managed):
            with self.assertRaisesRegex(i.backend.EditorError, "operation is running"):
                self.setup_loader()
        self.assert_untouched_config()

    def test_setup_refuses_preexisting_configuration_errors(self):
        self.clone_fixture()
        self.config_errors = "fixture error"
        with self.assertRaisesRegex(i.backend.EditorError, "Fix existing"):
            self.setup_loader()
        self.assert_untouched_config()
        self.assertEqual(self.reloads, 0)

    def test_setup_reload_failure_restores_configuration(self):
        self.clone_fixture()
        self.reload_failures = 1
        with self.assertRaisesRegex(i.backend.EditorError, "restored and reloaded"):
            self.setup_loader()
        self.assert_untouched_config()
        self.assertEqual(self.reloads, 2)

    def test_setup_failed_rollback_is_reported(self):
        self.clone_fixture()
        self.reload_failures = 2
        with self.assertRaisesRegex(i.backend.EditorError, "reload failed"):
            self.setup_loader()
        self.assert_untouched_config()

    def test_setup_detects_changed_shortcut_descriptors(self):
        self.clone_fixture()
        self.after_reload = lambda: self.binds[0].update(key="J")
        with self.assertRaisesRegex(i.backend.EditorError, "effective shortcut set"):
            self.setup_loader()
        self.assert_untouched_config()

    def test_setup_rejects_stale_catalog(self):
        self.clone_fixture()
        self.write_catalog()
        stale = self.catalog.read_bytes()
        self.after_reload = lambda: self.catalog.write_bytes(stale)
        with self.assertRaisesRegex(i.backend.EditorError, "fresh catalog"):
            self.setup_loader()
        self.assert_untouched_config()

    def test_setup_rejects_incomplete_catalog(self):
        self.clone_fixture()
        self.after_reload = lambda: self.write_catalog([])
        with self.assertRaisesRegex(i.backend.EditorError, "incomplete installation"):
            self.setup_loader()
        self.assert_untouched_config()

    def test_setup_preserves_concurrent_configuration_edits(self):
        self.clone_fixture()
        def concurrent_edit():
            self.main.write_text("external edit\n")
            self.binds[0]["key"] = "J"
        self.after_reload = concurrent_edit
        with self.assertRaisesRegex(i.backend.EditorError, "not overwritten"):
            self.setup_loader()
        self.assertEqual(self.main.read_text(), "external edit\n")

    def test_setup_detects_concurrent_edit_even_when_shortcuts_match(self):
        self.clone_fixture()
        self.after_reload = lambda: self.main.write_text("external edit")
        with self.assertRaisesRegex(i.backend.EditorError, "not overwritten"):
            self.setup_loader()
        self.assertEqual(self.main.read_text(), "external edit")
        self.assertFalse(self.launcher.exists())

    def test_late_setup_failure_removes_created_launcher(self):
        self.clone_fixture()
        self.failure_command = ["update-desktop-database", str(self.launcher.parent)]
        with self.assertRaisesRegex(i.backend.EditorError, "restored and reloaded"):
            self.setup_loader()
        self.assert_untouched_config()

    def test_archive_install_copies_only_distribution_files(self):
        i.install()
        self.assertEqual({str(p.relative_to(self.destination)) for p in self.destination.rglob("*") if p.is_file()}, set(i.INSTALL_FILES))
        self.assertFalse((self.destination / ".git").exists())
        self.assertTrue((self.destination / "LICENSE").is_file())
        self.assertEqual(self.main.read_text(), i.add_hooks(CONFIG))
        self.assertIn(["omarchy", "plugin", "enable", i.PLUGIN_ID], self.commands)

    def test_late_archive_failure_restores_shell_settings(self):
        shell = self.shell.read_bytes()
        self.failure_command = ["update-desktop-database", str(self.launcher.parent)]
        with self.assertRaises(i.backend.EditorError):
            i.install()
        self.assert_untouched_config()
        self.assertEqual(self.shell.read_bytes(), shell)

    def test_detach_keeps_saved_choices_and_clone(self):
        self.clone_fixture()
        self.setup_loader()
        saved = self.saved_state()
        i.uninstall()
        self.assert_untouched_config()
        self.assertEqual((self.managed / "overrides.lua").read_bytes(), saved)
        self.assertTrue((self.destination / ".git/HEAD").is_file())
        self.assertTrue(list(self.catalog.parent.glob("before-detach-*.lua")))

    def test_detach_reload_failure_restores_loader(self):
        self.clone_fixture()
        self.setup_loader()
        self.reload_failures = 1
        with self.assertRaisesRegex(i.backend.EditorError, "Original loader restored"):
            i.uninstall()
        self.assertEqual(self.main.read_text(), i.add_hooks(CONFIG))
        self.assertTrue(self.launcher.exists())

    def test_detach_failed_rollback_is_reported(self):
        self.clone_fixture()
        self.setup_loader()
        self.reload_failures = 2
        with self.assertRaisesRegex(i.backend.EditorError, "rollback reload failed"):
            i.uninstall()
        self.assertEqual(self.main.read_text(), i.add_hooks(CONFIG))

    def test_custom_updater_refuses_git_managed_install_before_commands(self):
        self.clone_fixture()
        with self.assertRaisesRegex(i.backend.EditorError, "Git-managed"):
            u.main()
        self.assertEqual(self.commands, [])

    def prepare_legacy_update(self):
        self.destination.mkdir(parents=True)
        for name in i.RUNTIME_FILES:
            (self.destination / name).parent.mkdir(parents=True, exist_ok=True)
            (self.destination / name).write_bytes((ROOT / name).read_bytes())
        (self.destination / "Model.js").write_text("// old implementation fixture\n")
        self.main.write_text(i.add_hooks(CONFIG))
        saved = self.saved_state()
        self.write_catalog()
        return saved

    def test_legacy_update_keeps_saved_choices_and_hook_paths(self):
        saved = self.prepare_legacy_update()
        main = self.main.read_bytes()
        u.main()
        self.assertEqual(self.main.read_bytes(), main)
        self.assertEqual((self.managed / "overrides.lua").read_bytes(), saved)
        for name in i.INSTALL_FILES:
            self.assertEqual((self.destination / name).read_bytes(), (ROOT / name).read_bytes())
        self.assertIn(["omarchy", "restart", "shell"], self.commands)
        self.assertTrue(list(self.catalog.parent.glob("update-backups/*/overrides.lua")))

    def test_legacy_update_failure_restores_previous_payload(self):
        saved = self.prepare_legacy_update()
        before = {str(p.relative_to(self.destination)): p.read_bytes() for p in self.destination.rglob("*") if p.is_file()}
        self.reload_failures = 1
        with self.assertRaisesRegex(i.backend.EditorError, "Previous plugin restored"):
            u.main()
        self.assertEqual({str(p.relative_to(self.destination)): p.read_bytes() for p in self.destination.rglob("*") if p.is_file()}, before)
        self.assertEqual((self.managed / "overrides.lua").read_bytes(), saved)

    def test_payload_has_one_root_manifest_and_unchanged_bridge_path(self):
        self.assertEqual(json.loads((ROOT / "manifest.json").read_text())["entryPoints"]["panel"], "Keybindings.qml")
        self.assertFalse((ROOT / "plugin/manifest.json").exists())
        self.assertIn('/omarchy/plugins/firstpick.keybindings/bridge.lua', i.START)
        self.assertEqual((ROOT / "preview.png").read_bytes(), (ROOT / "assets/main-window.png").read_bytes())


if __name__ == "__main__":
    unittest.main()
