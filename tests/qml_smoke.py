#!/usr/bin/env python3
"""Load a hidden Wayland panel and exercise staging without touching live bindings.

Quickshell's PanelWindow requires its Wayland backend even when hidden.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="keybindings-qml-") as tmp:
    path = Path(tmp)
    for name in ("Commons", "Ui"):
        (path / name).symlink_to((Path("/usr/share/omarchy/shell") if Path("/usr/share/omarchy/shell").is_dir() else ROOT) / name)
    (path / "plugin").mkdir()
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js", "backend.py"):
        shutil.copy2(ROOT / name, path / "plugin" / name)
    (path / "plugin/backend.py").write_text('''import json, sys
request = json.load(sys.stdin)
if request.get("generation") == "reject":
    print(json.dumps({"ok": False, "error": "fixture rejection"}))
    sys.exit(1)
print(json.dumps({"ok": True, "revision": "saved", "generation": "saved", "rows": [], "warnings": [], "orphans": [], "state": request["state"], "backup": "fixture-backup"}))
''')
    (path / "shell.qml").write_text('''import QtQuick
import Quickshell
import "plugin" as Editor
import "plugin/Recorder.js" as Recorder
import qs.Commons as Commons
ShellRoot {
    Editor.Keybindings { id: panel }
    Component.onCompleted: {
        panel.snapshot = {ok: true, revision: "fixture", generation: "fixture", warnings: [], orphans: [],
            state: {version: 1, overrides: {}, additions: []},
            rows: [{id: "first", keys: "SUPER + K", description: "Terminal", category: "Applications", command: "true", source: "fixture.lua", submap: "", options: {}, system_default: true},
                   {id: "second", keys: "SUPER + K", description: "Browser", category: "Applications", source: "fixture.lua", submap: "", options: {}}]};
        panel.draft = {version: 1, overrides: {}, additions: []};
        panel.opened = false;
    }
    Timer {
        interval: 500; running: true
        onTriggered: {
            if (panel.rows.length !== 2 || panel.conflictCount !== 2) throw new Error("fixture/conflict failure");
            if (panel.standalone || !Qt.colorEqual(panel.advisory, Commons.Color.urgent) || !Qt.colorEqual(panel.titleColor, Commons.Color.foreground)
                || !Qt.colorEqual(panel.frameColor, Commons.Color.popups.border) || panel.overlayBorder !== 2 || panel.overlayRadius !== 0
                || panel.titleSize(24) !== Commons.Style.space(24) || panel.inset(24) !== Commons.Style.space(24) || panel.gap(7) !== Commons.Style.space(7))
                throw new Error("standalone style reached the Omarchy host");
            panel.editRow(panel.rows[0]);
            if (!panel.canResetSystemDefault) throw new Error("system provenance missing");
            var recorded = Recorder.press(Recorder.activate(Recorder.begin()), {key: Qt.Key_R, modifiers: Qt.MetaModifier, nativeScanCode: 27});
            recorded = Recorder.release(recorded, {key: Qt.Key_R, modifiers: 0, nativeScanCode: 27});
            panel.applyRecordingState(recorded);
            if (panel.formShortcut !== "SUPER + R" || !panel.formDirty || panel.changeCount !== 0) throw new Error("recording must only fill form");
            panel.stage();
            if (panel.draft.overrides.first.keys !== "SUPER + R") throw new Error("recorded chord not staged");
            panel.editRow(panel.rows[0]);
            panel.requestSystemReset(); panel.confirm();
            if (panel.changeCount !== 0 || panel.rows[0].keys !== "SUPER + K") throw new Error("system reset did not restore default");
            panel.editRow(panel.rows[0]);
            panel.applyRecordingState(Recorder.cancel(Recorder.begin()));
            if (panel.formShortcut !== "SUPER + K" || panel.formDirty) throw new Error("cancel changed form");
            panel.stage();
            if (panel.changeCount !== 0) throw new Error("unchanged form should not stage a change");
            panel.editRow(panel.rows[0]);
            panel.confirmAction = "delete"; panel.confirm();
            if (panel.changeCount !== 1 || panel.conflictCount !== 0) throw new Error("staged delete failure");
            panel.editing = false;
            panel.apply();
        }
    }
    Timer {
        interval: 1100; running: true
        onTriggered: {
            if (panel.busy || panel.error || panel.changeCount !== 0 || panel.snapshot.revision !== "saved") throw new Error("stdin Apply roundtrip failed: " + panel.error);
            panel.request("apply", {generation: "reject"});
        }
    }
    Timer {
        interval: 1800; running: true
        onTriggered: {
            if (panel.busy || panel.error !== "fixture rejection" || panel.snapshot.revision !== "saved") throw new Error("error response handling failed");
            panel.recordingState = Recorder.begin();
        }
    }
    Timer {
        interval: 4300; running: true
        onTriggered: {
            if (panel.recording || panel.recordingNotice.indexOf("not granted") < 0) throw new Error("inhibition timeout failed");
            panel.editing = true;
            panel.recordingState = Recorder.activate(Recorder.begin());
            panel.editing = false;
            if (panel.recording) throw new Error("close failed to release recorder");
            console.log("KEYBINDINGS_QML_SMOKE_OK");
            Qt.quit();
        }
    }
}
''')
    result = subprocess.run(["qs", "-p", str(path / "shell.qml"), "--no-color"], env={**os.environ, "QT_QPA_PLATFORM": "wayland", "QT_QUICK_BACKEND": "software"}, capture_output=True, text=True, timeout=15)
    output = result.stdout + result.stderr
    print(output)
    if result.returncode or "KEYBINDINGS_QML_SMOKE_OK" not in output:
        raise SystemExit("QML smoke test failed")
    bad = [line for line in output.splitlines() if any(word in line for word in ("ReferenceError", "TypeError", "SyntaxError", "Unable to assign", "Binding loop", "Cannot assign", "is not a type", "Error:"))]
    if bad:
        raise SystemExit("QML runtime errors: " + "\n".join(bad))
