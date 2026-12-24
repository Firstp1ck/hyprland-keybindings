pragma Singleton
import QtQuick

// Standalone only: Omarchy resolves qs.Commons from its own shell.
// The values are those of Quickshell Music, Calendar and Launcher and of the Waybar style they share.
QtObject {
    id: root
    readonly property color background: "#11111b"
    readonly property color foreground: "#cdd6f4"
    readonly property color accent: "#96d8ff"
    readonly property color urgent: "#ff7b92"
    readonly property color warning: "#f9e2af"
    readonly property color muted: "#a6adc8"
    readonly property color hover: "#122646"
    readonly property color line: Qt.alpha(accent, 0.22)
    readonly property QtObject popups: QtObject { readonly property color border: root.line }
    readonly property QtObject menu: QtObject { readonly property color scrim: "#99000000" }
}
