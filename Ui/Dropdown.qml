import QtQuick
import QtQuick.Controls.Basic as Controls
import qs.Commons as Commons

Controls.ComboBox {
    id: control
    property string label: ""
    property var options: []
    property string value: ""
    signal changed(string value)
    model: options
    textRole: "label"
    valueRole: "value"
    implicitHeight: Commons.Style.field
    font.family: Commons.Style.font.family
    font.pixelSize: Commons.Style.font.button
    onValueChanged: syncSelection()
    onOptionsChanged: syncSelection()
    function syncSelection() {
        currentIndex = options.findIndex(function(option) { return option.value === control.value; });
    }
    onActivated: { value = currentValue; changed(value); }
    contentItem: Text {
        text: control.displayText
        color: Commons.Color.foreground
        font: control.font
        leftPadding: 10
        rightPadding: 26
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    indicator: Text {
        x: control.width - width - 12
        anchors.verticalCenter: parent.verticalCenter
        text: "▾"
        color: Commons.Color.muted
        font: control.font
    }
    background: Rectangle {
        color: control.hovered ? Commons.Color.hover : "transparent"
        radius: Commons.Style.cornerRadius
        border.width: 1
        border.color: control.activeFocus || control.popup.visible ? Commons.Color.accent : Commons.Color.popups.border
    }
    delegate: Controls.ItemDelegate {
        id: option
        required property var modelData
        required property int index
        width: ListView.view ? ListView.view.width : control.width
        implicitHeight: 28
        leftPadding: 10
        highlighted: control.highlightedIndex === index
        contentItem: Text {
            text: option.modelData.label
            color: option.highlighted ? Commons.Color.accent : Commons.Color.foreground
            font: control.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
        background: Rectangle {
            radius: Commons.Style.cornerRadius
            color: option.highlighted ? Commons.Color.hover : "transparent"
        }
    }
    popup: Controls.Popup {
        y: control.height + 2
        width: control.width
        padding: 4
        contentItem: ListView {
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            boundsBehavior: Flickable.StopAtBounds
            clip: true
        }
        background: Rectangle {
            radius: Commons.Style.cornerRadius
            color: Commons.Color.background
            border.color: Commons.Color.popups.border
        }
    }
}
