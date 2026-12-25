//@ pragma Env QT_QUICK_CONTROLS_STYLE = Basic
//@ pragma AppId quickshell.keybindings
import QtQuick
import Quickshell
import Quickshell.Io

ShellRoot {
    Keybindings {
        id: editor
        hostMode: "standalone"
        firstRun: Quickshell.env("KEYBINDINGS_FIRST_RUN") === "1"
        // launch.py opens the canonical installed editor after this bundle exits.
        onFirstRunInstalled: Qt.exit(42)
        onOpenedChanged: if (!opened) Qt.quit()
    }
    IpcHandler {
        target: "editor"
        function toggle(): void { if (editor.opened) editor.dismiss(); else editor.open(""); }
        function close(): bool {
            if (editor.busy || editor.recording || editor.transferPanel.visible || editor.changeCount || editor.formDirty)
                return false;
            editor.close();
            return !editor.opened;
        }
    }
    Component.onCompleted: editor.open("")
}
