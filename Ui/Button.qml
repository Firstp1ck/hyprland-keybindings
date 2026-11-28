import QtQuick
import QtQuick.Controls as Controls
import qs.Commons as Commons

Controls.Button {
    id: control
    property bool focusable: true
    property bool bordered: true
    property bool selected: false
    property bool leftAlign: false
    property color foreground: Commons.Color.foreground
    focusPolicy: focusable ? Qt.StrongFocus : Qt.NoFocus
    implicitHeight: 36
    implicitWidth: contentItem.implicitWidth + 24
    hoverEnabled: true
    contentItem: Text {
        text: control.text
        color: control.foreground
        font.family: Commons.Style.font.family
        font.pixelSize: Commons.Style.font.body
        horizontalAlignment: control.leftAlign ? Text.AlignLeft : Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        textFormat: Text.PlainText
    }
    background: Rectangle {
        radius: Commons.Style.cornerRadius
        color: control.selected || control.down ? Commons.Style.selectedFillFor(Commons.Color.foreground, Commons.Color.accent)
            : control.hovered ? Commons.Style.hoverFillFor(Commons.Color.foreground, Commons.Color.accent) : "transparent"
        border.width: control.bordered || control.activeFocus ? 1 : 0
        border.color: control.activeFocus ? Commons.Color.accent : Commons.Color.popups.border
    }
}
