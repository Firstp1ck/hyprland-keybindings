import QtQuick
import Quickshell
import Quickshell.Io

ShellRoot {
    Keybindings {
        id: editor
        hostMode: "standalone"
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
