#!/usr/bin/env python3
"""Opt-in visible recorder test. No synthetic keys, backend writes, or real actions."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--visible", action="store_true", help="Approve a brief focused test panel in the current Wayland session")
if not parser.parse_args().visible:
    raise SystemExit("Pass --visible to open the temporary recorder panel.")
root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="keybindings-recorder-") as tmp:
    path = Path(tmp)
    for name in ("Commons", "Ui"):
        (path / name).symlink_to((Path("/usr/share/omarchy/shell") if Path("/usr/share/omarchy/shell").is_dir() else ROOT) / name)
    (path / "plugin").mkdir()
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js", "backend.py"):
        shutil.copy2(root / name, path / "plugin" / name)
    (path / "plugin/backend.py").write_text('raise SystemExit("Visible recorder test must never call the backend")\n')
    (path / "shell.qml").write_text('''import QtQuick
import Quickshell
import "plugin" as Editor
ShellRoot {
    Editor.Keybindings { id: panel }
    Component.onCompleted: {
        panel.snapshot = {ok:true, revision:"fixture", generation:"fixture", warnings:[], orphans:[], state:{version:1, overrides:{}, additions:[]},
            rows:[{id:"test", keys:"SUPER + K", description:"Recorder verification", source:"test fixture", system_default:true, submap:"", options:{}}]};
        panel.opened = true;
        panel.editRow(panel.rows[0]);
    }
    Timer { interval:350; running:true; onTriggered:panel.beginRecording() }
    Timer {
        interval:1500; running:true
        onTriggered: {
            if (panel.recordingState.phase !== "listening") throw new Error("inhibition not active: " + panel.recordingState.phase + " / " + panel.recordingNotice);
            console.log("RECORDER_INHIBITION_ACTIVE");
            panel.cancelRecording();
            if (panel.recording || panel.formShortcut !== "SUPER + K" || panel.formDirty || panel.changeCount) throw new Error("cancel did not leave the form unchanged");
            console.log("RECORDER_CANCEL_UNCHANGED");
            panel.beginRecording();
        }
    }
    Timer {
        interval:2600; running:true
        onTriggered: {
            if (panel.recordingState.phase !== "listening") throw new Error("second activation failed");
            panel.close();
            if (panel.recording || panel.opened) throw new Error("close failed to clean up recording");
            console.log("RECORDER_VISIBLE_SMOKE_OK");
            Qt.quit();
        }
    }
}
''')
    result = subprocess.run(["qs", "-p", str(path / "shell.qml"), "--no-color"], env={**os.environ, "QT_QPA_PLATFORM":"wayland"}, capture_output=True, text=True, timeout=10)
    output = result.stdout + result.stderr
    print(output)
    if result.returncode or "RECORDER_VISIBLE_SMOKE_OK" not in output or "Error:" in output:
        raise SystemExit("Visible recorder test failed")
