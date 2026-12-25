#!/usr/bin/env python3
"""Exercise standalone IPC and render the editor only on a private compositor."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--render-dir", type=Path)
args = parser.parse_args()
if args.render_dir:
    if os.environ.get("KEYBINDINGS_PRIVATE_COMPOSITOR") != "1":
        raise SystemExit("Rendering requires KEYBINDINGS_PRIVATE_COMPOSITOR=1 on an isolated Wayland display.")
    args.render_dir.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory(prefix="keybindings-standalone-") as temp:
    root = Path(temp)
    for name in ("Commons", "Ui"):
        shutil.copytree(ROOT / name, root / name)
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js", "launch.py", "shell.qml"):
        shutil.copy2(ROOT / name, root / name)
    if not args.render_dir:
        panel = root / "Keybindings.qml"
        panel.write_text(panel.read_text().replace("visible: root.opened", "visible: false", 1))
    (root / "install.py").write_text('''import json, sys
assert sys.argv[1:] == ["status", "--mode", "standalone"]
print(json.dumps({"ok":True,"setupRequired":False}))
''')
    snapshot = {"ok": True, "revision": "fixture", "generation": "fixture", "warnings": [], "orphans": [],
                "keyNames": {"default": {"code:104": "KP_Enter", "code:29": "z"}},
                "exportDirectory": str(root / "exports"), "state": {"version": 1, "overrides": {}, "additions": []},
                "rows": [{"id": "terminal", "keys": "SUPER + code:104", "description": "", "source": "config.lua", "command": "kitty", "submap": "", "options": {}},
                         {"id": "browser", "keys": "SUPER + B", "description": "", "source": "config.lua", "command": "firefox", "submap": "", "options": {}},
                         {"id": "close", "keys": "SUPER + Q", "description": "", "source": "config.lua", "dispatcher": {"name": "window.close"}, "submap": "", "options": {}},
                         {"id": "workspace", "keys": "F3", "description": "", "source": "config.lua", "dispatcher": {"name": "focus", "params": {"workspace": 3}}, "submap": "", "options": {}},
                         {"id": "volume", "keys": "XF86AudioRaiseVolume", "description": "", "source": "config.lua", "command": "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+", "submap": "", "options": {}},
                         {"id": "mouse-left", "keys": "mouse:272", "description": "Close notification center outside its surface", "source": "config.lua", "submap": "", "options": {}},
                         {"id": "mouse-right", "keys": "mouse:273", "description": "Dismiss notification menu on outside click", "source": "config.lua", "submap": "", "options": {}}]}
    (root / "backend.py").write_text("import json\nprint(" + repr(json.dumps(snapshot)) + ")\n")
    env = {**os.environ, "QT_QPA_PLATFORM": "wayland"}
    env.setdefault("QT_QUICK_BACKEND", "software")

    # Load the actual entry point and launcher only on the private display.
    if args.render_dir:
        launch = ["python3", "-B", str(root / "launch.py")]
        try:
            subprocess.run(launch, env=env, check=True, timeout=20)
            subprocess.run(["qs", "ipc", "-p", str(root / "shell.qml"), "show"], env=env, check=True, timeout=5)
            subprocess.run(launch + ["--close"], env=env, check=True, timeout=10)
        finally:
            subprocess.run(["qs", "kill", "-p", str(root / "shell.qml")], env=env, capture_output=True, timeout=5)

    (root / "smoke.qml").write_text('''import QtQuick
import Quickshell
import Quickshell.Wayland
import "." as Editor
ShellRoot {
    property int step: 0
    property int ticks: 0
    property string outputDirectory: Quickshell.env("KEYBINDINGS_RENDER_DIR")
    Editor.Keybindings {
        id: panel
        hostMode: "standalone"
    }
    function check(ok, message) { if (!ok) { console.error("TEST_FAILURE " + message + " " + panel.error); Qt.exit(1); } }
    function capture(name, next) {
        if (!outputDirectory) { next(); return; }
        var content = panel.editorContent;
        console.log("CAPTURE", name, panel.opened, content.visible, content.width, content.height);
        if (!content.grabToImage(function(result) {
            check(result.saveToFile(outputDirectory + "/" + name + ".png"), "screenshot save failed");
            next();
        })) { check(false, "screenshot capture failed"); }
    }
    Component.onCompleted: panel.open("")
    Timer {
        interval: 250; running: true; repeat: true
        onTriggered: {
            ticks++;
            if (ticks > 40) { check(false, "standalone smoke deadline"); return; }
            if (panel.busy) return;
            if (step === 0 && panel.snapshot) {
                check(!panel.error && panel.rows.length === 7, "standalone list failed");
                var card = panel.editorContent;
                var window = Array.from(panel.data).find(item => item.contentItem === card.parent);
                check(window && window.mask && window.mask.item === card, "pointer input must be limited to the editor card");
                check(window && window.WlrLayershell.keyboardFocus === WlrKeyboardFocus.OnDemand, "editor must allow keyboard focus to move to other windows");
                if (outputDirectory) check(!Array.from(card.parent.children).some(item => item !== card && item.visible), "editor dims or intercepts input outside the card");
                check(panel.rows[0].displayDescription === "Open Kitty" && panel.rows[0].category === "Applications", "command naming failed");
                check(panel.rows[2].displayDescription === "Close window" && panel.rows[2].category === "Windows", "window naming failed");
                check(panel.rows[3].displayDescription === "Open workspace 3" && panel.rows[3].category === "Workspaces", "workspace naming failed");
                check(panel.rows[4].displayDescription === "Increase volume" && panel.rows[4].category === "Media & brightness", "media naming failed");
                check(panel.rows[0].displayKeys === "Super + Numpad Enter", "physical key naming failed");
                check(panel.rows[5].displayKeys === "Left mouse button" && panel.rows[6].displayKeys === "Right mouse button", "mouse naming failed");
                panel.editRow(panel.rows[0]); panel.stage();
                check(!panel.error && !panel.editing && panel.changeCount === 0, "unchanged inferred label created an override");
                step = -1;
                capture("standalone-list", function() { panel.selectedCategory = "System"; step = 3; });
            } else if (step === 3) {
                check(panel.shownRows.length === 2, "mouse category failed");
                step = -1;
                capture("standalone-mouse", function() { panel.selectedCategory = ""; panel.editRow(panel.rows[0]); step = 1; });
            } else if (step === 1) {
                check(panel.editing && panel.formShortcut === "SUPER + code:104", "editing changed the raw keycode");
                step = -1;
                capture("standalone-edit", function() { panel.editing = false; panel.openTransfer("export"); step = 2; });
            } else if (step === 2) {
                check(panel.transferPanel.visible && panel.transferPanel.operation === "export", "export form failed");
                step = -1;
                capture("standalone-export", function() {
                    panel.transferPanel.cancel();
                    panel.editRow(panel.rows[0]); panel.formDirty = true; panel.dismiss();
                    check(panel.confirmAction === "close", "close discarded dirty form");
                    panel.confirmAction = "";
                    panel.formDirty = false; panel.editing = false;
                    panel.dismiss();
                    check(!panel.opened, "clean close failed");
                    console.log("STANDALONE_QML_SMOKE_OK"); Qt.quit();
                });
            }
        }
    }
}
''')
    result = subprocess.run(["qs", "-p", str(root / "smoke.qml"), "--no-color"],
                            env={**env, "KEYBINDINGS_RENDER_DIR": str(args.render_dir.resolve()) if args.render_dir else ""},
                            capture_output=True, text=True, timeout=20)
    output = result.stdout + result.stderr
    print(output)
    if result.returncode or "STANDALONE_QML_SMOKE_OK" not in output:
        raise SystemExit("Standalone QML smoke failed")
    errors = [line for line in output.splitlines() if any(word in line for word in
              ("TypeError", "ReferenceError", "SyntaxError", "Unable to assign", "Binding loop", "Cannot assign", "is not a type", "Error:"))]
    if errors:
        raise SystemExit("QML errors: " + "\n".join(errors))
