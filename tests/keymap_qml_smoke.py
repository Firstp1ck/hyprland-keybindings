#!/usr/bin/env python3
"""Hidden QML + real transfer backend against isolated config/state directories."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="keymap-qml-") as tmp:
    root = Path(tmp)
    home = root / "home"; home.mkdir()
    for name in ("Commons", "Ui"):
        (root / name).symlink_to((Path("/usr/share/omarchy/shell") if Path("/usr/share/omarchy/shell").is_dir() else ROOT) / name)
    plugin = root / "plugin"; plugin.mkdir()
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js", "backend.py", "keymap.py", "manifest.json"):
        shutil.copy2(ROOT / name, plugin / name)
    config = root / "config/hypr/keybindings-editor"; config.mkdir(parents=True)
    state = root / "state/omarchy-keybindings"; state.mkdir(parents=True)
    catalog = {"version": 1, "generation": "fixture", "rows": [
        {"id": "base", "keys": "SUPER + K", "description": "Terminal", "command": "true", "submap": "", "options": {}, "source": "fixture.lua",
         "portable": {"kind": "omarchy", "path": "default/hypr/apps.lua", "occurrence": 1}}]}
    (state / "catalog.json").write_text(json.dumps(catalog))
    (root / "bin").mkdir()
    (root / "bin/python3").symlink_to(sys.executable)
    # Any accidental live dispatch fails the test and leaves an observable marker.
    for name in ("hyprctl", "luac"):
        command = root / "bin" / name
        script = '#!/bin/sh\n'
        if name == "hyprctl":
            script += '''case "$*" in
  "-j getoption decoration:rounding"|"-j getoption general:gaps_out") printf '{"int":0}\\n'; exit 0;;
  "-j devices") printf '{"keyboards":[]}\\n'; exit 0;;
esac
'''
        script += 'printf "%s\\n" "$0 $*" >> "$FORBIDDEN_CALL"\nexit 99\n'
        command.write_text(script); command.chmod(0o700)
    bad = root / "bad.keymap.json"; bad.write_text('{"version":1,"version":2}')
    empty = root / "empty.keymap.json"
    empty.write_text(json.dumps({"format": "omarchy-keybindings-map", "version": 1, "name": "Empty", "producer": {"app": "firstpick.keybindings", "version": "1"}, "overrides": [], "additions": []}))
    changed = root / "changed.keymap.json"
    changed.write_text(json.dumps({"format": "omarchy-keybindings-map", "version": 1, "name": "Conflict <b>plain text</b>", "producer": {"app": "firstpick.keybindings", "version": "1"},
        "overrides": [{"target": {"kind": "omarchy", "path": "default/hypr/apps.lua", "occurrence": 1, "keys": "SUPER + K", "description": "Terminal", "submap": "", "options": {}, "action": "command", "command": "true"}, "patch": {"keys": "SUPER + J"}}], "additions": []}))
    manual = root / "manual.keymap.json"
    manual_data = json.loads(changed.read_text())
    manual_data["overrides"][0]["target"]["command"] = "source-machine-command"
    manual.write_text(json.dumps(manual_data))
    library = root / "map library"; library.mkdir()
    library_map = json.loads(changed.read_text()); library_map["name"] = "Library map"
    (library / "shared.keymap.json").write_text(json.dumps(library_map))
    (library / "invalid.keymap.json").write_text('{"version":99}')
    (library / "readme.txt").write_text("not a map")
    empty_library = root / "empty library"; empty_library.mkdir()
    output_file = root / "Café map.keymap.json"
    shell = '''import QtQuick
import Quickshell
import "plugin" as Editor
ShellRoot {
    id: harness
    Editor.Keybindings { id: panel }
    property int step: 0
    property int waits: 0
    property string unchanged: ""
    property string pendingSelection: ""
    property var emptyState: ({version: 1, overrides: {}, additions: []})
    property var custom: ({id: "custom-local", keys: "SUPER + K", description: "Test <b>plain</b>", category: "Custom", command: "touch /not-executed", submap: "", options: {}})
    function check(ok, message) { if (!ok) { console.error("TEST_FAILURE " + step + ": " + message + " / " + panel.error); Qt.exit(1); } }
    function select(path) {
        if (panel.busy) { pendingSelection = path; return; }
        panel.transferPanel.selected(panel.transferPanel.fileUrl(path));
    }
    function find(item, name) {
        if (item.objectName === name) return item;
        var children = item.children || [];
        for (var i = 0; i < children.length; i++) { var found = find(children[i], name); if (found) return found; }
        return null;
    }
    Component.onCompleted: panel.request("list", null)
    Timer {
        interval: 80; repeat: true; running: true
        onTriggered: {
            if (++harness.waits > 300) { harness.check(false, "timeout"); return; }
            if (panel.busy) return;
            if (harness.pendingSelection) {
                var selection = harness.pendingSelection; harness.pendingSelection = "";
                harness.select(selection); return;
            }
            var ui = panel.transferPanel;
            switch (harness.step) {
            case 0:
                harness.check(!!panel.snapshot, "initial snapshot");
                panel.draft = {version: 1, overrides: {}, additions: [harness.custom]};
                harness.unchanged = JSON.stringify(panel.draft);
                panel.openTransfer("export"); harness.select(OUT);
                break;
            case 1:
                harness.check(!!ui.preview && ui.preview.additions === 0, "saved export excludes draft");
                ui.save(); break;
            case 2:
                harness.check(!ui.visible && panel.snapshot.generation === "fixture" && JSON.stringify(panel.draft) === harness.unchanged, "export preserved snapshot/draft");
                panel.openTransfer("export"); ui.source = "staged"; harness.select(OUT); break;
            case 3:
                harness.check(ui.preview.additions === 1 && !!ui.preview.destination, "staged overwrite preview");
                ui.save(); break;
            case 4:
                harness.check(!panel.error, "staged export saved");
                panel.draft = harness.emptyState;
                panel.openTransfer("import"); harness.select(OUT); break;
            case 5:
                harness.check(!!ui.preview && ui.preview.blocked === 0 && Object.keys(ui.overlaps).length === 2, "import with advisory overlap");
                ui.stage(false); break;
            case 6:
                harness.check(!ui.visible && panel.draft.additions.length === 1 && !!panel.importUndo && panel.snapshot.state.additions.length === 0, "staged not applied");
                panel.undoImport();
                harness.check(panel.draft.additions.length === 0 && !panel.importUndo, "undo restores prior draft");
                panel.openTransfer("import"); harness.select(BAD); break;
            case 7:
                harness.check(!!panel.error && !ui.preview && panel.draft.additions.length === 0, "invalid JSON preserved draft");
                ui.cancel(); panel.draft = {version: 1, overrides: {base: {keys: "SUPER + L"}}, additions: [harness.custom]};
                panel.openTransfer("import"); harness.select(CHANGED); break;
            case 8:
                harness.check(ui.preview.blocked === 1 && ui.preview.entries[0].conflicts.length === 1, "field conflict rendered");
                ui.resolve("override-0", "fields.keys", "import"); break;
            case 9:
                harness.check(ui.preview.blocked === 0 && ui.preview.state.additions.length === 1, "merge preserves unrelated custom binding");
                ui.stage(false); break;
            case 10:
                harness.check(panel.draft.overrides.base.keys === "SUPER + J", "resolved field staged");
                panel.draft = {version: 1, overrides: {base: {disabled: true}}, additions: [harness.custom]};
                harness.check(!panel.importUndo, "next draft edit invalidates undo");
                panel.openTransfer("import"); ui.mode = "replace"; harness.select(EMPTY); break;
            case 11:
                harness.check(ui.preview.removals.length === 2, "replace previews removed customizations");
                ui.stage(false);
                harness.check(ui.confirmingReplace && !panel.busy && panel.draft.additions.length === 1, "replace needs separate confirmation");
                ui.stage(true); break;
            case 12:
                harness.check(panel.draft.additions.length === 0 && Object.keys(panel.draft.overrides).length === 0 && !!panel.importUndo, "empty replace staged");
                panel.undoImport();
                panel.openTransfer("import"); ui.mode = "replace"; harness.select(OUT); break;
            case 13:
                ui.resolve("addition-0", "skip", true); break;
            case 14:
                harness.check(ui.preview.skipped === 1, "skipped entry");
                ui.stage(false); ui.stage(true); break;
            case 15:
                harness.check(!!panel.error && ui.visible && panel.draft.additions.length === 1, "partial replacement rejected without consent");
                ui.partialConfirmed = true; ui.stage(true); break;
            case 16:
                harness.check(!ui.visible && panel.draft.additions.length === 0, "partial consent stages");
                panel.editRow(panel.rows[0]); panel.formDirty = true;
                panel.openTransfer("import");
                harness.check(panel.confirmAction === "transferDirty" && !ui.visible, "dirty form gate");
                panel.confirmAction = "";
                harness.check(panel.editing && panel.formDirty, "cancel dirty form prompt preserves form");
                panel.openTransfer("import"); panel.confirm();
                harness.check(!panel.editing && ui.visible, "discard form opens transfer");
                ui.cancel();
                panel.openTransfer("export");
                harness.unchanged = JSON.stringify(panel.draft);
                ui.cancel();
                harness.check(JSON.stringify(panel.draft) === harness.unchanged, "dialog cancel preserved draft");
                panel.openTransfer("import"); harness.select(MANUAL); break;
            case 17:
                harness.check(ui.preview.blocked === 1 && ui.preview.entries[0].targets.length === 1, "manual mapping chooser");
                ui.resolve("override-0", "target", "base"); break;
            case 18:
                harness.check(ui.preview.blocked === 0 && ui.preview.entries[0].after.command === "true", "manual match exposes local action");
                ui.stage(false); break;
            case 19:
                harness.check(panel.draft.overrides.base.keys === "SUPER + J", "manual mapping staged");
                harness.unchanged = JSON.stringify(panel.draft);
                panel.openTransfer("export");
                harness.check(ui.requestData().path.indexOf(EXPORT_DIR + "/My-shortcuts-") === 0 && !ui.preview && !ui.picking, "default file prefilled without picker/review");
                harness.check(harness.find(ui, "exportSave").enabled, "Save must be enabled immediately");
                harness.find(ui, "exportSave").clicked(); break;
            case 20:
                if (ui.visible && !panel.error) return;
                harness.check(!ui.visible && !panel.error && JSON.stringify(panel.draft) === harness.unchanged, "one click saved default without changing draft");
                panel.openTransfer("export"); ui.source = "staged"; harness.select(CUSTOM_NEW); break;
            case 21:
                harness.check(ui.visible && ui.preview.destination === null && panel.requestAction === "export-check", "choosing optional path does not write");
                ui.save(); break;
            case 22:
                harness.check(!ui.visible && !panel.error, "optional path saved");
                panel.openTransfer("export"); harness.select(OUT); break;
            case 23:
                harness.check(!!ui.preview.destination, "existing path recognized");
                harness.find(ui, "mapName").text = "Renamed map";
                harness.check(ui.requestData().path === OUT && !ui.preview, "rename preserves explicit path and invalidates preview");
                ui.save(); break;
            case 24:
                harness.check(ui.visible && !!ui.preview.destination && panel.requestAction === "export-check", "one click must not overwrite automatically");
                harness.check(harness.find(ui, "exportSave").text === "Confirm overwrite", "explicit overwrite label");
                ui.cancel();
                panel.openTransfer("export");
                harness.find(ui, "mapName").text = "\\n";
                ui.save(); break;
            case 25:
                harness.check(!!panel.error && !ui.preview && !ui.saveAfterCheck && ui.visible, "failed validation stops automatic save");
                harness.find(ui, "mapName").text = "Recovered";
                ui.save(); break;
            case 26:
                if (ui.visible && !panel.error) return;
                harness.check(!ui.visible && !panel.error, "retry after failed validation saves in one click");
                panel.openTransfer("export");
                ui.requestDraft = JSON.stringify(panel.draft);
                ui.saveAfterCheck = true;
                panel.requestAction = "export-check";
                ui.consume({ok: true, action: "export-check", preview: "cancel-queued-save", destination: null, path: ui.requestData().path, overrides: 0, disabled: 0, additions: 0});
                ui.cancel(); break;
            case 27:
                harness.check(!panel.busy && panel.requestAction === "export-check" && !ui.visible && JSON.stringify(panel.draft) === harness.unchanged, "cancel prevents queued automatic write");
                panel.openTransfer("import"); break;
            case 28:
                harness.check(ui.listedDirectory === EXPORT_DIR && ui.directoryFiles.length === 2 && !ui.preview && !ui.requestData().path, "import automatically lists shared default without selecting a file");
                ui.selectMap(ui.directoryFiles[0]); break;
            case 29:
                harness.check(!!ui.preview && ui.preview.blocked === 0, "listed map opens existing preview");
                ui.clearSelection(); ui.selectedDirectory(ui.fileUrl(LIBRARY)); break;
            case 30:
                harness.check(ui.listedDirectory === LIBRARY && ui.directoryFiles.length === 1 && ui.directorySkipped === 1 && !ui.preview, "directory choice filters invalid files and clears preview");
                harness.check(ui.directoryFiles[0].name === "Library map", "validated map metadata displayed");
                ui.selectMap(ui.directoryFiles[0]); break;
            case 31:
                harness.check(!!ui.preview && ui.preview.name === "Library map", "library selection preview");
                harness.find(ui, "mapDirectory").text = MISSING_DIR; ui.refreshMaps(); break;
            case 32:
                harness.check(!!panel.error && !ui.preview && ui.directoryFiles.length === 0 && JSON.stringify(panel.draft) === harness.unchanged, "missing directory clears stale results without draft changes");
                ui.selectedDirectory(ui.fileUrl(VACANT_FOLDER)); break;
            case 33:
                harness.check(ui.directoryExists && ui.directoryFiles.length === 0 && !panel.error, "empty custom directory");
                ui.selectedDirectory(ui.fileUrl(EXPORT_DIR)); break;
            case 34:
                harness.check(ui.directoryFiles.length === 2 && ui.listedDirectory === EXPORT_DIR, "return to shared default");
                ui.cancel();
                console.log("KEYMAP_QML_SMOKE_OK"); Qt.quit(); return;
            }
            harness.step++;
        }
    }
}
'''
    for token, path in (("OUT", output_file), ("BAD", bad), ("EMPTY", empty), ("CHANGED", changed), ("MANUAL", manual), ("EXPORT_DIR", config / "exports"), ("CUSTOM_NEW", root / "chosen.keymap.json"), ("VACANT_FOLDER", empty_library), ("LIBRARY", library), ("MISSING_DIR", root / "missing")):
        shell = shell.replace(token, json.dumps(str(path)))
    (root / "shell.qml").write_text(shell)
    env = {**os.environ, "HOME": str(home), "QT_QPA_PLATFORM": "wayland", "QT_QUICK_BACKEND": "software",
           "XDG_CONFIG_HOME": str(root / "config"), "XDG_STATE_HOME": str(root / "state"),
           "PATH": str(root / "bin") + ":" + os.environ["PATH"], "FORBIDDEN_CALL": str(root / "forbidden")}
    result = subprocess.run(["qs", "-p", str(root / "shell.qml"), "--no-color"], env=env, capture_output=True, text=True, timeout=25)
    output = result.stdout + result.stderr
    print(output)
    assert result.returncode == 0 and "KEYMAP_QML_SMOKE_OK" in output, "Map QML smoke failed"
    errors = [line for line in output.splitlines() if any(word in line for word in ("ReferenceError", "TypeError", "SyntaxError", "Unable to assign", "Binding loop", "Cannot assign", "is not a type", "TEST_FAILURE"))]
    assert not errors, "QML errors: " + "\n".join(errors)
    assert not (root / "forbidden").exists(), "Unexpected fixture command calls: " + (root / "forbidden").read_text()
    assert not (config / "overrides.lua").exists(), "Transfer wrote managed state"
    assert json.loads((state / "catalog.json").read_text()) == catalog
    assert json.loads(output_file.read_text())["additions"][0]["command"] == "touch /not-executed"
    exports = config / "exports"
    defaults = list(exports.glob("My-shortcuts-*.keymap.json"))
    assert len(defaults) == 1, "Default Save must create exactly one file"
    assert json.loads(defaults[0].read_text())["additions"] == [], "Saved map excludes the draft"
    recovered = list(exports.glob("Recovered-*.keymap.json"))
    assert len(recovered) == 1, "Retry should save once"
    assert len(list(exports.iterdir())) == 2, "Opening/cancelling/invalid input must not create export files"
    assert not list(home.glob("*.keymap.json")), "Default exports must not use the home directory"
    assert len(json.loads((root / "chosen.keymap.json").read_text())["overrides"]) == 1, "Chosen staged export must include the draft"
    print("Hidden transfer integration passed, including shared default, validated directory browser, selection, one-click Save and unchanged draft.")
