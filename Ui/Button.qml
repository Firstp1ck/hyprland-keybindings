import QtQuick
import QtQuick.Controls.Basic as Controls
import qs.Commons as Commons

Controls.Button {
    id: control
    property bool focusable: true
    property bool bordered: true
    property bool selected: false
    property bool leftAlign: false
    property color foreground: Commons.Color.foreground
    readonly property bool lit: (selected || hovered) && Qt.colorEqual(foreground, Commons.Color.foreground)
    readonly property color hoverFill: Commons.Style.hoverFillFor(Commons.Color.foreground, Commons.Color.accent)
    readonly property color selectedFill: Commons.Style.selectedFillFor(Commons.Color.foreground, Commons.Color.accent)
    focusPolicy: focusable ? Qt.StrongFocus : Qt.NoFocus
    implicitHeight: Commons.Style.control
    implicitWidth: contentItem.implicitWidth + leftPadding + rightPadding
    padding: 0
    leftPadding: 12
    rightPadding: 12
    hoverEnabled: true
    contentItem: Text {
        text: control.text
        color: control.lit ? Commons.Color.accent : control.foreground
        font.family: Commons.Style.font.family
        font.pixelSize: Commons.Style.font.button
        font.bold: true
        horizontalAlignment: control.leftAlign ? Text.AlignLeft : Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    background: Rectangle {
        radius: Commons.Style.cornerRadius
        color: control.down ? Commons.Style.pressedFillFor(Commons.Color.foreground, Commons.Color.accent)
            : control.hovered ? (control.selected ? Qt.tint(control.hoverFill, control.selectedFill) : control.hoverFill)
            : control.selected ? control.selectedFill : "transparent"
        border.width: 1
        border.color: control.activeFocus ? Commons.Color.accent : control.bordered ? Commons.Color.popups.border : "transparent"
    }
}
