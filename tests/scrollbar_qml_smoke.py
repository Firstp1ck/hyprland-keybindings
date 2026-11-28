#!/usr/bin/env python3
"""Check idle scrollbar visibility and scrolling with an overflowing binding list."""
import argparse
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
        raise SystemExit("Rendering requires an explicitly isolated Wayland compositor.")
    args.render_dir.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory(prefix="keybindings-scrollbar-") as temp:
    root = Path(temp)
    for name in ("Commons", "Ui"):
        shutil.copytree(ROOT / name, root / name)
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js"):
        shutil.copy2(ROOT / name, root / name)
    (root / "backend.py").write_text('raise SystemExit("Scrollbar test must not call the backend")\n')
    (root / "shell.qml").write_text('''import QtQuick
import Quickshell
import "." as Editor
ShellRoot {
    id: test
    property var list: null
    property var bar: null
    property real initialY: 0
    property string outputDirectory: Quickshell.env("KEYBINDINGS_RENDER_DIR")
    Editor.Keybindings { id: panel; hostMode: "standalone" }
    function check(ok, message) { if (!ok) { console.error("TEST_FAILURE " + message); Qt.exit(1); } }
    function find(object, name, seen) {
        if (!object || seen.indexOf(object) >= 0) return null;
        seen.push(object);
        if (object.objectName === name) return object;
        var groups = [object.children || [], object.data || [], object.contentItem ? [object.contentItem] : []];
        for (var g = 0; g < groups.length; g++) {
            for (var i = 0; i < groups[g].length; i++) {
                var found = find(groups[g][i], name, seen);
                if (found) return found;
            }
        }
        return null;
    }
    function capture(name, next) {
        if (!outputDirectory) { next(); return; }
        check(panel.editorContent.grabToImage(function(result) {
            check(result.saveToFile(outputDirectory + "/" + name + ".png"), "screenshot save failed");
            next();
        }), "screenshot capture failed");
    }
    Component.onCompleted: {
        var rows = [];
        for (var i = 0; i < 120; i++) {
            rows.push({id: "row-" + i, keys: "SUPER + code:" + (i + 8),
                description: "Shortcut " + ("000" + i).slice(-3), category: "Applications",
                source: "fixture.lua", command: "true", submap: "", options: {}});
        }
        panel.snapshot = {ok: true, revision: "fixture", generation: "fixture", rows: rows,
            state: {version: 1, overrides: {}, additions: []}, warnings: [], orphans: []};
        panel.opened = !!outputDirectory;
    }
    Timer {
        interval: 1200; running: true
        onTriggered: {
            test.list = find(panel.editorContent, "bindingList", []);
            test.bar = find(panel.editorContent, "bindingScrollbar", []);
            check(!!test.list && !!test.bar, "binding list or scrollbar missing");
            // Hidden windows do not run the parent layouts' geometry pass.
            if (!outputDirectory) {
                test.list.width = 840;
                test.list.height = 500;
                test.list.forceLayout();
            }
            check(test.list.height > 0 && test.list.contentHeight > test.list.height && test.bar.size < 1, "fixture must overflow a real viewport");
            check(test.bar.contentItem.opacity * test.bar.opacity > 0, "scrollbar thumb disappears while idle");
            check(test.bar.width > 0 && test.bar.interactive, "scrollbar must be usable");
            if (outputDirectory) check(test.bar.visible, "overflow scrollbar must be visible");
            test.initialY = test.list.contentY;
            capture("scrollbar-idle", function() { test.bar.increase(); followUp.start(); });
        }
    }
    Timer {
        id: followUp; interval: 800
        onTriggered: {
            check(test.list.contentY > test.initialY, "scrollbar did not move the binding list");
            capture("scrollbar-scrolled", function() {
                find(panel.editorContent, "bindingSearch", []).text = "Shortcut 000";
                Qt.callLater(function() { test.list.forceLayout(); fitting.start(); });
            });
        }
    }
    Timer {
        id: fitting; interval: 800
        onTriggered: {
            check(test.list.count === 1 && test.bar.size >= 1, "filtered results must fit: count=" + test.list.count + " height=" + test.list.height + " content=" + test.list.contentHeight + " size=" + test.bar.size);
            if (outputDirectory) check(!test.bar.visible, "fitting results must hide the scrollbar");
            console.log("BINDING_SCROLLBAR_QML_OK"); Qt.quit();
        }
    }
    Timer { interval: 6000; running: true; onTriggered: { console.error("TEST_FAILURE scrollbar deadline"); Qt.exit(1); } }
}
''')
    environment = {**os.environ, "QT_QPA_PLATFORM": "wayland",
                   "KEYBINDINGS_RENDER_DIR": str(args.render_dir.resolve()) if args.render_dir else ""}
    environment.setdefault("QT_QUICK_BACKEND", "software")
    result = subprocess.run(["qs", "-p", str(root / "shell.qml"), "--no-color"],
                            env=environment, capture_output=True, text=True, timeout=10)
    output = result.stdout + result.stderr
    print(output)
    errors = [line for line in output.splitlines() if any(token in line for token in
              ("ReferenceError", "TypeError", "SyntaxError", "Unable to assign", "TEST_FAILURE"))]
    if result.returncode or errors or "BINDING_SCROLLBAR_QML_OK" not in output:
        raise SystemExit("Binding scrollbar check failed")
