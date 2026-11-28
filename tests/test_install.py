import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("installer", Path(__file__).resolve().parents[1] / "install.py")
i = importlib.util.module_from_spec(spec)
spec.loader.exec_module(i)
FIXTURE = '''-- existing config
dofile((os.getenv("OMARCHY_PATH") or "/usr/share/omarchy") .. "/default/hypr/bootstrap.lua")

require("default.hypr.omarchy")
require("hypr.bindings")
'''

class InstallTests(unittest.TestCase):
    def test_hooks_surround_config(self):
        patched = i.add_hooks(FIXTURE)
        self.assertLess(patched.index('keybindings_editor.start()'), patched.index('require("default.hypr.omarchy")'))
        self.assertGreater(patched.index('keybindings_editor.finish()'), patched.index('require("hypr.bindings")'))

    def test_exact_detach_preserves_original(self):
        self.assertEqual(i.remove_hooks(i.add_hooks(FIXTURE)), FIXTURE)

    def test_refuses_duplicate_hooks(self):
        with self.assertRaises(i.backend.EditorError): i.add_hooks(i.add_hooks(FIXTURE))

    def test_refuses_custom_or_ambiguous_bootstrap(self):
        for raw in ['require("custom")', FIXTURE + FIXTURE]:
            with self.assertRaises(i.backend.EditorError): i.add_hooks(raw)

    def test_refuses_altered_hook_removal(self):
        patched = i.add_hooks(FIXTURE).replace('keybindings_editor.start()', 'keybindings_editor.custom()')
        with self.assertRaises(i.backend.EditorError): i.remove_hooks(patched)

    def test_binding_comparison_ignores_only_volatile_lua_id(self):
        left = [{'dispatcher': '__lua', 'arg': '1', 'description': 'Test'}]
        right = [{'dispatcher': '__lua', 'arg': '2', 'description': 'Test'}]
        self.assertEqual(i.signature(left), i.signature(right))
        self.assertNotEqual(i.signature(left + left), i.signature(right))
        self.assertNotEqual(i.signature([{'dispatcher': 'exec', 'arg': 'one'}]), i.signature([{'dispatcher': 'exec', 'arg': 'two'}]))

    def test_hyprland_057_callback_identities_are_volatile(self):
        before = [{'dispatcher': 'function: 0x5631123b03f0', 'arg': '7', 'key': 'K', 'release': True},
                  {'dispatcher': 'HL.Dispatcher(exec_cmd)', 'arg': '9', 'key': 'XF86AudioRaiseVolume'}]
        after = [{'dispatcher': 'function: 0x5631136a0c10', 'arg': '8', 'key': 'K', 'release': True},
                 {'dispatcher': 'HL.Dispatcher(exec_cmd)', 'arg': '8', 'key': 'XF86AudioRaiseVolume'}]
        self.assertEqual(i.signature(before), i.signature(after))
        after[0]['release'] = False
        self.assertNotEqual(i.signature(before), i.signature(after))
        after[0]['release'] = True
        after[1]['dispatcher'] = 'HL.Dispatcher(window.close)'
        self.assertNotEqual(i.signature(before), i.signature(after))

    def test_numeric_native_exec_arguments_remain_significant(self):
        self.assertNotEqual(i.signature([{'dispatcher': 'exec', 'arg': '9'}]),
                            i.signature([{'dispatcher': 'exec', 'arg': '8'}]))

if __name__ == '__main__': unittest.main()
