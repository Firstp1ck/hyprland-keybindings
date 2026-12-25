"""Standalone lifecycle uses fixture desktop commands and isolated storage."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest import mock

import test_catalog_install as fixture

i, u = fixture.i, fixture.u
CONFIG = '-- Personal Hyprland config\nrequire("sources_lua.keybindings")\n'


class StandaloneInstallationTests(unittest.TestCase):
    def setUp(self):
        fixture.CatalogInstallationTests.setUp(self)
        self.destination = self.config / "quickshell/keybindings-editor"
        self.main.write_text(CONFIG)
        self.shell.unlink()
        self.capture = True
        self.clients = []

    def write_catalog(self):
        fixture.CatalogInstallationTests.write_catalog(self)

    def run_command(self, command, **kwargs):
        self.commands.append(command)
        if command[0].startswith("omarchy"):
            raise AssertionError("Standalone must never invoke Omarchy")
        if command == self.failure_command:
            raise i.backend.EditorError("fixture command failed")
        if command == ["hyprctl", "configerrors"]:
            return self.config_errors
        if command == ["hyprctl", "-j", "binds"]:
            return json.dumps(self.binds)
        if command == ["hyprctl", "-j", "layers"]:
            return "{}"
        if command == ["hyprctl", "-j", "clients"]:
            return json.dumps(self.clients)
        if command == ["hyprctl", "reload"]:
            self.reloads += 1
            if self.reload_failures:
                self.reload_failures -= 1
                raise i.backend.EditorError("fixture reload failed")
            if self.capture and i.STANDALONE_START in self.main.read_text():
                self.write_catalog()
            if self.after_reload:
                self.after_reload()
            return "ok"
        return ""

    def install(self):
        i.install(mode="standalone")

    def test_capture_precedes_user_modules_and_detach_is_exact(self):
        patched = i.add_hooks(CONFIG, "standalone")
        self.assertLess(patched.index("keybindings_editor.start()"), patched.index('require("sources_lua.keybindings")'))
        self.assertEqual(i.remove_hooks(patched, "standalone"), CONFIG)
        with self.assertRaises(i.backend.EditorError):
            i.remove_hooks(patched.replace("keybindings_editor.start()", "other()"), "standalone")

    def test_install_and_detach_without_omarchy_preserve_config_symlink(self):
        target = self.home / "dotfiles/hyprland.lua"
        target.parent.mkdir()
        target.write_text(CONFIG)
        self.main.unlink()
        self.main.symlink_to(target)
        self.install()
        self.assertTrue(self.main.is_symlink())
        self.assertIn("keybindings_editor.start()", target.read_text())
        self.assertIn(str(self.destination / "launch.py"), self.launcher.read_text())
        self.assertTrue((self.destination / "Commons/Color.qml").is_file())
        with mock.patch.object(i, "ROOT", self.destination):
            self.assertEqual(i.setup_status("standalone"), {"ok": True, "setupRequired": False})
        i.uninstall("standalone")
        self.assertTrue(self.main.is_symlink())
        self.assertEqual(target.read_text(), CONFIG)
        self.assertFalse(self.launcher.exists())
        self.assertTrue((self.managed / "overrides.lua").exists())

    def test_reload_failure_restores_original(self):
        self.reload_failures = 1
        with self.assertRaisesRegex(i.backend.EditorError, "restored and reloaded"):
            self.install()
        self.assertEqual(self.main.read_text(), CONFIG)
        self.assertFalse(self.launcher.exists())

    def test_missing_capture_rejects_setup_and_restores(self):
        self.capture = False
        with self.assertRaises(i.backend.EditorError):
            self.install()
        self.assertEqual(self.main.read_text(), CONFIG)

    def test_changed_shortcuts_reject_setup(self):
        self.after_reload = lambda: self.binds.append({"key": "F12", "dispatcher": "exec", "arg": "false"})
        with self.assertRaisesRegex(i.backend.EditorError, "effective shortcut set"):
            self.install()
        self.assertEqual(self.main.read_text(), CONFIG)

    def test_setup_failure_preserves_external_edit(self):
        self.after_reload = lambda: self.main.write_text("-- external edit\n")
        with self.assertRaisesRegex(i.backend.EditorError, "not overwritten"):
            self.install()
        self.assertEqual(self.main.read_text(), "-- external edit\n")

    def test_update_preserves_state_and_unrelated_shell(self):
        self.install()
        raw = fixture.CatalogInstallationTests.saved_state(self)
        (self.destination / "Model.js").write_text("// old\n")
        u.main("standalone")
        self.assertEqual((self.managed / "overrides.lua").read_bytes(), raw)
        self.assertEqual((self.destination / "Model.js").read_bytes(), (fixture.ROOT / "Model.js").read_bytes())
        self.assertFalse(self.shell.exists())

    def test_update_failure_restores_files_and_state(self):
        self.install()
        raw = fixture.CatalogInstallationTests.saved_state(self)
        old = b"// previous plugin\n"
        (self.destination / "Model.js").write_bytes(old)
        self.reload_failures = 1
        with self.assertRaisesRegex(i.backend.EditorError, "Previous plugin restored"):
            u.main("standalone")
        self.assertEqual((self.destination / "Model.js").read_bytes(), old)
        self.assertEqual((self.managed / "overrides.lua").read_bytes(), raw)

    def test_launcher_uses_the_installed_icon(self):
        self.install()
        icon = next(line for line in self.launcher.read_text().splitlines() if line.startswith("Icon="))
        self.assertEqual(Path(icon.removeprefix("Icon=")).read_bytes(), (fixture.ROOT / "icon.svg").read_bytes())

    def test_update_replaces_the_stock_icon_but_no_edited_launcher(self):
        self.install()
        old = i.stock_icon_desktop("standalone")
        for before, after in ((old, i.desktop("standalone")), (old + "NoDisplay=true\n", old + "NoDisplay=true\n")):
            self.launcher.write_text(before)
            u.main("standalone")
            self.assertEqual(self.launcher.read_text(), after)

    def test_update_failure_restores_the_launcher(self):
        self.install()
        old = i.stock_icon_desktop("standalone")
        self.launcher.write_text(old)
        written = []
        def fail(store):
            written.append(self.launcher.read_text())
            raise i.backend.EditorError("fixture snapshot failed")
        with mock.patch.object(u.b.Store, "snapshot", fail), self.assertRaisesRegex(i.backend.EditorError, "Previous plugin restored"):
            u.main("standalone")
        self.assertEqual(written, [i.desktop("standalone")])
        self.assertEqual(self.launcher.read_text(), old)

    def test_detach_removes_a_launcher_with_the_stock_icon(self):
        self.install()
        self.launcher.write_text(i.stock_icon_desktop("standalone"))
        i.uninstall("standalone")
        self.assertFalse(self.launcher.exists())

    def test_updater_refuses_pending_editor_draft_before_writing(self):
        self.install()
        self.failure_command = ["python3", "-B", str(self.destination / "launch.py"), "--close"]
        before = (self.destination / "Model.js").read_bytes()
        with self.assertRaisesRegex(i.backend.EditorError, "fixture command failed"):
            u.main("standalone")
        self.assertEqual((self.destination / "Model.js").read_bytes(), before)

    def test_updater_refuses_to_replace_a_visible_editor_window(self):
        self.install()
        self.clients = [{"initialClass": "quickshell.keybindings"}]
        before = (self.destination / "Model.js").read_bytes()
        with self.assertRaisesRegex(i.backend.EditorError, "Close the editor"):
            u.main("standalone")
        self.assertEqual((self.destination / "Model.js").read_bytes(), before)

    def test_unknown_mode_rejected(self):
        with self.assertRaises(i.backend.EditorError):
            i.add_hooks(CONFIG, "other")

    def test_nested_source_symlink_is_refused(self):
        source = self.home / "source"
        for name, raw in i.payload(fixture.ROOT).items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        external = self.home / "external-source"
        shutil.move(str(source / "Ui"), external)
        (source / "Ui").symlink_to(external, target_is_directory=True)
        with self.assertRaisesRegex(i.backend.EditorError, "symlinks"):
            i.payload(source)

    def test_nested_destination_symlink_cannot_overwrite_external_files(self):
        self.install()
        external = self.home / "external-destination"
        shutil.move(str(self.destination / "Commons"), external)
        (self.destination / "Commons").symlink_to(external, target_is_directory=True)
        target = external / "Color.qml"
        target.write_text("external owner content")
        commands = len(self.commands)
        with self.assertRaisesRegex(i.backend.EditorError, "symlinks"):
            u.main("standalone")
        self.assertEqual(target.read_text(), "external owner content")
        self.assertEqual(len(self.commands), commands)

    def test_nested_dangling_symlink_is_refused_before_update_commands(self):
        self.install()
        shutil.rmtree(self.destination / "Ui")
        (self.destination / "Ui").symlink_to(self.home / "missing")
        commands = len(self.commands)
        with self.assertRaisesRegex(i.backend.EditorError, "symlinks"):
            u.main("standalone")
        self.assertEqual(len(self.commands), commands)

    def test_mode_uses_canonical_install_even_without_omarchy_command(self):
        with mock.patch.object(i, "ROOT", i.destination_path("omarchy").resolve()), mock.patch.object(i.shutil, "which", return_value=None):
            self.assertEqual(i.selected_mode(), "omarchy")

    def test_development_symlink_does_not_override_auto_mode(self):
        self.destination.parent.mkdir(parents=True)
        self.destination.symlink_to(fixture.ROOT, target_is_directory=True)
        with mock.patch.object(i.shutil, "which", return_value="/usr/bin/omarchy"):
            self.assertEqual(i.selected_mode(), "omarchy")

    def test_launcher_ignores_other_shell_selection_environment(self):
        root = self.home / "launcher"
        root.mkdir()
        shutil.copy2(fixture.ROOT / "launch.py", root / "launch.py")
        (root / "shell.qml").write_text("import Quickshell\nShellRoot {}\n")
        for variable in ("QS_CONFIG_NAME", "QS_MANIFEST", "QS_CONFIG_PATH"):
            with self.subTest(variable=variable):
                result = subprocess.run(["python3", "-B", str(root / "launch.py"), "--close"],
                                        env={**os.environ, variable: "another-shell"}, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
