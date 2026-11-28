pragma Singleton
import QtQuick

QtObject {
    readonly property color background: "#1e1e2e"
    readonly property color foreground: "#cdd6f4"
    readonly property color accent: "#89b4fa"
    readonly property color urgent: "#f38ba8"
    readonly property QtObject popups: QtObject { readonly property color border: "#585b70" }
    readonly property QtObject menu: QtObject { readonly property color scrim: "#99000000" }
}
