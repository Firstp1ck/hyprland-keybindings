#!/usr/bin/env python3
"""Check shortcut and text filtering in the panel; render only on a private display."""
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

with tempfile.TemporaryDirectory(prefix="keybindings-search-") as temp:
    root = Path(temp)
    for name in ("Commons", "Ui"):
        shutil.copytree(ROOT / name, root / name)
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js"):
        shutil.copy2(ROOT / name, root / name)
    (root / "backend.py").write_text('raise SystemExit("Search test must not call the backend")\n')
    (root / "shell.qml").write_text('''import QtQuick
import Quickshell
import "." as Editor
ShellRoot {
    id: test
    property int step: 0
    property var search: null
    property var list: null
    property string outputDirectory: Quickshell.env("KEYBINDINGS_RENDER_DIR")
    property var allIds: ["calendar", "discord", "calculator", "fullscreen", "dictation"]
    property var scenarios: [
        {query: " ", ids: allIds, name: "space-only", render: true},
        {query: "super", ids: allIds},
        {query: "super ", ids: allIds},
        {query: "super +", ids: allIds},
        {query: "super + ", ids: allIds, name: "trailing-separator", render: true},
        {query: "super + d", ids: ["discord", "dictation"], name: "shortcut-d", render: true},
        {query: "super + d ", ids: ["discord", "dictation"]},
        {query: "super+d", ids: ["discord", "dictation"]},
        {query: "super+q", ids: ["calculator", "fullscreen"]},
        {query: "ALT + WIN + D", ids: ["dictation"]},
        {query: "applications + discord", ids: ["discord"], name: "mixed-fields", render: true},
        {query: "windows super", ids: ["fullscreen"]},
        {query: "float calendar", ids: ["calendar"]},
        {query: "+", ids: allIds},
        {query: "super f12", ids: [], name: "no-results", render: true},
        {clear: true, query: "", ids: allIds, name: "cleared", render: true}
    ]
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
    function next() {
        step++;
        if (step === scenarios.length) {
            check(panel.changeCount === 0, "search changed saved bindings");
            console.log("BINDING_SEARCH_QML_OK"); Qt.quit(); return;
        }
        if (scenarios[step].clear) find(panel.editorContent, "clearBindingSearch", []).clicked();
        else search.text = scenarios[step].query;
        verify.start();
    }
    Component.onCompleted: {
        panel.snapshot = {ok: true, revision: "fixture", generation: "fixture",
            state: {version: 1, overrides: {}, additions: []}, warnings: [], orphans: [], rows: [
                {id: "calendar", keys: "SUPER + K", description: "Float Calendar", category: "Applications", source: "/config/keybindings.lua"},
                {id: "discord", keys: "SUPER + D", description: "Open Discord", category: "Applications", source: "/config/keybindings.lua"},
                {id: "calculator", keys: "SUPER + KP_Enter", description: "Open Qalculate Gtk", category: "Applications"},
                {id: "fullscreen", keys: "SUPER + Q", description: "Toggle fullscreen window", category: "Windows"},
                {id: "dictation", keys: "SUPER + ALT + D", description: "Speech-to-text", category: "Capture & clipboard"}
            ]};
        panel.opened = !!outputDirectory;
    }
    Timer {
        interval: 600; running: true
        onTriggered: {
            test.search = find(panel.editorContent, "bindingSearch", []);
            test.list = find(panel.editorContent, "bindingList", []);
            check(!!test.search && !!test.list, "search or list missing");
            test.search.text = scenarios[0].query;
            verify.start();
        }
    }
    Timer {
        id: verify; interval: 200
        onTriggered: {
            var expected = scenarios[step];
            check(JSON.stringify(panel.shownRows.map(function(row) { return row.id; })) === JSON.stringify(expected.ids), "wrong results for " + expected.query);
            check(test.list.count === expected.ids.length, "list did not update for " + expected.query);
            check(test.search.text === expected.query, "query changed unexpectedly");
            check(find(panel.editorContent, "bindingSearchCount", []).text === expected.ids.length + " / 5", "result count is stale");
            if (outputDirectory) {
                check(find(panel.editorContent, "clearBindingSearch", []).visible === (expected.query.length > 0), "Clear visibility is wrong");
                if (expected.clear) check(test.search.activeFocus, "Clear did not restore search focus");
            }
            if (!outputDirectory || !expected.render) { next(); return; }
            console.log("CAPTURE", expected.name, panel.opened, panel.editorContent.visible);
            check(panel.editorContent.grabToImage(function(result) {
                check(result.saveToFile(outputDirectory + "/" + expected.name + ".png"), "screenshot save failed");
                next();
            }), "screenshot capture failed");
        }
    }
    Timer { interval: 12000; running: true; onTriggered: { console.error("TEST_FAILURE search deadline"); Qt.exit(1); } }
}
''')
    environment = {**os.environ, "QT_QPA_PLATFORM": "wayland",
                   "KEYBINDINGS_RENDER_DIR": str(args.render_dir.resolve()) if args.render_dir else ""}
    environment.setdefault("QT_QUICK_BACKEND", "software")
    result = subprocess.run(["qs", "-p", str(root / "shell.qml"), "--no-color"],
                            env=environment, capture_output=True, text=True, timeout=16)
    output = result.stdout + result.stderr
    print(output)
    errors = [line for line in output.splitlines() if any(token in line for token in
              ("ReferenceError", "TypeError", "SyntaxError", "Unable to assign", "TEST_FAILURE"))]
    if result.returncode or errors or "BINDING_SEARCH_QML_OK" not in output:
        raise SystemExit("Binding search check failed")
