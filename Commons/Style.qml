pragma Singleton
import QtQuick

QtObject {
    readonly property real cornerRadius: 8
    readonly property QtObject font: QtObject {
        readonly property string family: "sans-serif"
        readonly property int body: 14
        readonly property int bodySmall: 12
        readonly property int caption: 11
    }
    function space(value) { return value; }
    function normalFillFor(foreground, accent) { return Qt.rgba(foreground.r, foreground.g, foreground.b, 0.04); }
    function hoverFillFor(foreground, accent) { return Qt.rgba(accent.r, accent.g, accent.b, 0.12); }
    function selectedFillFor(foreground, accent) { return Qt.rgba(accent.r, accent.g, accent.b, 0.22); }
}
