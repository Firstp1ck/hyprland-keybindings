#!/usr/bin/env python3
"""Visible list-focus regression with fixture bindings and a disabled backend."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--visible", action="store_true", help="Allow a brief isolated test panel; no bindings are saved")
if not parser.parse_args().visible:
    raise SystemExit("Pass --visible to test viewport and keyboard focus in a temporary panel.")
root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="keybindings-focus-") as tmp:
    path = Path(tmp)
    for name in ("Commons", "Ui"):
        (path / name).symlink_to((Path("/usr/share/omarchy/shell") if Path("/usr/share/omarchy/shell").is_dir() else ROOT) / name)
    (path / "plugin").mkdir()
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js", "backend.py"):
        shutil.copy2(root / name, path / "plugin" / name)
    (path / "plugin/backend.py").write_text('raise SystemExit("Focus test must never call the backend")\n')
    (path / "shell.qml").write_text('''import QtQuick
import Quickshell
import "plugin" as Editor
ShellRoot {
    id: test
    property var list: null
    property var descriptionField: null
    property var categoryField: null
    property var commandField: null
    property var searchField: null
    property real beforeY: 0
    property string expectedId: "row-090"
    Editor.Keybindings { id: panel }
    function findObject(object, name, seen) {
        if (!object || seen.indexOf(object) >= 0) return null;
        seen.push(object);
        if (object.objectName === name) return object;
        var children = object.data || object.children || [];
        for (var i = 0; i < children.length; i++) {
            var result = findObject(children[i], name, seen);
            if (result) return result;
        }
        if (object.contentItem) return findObject(object.contentItem, name, seen);
        return null;
    }
    function target(id) { return panel.rows.find(function(row) { return row.id === id; }); }
    function checkFocused(id) {
        if (panel.editing) throw new Error("editor did not return to list");
        if (!list.currentItem || list.currentItem.modelData.id !== id) throw new Error("wrong selected row: " + list.currentIndex);
        if (!list.currentItem.activeFocus) throw new Error("staged row lacks keyboard focus");
        var item = list.currentItem;
        if (item.y < list.contentY - 1 || item.y + item.height > list.contentY + list.height + 1)
            throw new Error("staged row is outside viewport: item=" + item.y + "/" + item.height + " view=" + list.contentY + "/" + list.height + " index=" + list.currentIndex);
    }
    Component.onCompleted: {
        var rows = [];
        for (var i = 0; i < 120; i++) {
            var suffix = ("000" + i).slice(-3);
            rows.push({id:"row-" + suffix, keys:(i === 90 || i === 91) ? "SUPER + F1" : "SUPER + code:" + (i + 8), description:"Binding " + suffix, source:"fixture.lua", submap:"", options:{}, system_default:true});
        }
        panel.snapshot = {ok:true, revision:"fixture", generation:"fixture", warnings:[], orphans:[], state:{version:1, overrides:{}, additions:[]}, rows:rows};
        panel.opened = true;
    }
    Timer {
        interval:300; running:true
        onTriggered: {
            test.list = test.findObject(panel, "bindingList", []);
            test.descriptionField = test.findObject(panel, "bindingDescription", []);
            test.categoryField = test.findObject(panel, "bindingCategory", []);
            test.commandField = test.findObject(panel, "bindingCommand", []);
            test.searchField = test.findObject(panel, "bindingSearch", []);
            if (!test.list || !test.descriptionField || !test.categoryField || !test.commandField || !test.searchField) throw new Error("test controls not found");
            test.list.currentIndex = 90;
            test.list.positionViewAtIndex(90, ListView.Center);
            test.list.forceLayout();
        }
    }
    Timer {
        interval:650; running:true
        onTriggered: {
            test.beforeY = test.list.contentY;
            if (test.beforeY <= 0) throw new Error("fixture did not scroll");
            panel.editRow(test.target(test.expectedId));
            test.descriptionField.text = "Binding 090 edited";
            panel.stage();
        }
    }
    Timer {
        interval:1000; running:true
        onTriggered: {
            test.checkFocused(test.expectedId);
            if (Math.abs(test.list.contentY - test.beforeY) > 2) throw new Error("unchanged sort position lost viewport: " + test.beforeY + " -> " + test.list.contentY);
            console.log("STAGE_EXISTING_FOCUS_AND_SCROLL_OK");
            panel.editRow(test.target(test.expectedId));
            test.descriptionField.text = "ZZZ moved to end";
            panel.stage();
        }
    }
    Timer {
        interval:1400; running:true
        onTriggered: {
            test.checkFocused(test.expectedId);
            if (test.list.currentIndex !== 119) throw new Error("renamed row was not followed after sorting");
            console.log("STAGE_REORDERED_FOCUS_OK");
            panel.selectedCategory = "Other";
            test.searchField.text = "ZZZ";
            panel.onlyConflicts = true;
            panel.editRow(test.target(test.expectedId));
            test.categoryField.text = "Favorites";
            test.descriptionField.text = "Renamed favorite";
            // Keep the key's shared warning while changing category and search membership.
            panel.stage();
        }
    }
    Timer {
        interval:1800; running:true
        onTriggered: {
            test.checkFocused(test.expectedId);
            if (panel.selectedCategory !== "Favorites" || test.searchField.text !== "" || !panel.onlyConflicts)
                throw new Error("filters did not follow renamed/recategorized row while preserving applicable conflict filter");
            console.log("STAGE_CHANGED_FILTERS_OK");
            panel.selectedCategory = "Other";
            panel.onlyConflicts = false;
            panel.editRow(null);
            // New-row identity is assigned by upsert; focus must use that generated ID.
            panel.applyRecordingState({phase:"finished", candidate:"SUPER + F2", cancelled:false});
            test.descriptionField.text = "New focus target";
            test.commandField.text = "true";
            panel.stage();
            test.expectedId = panel.draft.additions[panel.draft.additions.length - 1].id;
        }
    }
    Timer {
        interval:2200; running:true
        onTriggered: {
            test.checkFocused(test.expectedId);
            console.log("STAGE_NEW_BINDING_FOCUS_OK");
            panel.onlyConflicts = true;
            panel.editRow(test.target(test.expectedId));
            panel.stage();
        }
    }
    Timer { interval:3500; running:true; onTriggered:Qt.quit() }
    Timer {
        interval:2600; running:true
        onTriggered: {
            test.checkFocused(test.expectedId);
            if (panel.onlyConflicts) throw new Error("nonmatching conflict filter was not cleared");
            console.log("STAGING_FOCUS_SMOKE_OK");
            Qt.quit();
        }
    }
}
''')
    try:
        result = subprocess.run(["qs", "-p", str(path / "shell.qml"), "--no-color"], env={**os.environ, "QT_QPA_PLATFORM":"wayland"}, capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired as exc:
        print((exc.stdout or b"").decode(errors="replace"))
        print((exc.stderr or b"").decode(errors="replace"))
        raise SystemExit("Staging focus test timed out") from exc
    output = result.stdout + result.stderr
    print(output)
    if result.returncode or "STAGING_FOCUS_SMOKE_OK" not in output or "Error:" in output:
        raise SystemExit("Staging focus test failed")
