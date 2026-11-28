import QtQuick
import QtQuick.Controls as Controls
import qs.Commons as Commons

Controls.TextField {
    id: control
    implicitHeight: 38
    leftPadding: 10
    rightPadding: 10
    color: Commons.Color.foreground
    selectionColor: Commons.Color.accent
    selectedTextColor: Commons.Color.background
    placeholderTextColor: Qt.rgba(Commons.Color.foreground.r, Commons.Color.foreground.g, Commons.Color.foreground.b, 0.6)
    font.family: Commons.Style.font.family
    font.pixelSize: Commons.Style.font.body
    background: Rectangle {
        color: Commons.Style.normalFillFor(Commons.Color.foreground, Commons.Color.accent)
        radius: Commons.Style.cornerRadius
        border.width: 1
        border.color: control.activeFocus ? Commons.Color.accent : Commons.Color.popups.border
    }
}
