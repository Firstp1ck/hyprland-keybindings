import QtQuick
import QtQuick.Controls.Basic as Controls
import qs.Commons as Commons

Controls.TextField {
    id: control
    implicitHeight: Commons.Style.field
    leftPadding: 10
    rightPadding: 10
    color: enabled ? Commons.Color.foreground : Qt.alpha(Commons.Color.muted, 0.5)
    selectionColor: Commons.Color.accent
    selectedTextColor: Commons.Color.background
    placeholderTextColor: Commons.Color.muted
    font.family: Commons.Style.font.family
    font.pixelSize: Commons.Style.font.body
    background: Rectangle {
        color: "transparent"
        radius: Commons.Style.cornerRadius
        border.width: 1
        border.color: control.activeFocus ? Commons.Color.accent : Commons.Color.popups.border
    }
}
