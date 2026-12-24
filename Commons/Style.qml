pragma Singleton
import QtQuick
import qs.Commons as Commons

QtObject {
    readonly property real cornerRadius: 6
    readonly property real frameRadius: 10
    readonly property int inset: 16
    readonly property int gap: 10
    readonly property int control: 32
    readonly property int field: 34
    readonly property int bar: 3 // the accent beside the selected row
    readonly property QtObject font: QtObject {
        // Not every machine has the Nerd Font, and Qt would fall back to a proportional one.
        readonly property string family: Qt.fontFamilies().indexOf("JetBrainsMono Nerd Font") >= 0 ? "JetBrainsMono Nerd Font" : "monospace"
        readonly property int heading: 17
        readonly property int body: 14
        readonly property int button: 13
        readonly property int bodySmall: 12
        readonly property int caption: 11
    }
    function space(value) { return value; }
    function normalFillFor(foreground, accent) { return "transparent"; }
    function hoverFillFor(foreground, accent) { return Commons.Color.hover; }
    function pressedFillFor(foreground, accent) { return Commons.Color.line; }
    function selectedFillFor(foreground, accent) { return Qt.alpha(accent, 0.12); }
}
