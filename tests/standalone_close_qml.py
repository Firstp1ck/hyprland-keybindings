#!/usr/bin/env python3
"""An updater close request must leave recording, transfers and drafts untouched."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="keybindings-close-") as temp:
    root = Path(temp)
    for name in ("Commons", "Ui"):
        shutil.copytree(ROOT / name, root / name)
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js"):
        shutil.copy2(ROOT / name, root / name)
    panel = root / "Keybindings.qml"
    # Keep the real opened-state logic while preventing a desktop window.
    panel.write_text(panel.read_text().replace("visible: root.standalone && root.opened", "visible: false"))
    shell = (ROOT / "shell.qml").read_text().replace("import QtQuick", 'import QtQuick\nimport "Recorder.js" as Recorder').replace("IpcHandler {", "IpcHandler {\n        id: ipc")
    shell = shell.replace('Component.onCompleted: editor.open("")', '''
    function check(ok, message) { if (!ok) { console.error("TEST_FAILURE " + message); Qt.exit(1); } }
    Timer {
        interval: 100; running: true
        onTriggered: {
            editor.snapshot = {revision: "fixture", generation: "fixture", rows: [], warnings: [], orphans: [],
                state: {version: 1, overrides: {}, additions: []}};
            editor.opened = true;
            editor.busy = true;
            editor.requestAction = "preview-import";
            editor.transferPanel.visible = true;
            check(ipc.close() === false, "busy close must refuse");
            check(editor.busy && !editor.transferTimedOut && editor.transferPanel.visible, "close cancelled an active transfer");
            editor.busy = false;
            editor.transferPanel.confirmingReplace = true;
            check(ipc.close() === false, "open transfer must refuse");
            check(editor.transferPanel.visible && editor.transferPanel.confirmingReplace, "close erased transfer choices");
            editor.transferPanel.visible = false;
            editor.recordingState = Recorder.begin();
            check(ipc.close() === false && editor.recording, "close aborted recording");
            editor.recordingState = Recorder.idle();
            editor.formDirty = true;
            check(ipc.close() === false && editor.formDirty && !editor.confirmAction, "close changed dirty form");
            editor.formDirty = false;
            editor.draft = {version: 1, overrides: {}, additions: [
                {id: "draft", keys: "SUPER + K", description: "Fixture", category: "Custom", command: "true", submap: "", options: {}}]};
            check(ipc.close() === false && editor.changeCount === 1, "close erased staged changes");
            editor.draft = {version: 1, overrides: {}, additions: []};
            check(ipc.close() === true && !editor.opened, "clean close failed");
            console.log("STANDALONE_UPDATE_CLOSE_QML_OK");
            Qt.quit();
        }
    }
''')
    (root / "shell.qml").write_text(shell)
    result = subprocess.run(["qs", "-p", str(root / "shell.qml"), "--no-color"],
                            env={**os.environ, "QT_QPA_PLATFORM": "wayland", "QT_QUICK_BACKEND": "software"},
                            capture_output=True, text=True, timeout=10)
    output = result.stdout + result.stderr
    print(output)
    errors = [line for line in output.splitlines() if any(token in line for token in
              ("ReferenceError", "TypeError", "SyntaxError", "Unable to assign", "TEST_FAILURE"))]
    if result.returncode or errors or "STANDALONE_UPDATE_CLOSE_QML_OK" not in output:
        raise SystemExit("Standalone updater close check failed")
