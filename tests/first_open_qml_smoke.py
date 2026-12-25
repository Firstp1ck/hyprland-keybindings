#!/usr/bin/env python3
"""Hidden first-open QML test with fake status/setup and backend commands only."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
# A space also exercises percent-decoding of Qt.resolvedUrl before process launch.
with tempfile.TemporaryDirectory(prefix="keybindings setup qml ") as temp:
    path = Path(temp)
    plugin = path / "plugin"
    plugin.mkdir()
    for name in ("Commons", "Ui"):
        (path / name).symlink_to((Path("/usr/share/omarchy/shell") if Path("/usr/share/omarchy/shell").is_dir() else ROOT) / name)
    for name in ("Keybindings.qml", "MapTransfer.qml", "Model.js", "Recorder.js"):
        shutil.copy2(ROOT / name, plugin / name)
    (plugin / "install.py").write_text('''import json, pathlib, sys, time
root = pathlib.Path(__file__).parent
assert sys.dont_write_bytecode, "Panel commands must disable bytecode writes"
action = sys.argv[1]
with (root / "calls").open("a") as log: log.write(action + "\\n")
if action == "status":
    if "--first-run" in sys.argv:
        assert sys.argv[2:] == ["--mode", "standalone", "--first-run"]
        print(json.dumps({"ok": True, "setupRequired": True}))
    else:
        print(json.dumps({"ok": True, "setupRequired": not (root / "ready").exists()}))
elif action == "setup":
    calls = (root / "calls").read_text().splitlines().count("setup")
    time.sleep(0.15)
    result = {"ok": True, "mode": "setup", "shortcuts_unchanged": True, "backup": "fixture-backup"}
    if calls == 1:
        print(json.dumps(result))
        print("Fixture nonzero failure", file=sys.stderr)
        sys.exit(1)
    if calls == 2:
        print(json.dumps({"ok": False, "error": "Fixture refused setup"}))
    else:
        (root / "ready").write_text("ready")
        print(json.dumps(result))
elif action == "install":
    assert sys.argv[2:] == ["--mode", "standalone"]
    print(json.dumps({"ok": True, "mode": "install", "shortcuts_unchanged": True, "backup": "fixture-backup"}))
else: raise SystemExit("Unexpected installer action")
''')
    (plugin / "backend.py").write_text('''import json, pathlib, sys
root = pathlib.Path(__file__).parent
assert sys.argv[1] == "list"
assert (root / "ready").exists(), "List must not run before confirmed successful setup"
with (root / "calls").open("a") as log: log.write("list\\n")
print(json.dumps({"ok": True, "revision": "fixture", "generation": "fixture", "warnings": [], "orphans": [],
    "state": {"version": 1, "overrides": {}, "additions": []},
    "rows": [{"id": "fixture", "keys": "SUPER + K", "description": "Fixture", "source": "fixture.lua", "submap": "", "options": {}}],
    "setupCalls": (root / "calls").read_text().splitlines().count("setup")}))
''')
    (path / "shell.qml").write_text('''import QtQuick
import Quickshell
import "plugin" as Editor
ShellRoot {
    id: test
    property int step: 0
    property int ticks: 0
    property int cancelledAt: 0
    Editor.Keybindings { id: panel }
    Editor.Keybindings { id: existing }
    Editor.Keybindings { id: ordering }
    Component.onCompleted: {
        // Receiving exit before both streams must not complete a request early.
        ordering.busy = true; ordering.requestAction = "setup";
        ordering.processExited = true; ordering.processExitCode = 1;
        ordering.received = true; ordering.stderrReceived = false;
        ordering.responseText = '{"ok":true}';
        ordering.finishRequest();
        if (!ordering.busy) throw new Error("request finished before stderr");
        ordering.stderrReceived = true; ordering.stderrText = "fixture exit failure";
        ordering.finishRequest();
        if (ordering.busy || ordering.error !== "fixture exit failure") throw new Error("nonzero exit was accepted");
        panel.load();
    }
    Timer {
        interval: 100; running: true; repeat: true
        onTriggered: {
            test.ticks++;
            if (test.ticks > 100) throw new Error("first-open test timed out at step " + test.step + ": " + panel.error);
            if (test.step === 0) {
                if (panel.busy) return;
                if (!panel.setupRequired || panel.confirmAction !== "setup" || panel.snapshot) throw new Error("fresh installation did not prompt");
                panel.confirmAction = ""; // Same action as Not now and Escape.
                test.cancelledAt = test.ticks; test.step = 1;
            } else if (test.step === 1) {
                if (test.ticks - test.cancelledAt < 3) return;
                if (panel.busy || panel.requestAction !== "status" || panel.snapshot) throw new Error("cancel started setup");
                panel.confirmAction = "setup";
                panel.confirm(); panel.confirm(); // Duplicate activation must be ignored.
                if (!panel.busy) throw new Error("Confirm did not start setup");
                test.step = 2;
            } else if (test.step === 2) {
                if (panel.busy) return;
                if (!panel.setupRequired || panel.snapshot || panel.confirmAction !== "setup" || panel.error !== "Fixture nonzero failure")
                    throw new Error("nonzero setup exit was not retained as a failure: " + panel.error);
                panel.confirm(); test.step = 3;
            } else if (test.step === 3) {
                if (panel.busy) return;
                if (!panel.setupRequired || panel.snapshot || panel.confirmAction !== "setup" || panel.error !== "Fixture refused setup")
                    throw new Error("setup refusal was not shown: " + panel.error);
                panel.confirm(); test.step = 4;
            } else if (test.step === 4) {
                if (panel.busy || !panel.snapshot) return;
                if (panel.error || panel.setupRequired || panel.confirmAction || panel.rows.length !== 1 || panel.snapshot.setupCalls !== 3)
                    throw new Error("successful setup did not load bindings exactly once: " + panel.error);
                if (panel.notice.indexOf("fixture-backup") < 0) throw new Error("setup backup not shown");
                existing.load(); test.step = 5;
            } else if (test.step === 5) {
                if (existing.busy || !existing.snapshot) return;
                if (existing.error || existing.setupRequired || existing.confirmAction || existing.snapshot.setupCalls !== 3)
                    throw new Error("configured installation attempted setup");
                console.log("FIRST_OPEN_SETUP_QML_SMOKE_OK");
                Qt.quit();
            }
        }
    }
}
''')
    result = subprocess.run(["qs", "-p", str(path / "shell.qml"), "--no-color"],
        env={**os.environ, "QT_QPA_PLATFORM": "wayland", "QT_QUICK_BACKEND": "software"},
        capture_output=True, text=True, timeout=15)
    output = result.stdout + result.stderr
    print(output)
    assert result.returncode == 0 and "FIRST_OPEN_SETUP_QML_SMOKE_OK" in output, "First-open QML smoke failed"
    bad = ("ReferenceError", "TypeError", "SyntaxError", "Unable to assign", "Binding loop", "Cannot assign", "is not a type", "Error:")
    assert not any(word in output for word in bad), "QML runtime error"
    assert (plugin / "calls").read_text().splitlines() == ["status", "setup", "setup", "setup", "list", "status", "list"]
    assert not (plugin / "__pycache__").exists(), "Status/setup wrote into the watched plugin directory"
    print("Verified: cancel has no setup side effect; Confirm is single-flight; errors remain visible; success loads bindings; existing installs skip setup.")

    panel = plugin / "Keybindings.qml"
    panel.write_text(panel.read_text().replace("visible: root.standalone && root.opened", "visible: false")
                     .replace("visible: !root.standalone && root.opened", "visible: false"))
    shell = (ROOT / "shell.qml").read_text().replace("import Quickshell.Io", 'import Quickshell.Io\nimport "plugin"')
    shell = shell.replace('Component.onCompleted: editor.open("")', '''
    Component.onCompleted: editor.open("")
    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: {
            if (editor.busy) return;
            if (!editor.firstRun || !editor.setupRequired || editor.confirmAction !== "setup" || editor.error) {
                console.error("APPIMAGE_FIRST_RUN_NOT_READY " + editor.error);
                Qt.exit(1);
                return;
            }
            stop();
            if (Quickshell.env("FIXTURE_CANCEL_SETUP") === "1") editor.cancelConfirmation();
            else editor.confirm();
        }
    }
''')
    (path / "shell.qml").write_text(shell)
    (plugin / "calls").write_text("")
    for cancel, expected in (("1", 0), ("0", 42)):
        result = subprocess.run(["qs", "-p", str(path / "shell.qml"), "--no-color"], env={
            **os.environ, "QT_QPA_PLATFORM": "wayland", "QT_QUICK_BACKEND": "software",
            "KEYBINDINGS_FIRST_RUN": "1", "FIXTURE_CANCEL_SETUP": cancel,
        }, capture_output=True, text=True, timeout=10)
        output = result.stdout + result.stderr
        print(output)
        assert result.returncode == expected and not any(word in output for word in bad), "AppImage setup QML smoke failed"
    assert (plugin / "calls").read_text().splitlines() == ["status", "status", "install"]
    print("Verified: bundled shell exits cleanly on cancel and requests installed-editor handoff after successful setup.")
