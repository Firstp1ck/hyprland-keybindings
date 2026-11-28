#!/usr/bin/env python3
"""Check transfer cancellation and the real 15-second deadline with a sleeping fake backend."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="keymap-process-") as tmp:
    root = Path(tmp)
    for name in ("Commons", "Ui"):
        (root / name).symlink_to((Path("/usr/share/omarchy/shell") if Path("/usr/share/omarchy/shell").is_dir() else ROOT) / name)
    plugin = root / "plugin"; plugin.mkdir()
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js"):
        shutil.copy2(ROOT / name, plugin / name)
    (plugin / "backend.py").write_text('import json, sys, time\njson.load(sys.stdin)\ntime.sleep(25)\nprint(json.dumps({"ok": True}))\n')
    (root / "shell.qml").write_text('''import QtQuick
import Quickshell
import "plugin" as Editor
ShellRoot {
    Editor.Keybindings { id: panel }
    function check(ok, message) { if (!ok) { console.error("TEST_FAILURE " + message + " / " + panel.error); Qt.exit(1); } }
    Component.onCompleted: {
        panel.snapshot = {revision: "fixture", generation: "fixture", rows: [], warnings: [], orphans: [], state: {version: 1, overrides: {}, additions: []}};
        panel.draft = {version: 1, overrides: {}, additions: []};
        panel.openTransfer("import");
        panel.request("preview-import", {fixture: true});
    }
    Timer {
        interval: 300; running: true
        onTriggered: {
            check(panel.busy, "fixture was not running");
            panel.transferPanel.cancel();
        }
    }
    Timer {
        interval: 1800; running: true
        onTriggered: {
            check(!panel.busy && panel.error.indexOf("cancelled") >= 0 && !panel.transferPanel.preview, "cancel did not terminate transfer");
            panel.request("preview-import", {fixture: true});
        }
    }
    Timer {
        interval: 18000; running: true
        onTriggered: {
            check(!panel.busy && panel.error.indexOf("timed out") >= 0 && !panel.transferPanel.preview, "deadline did not terminate transfer");
            check(panel.snapshot.revision === "fixture" && panel.changeCount === 0, "failure altered snapshot/draft");
            console.log("KEYMAP_PROCESS_QML_OK"); Qt.quit();
        }
    }
}
''')
    result = subprocess.run(["qs", "-p", str(root / "shell.qml"), "--no-color"], env={**os.environ, "QT_QPA_PLATFORM": "wayland", "QT_QUICK_BACKEND": "software"}, capture_output=True, text=True, timeout=24)
    output = result.stdout + result.stderr; print(output)
    assert result.returncode == 0 and "KEYMAP_PROCESS_QML_OK" in output, "Process timeout/cancel test failed"
    errors = [line for line in output.splitlines() if any(word in line for word in ("ReferenceError", "TypeError", "SyntaxError", "Unable to assign", "Binding loop", "Cannot assign", "TEST_FAILURE"))]
    assert not errors, "QML runtime errors: " + "\n".join(errors)
