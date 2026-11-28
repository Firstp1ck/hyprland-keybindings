import QtQuick
import QtQuick.Controls as Controls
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
    implicitHeight: 38
    font.family: Commons.Style.font.family
    font.pixelSize: Commons.Style.font.body
    onValueChanged: syncSelection()
    onOptionsChanged: syncSelection()
    function syncSelection() {
        currentIndex = options.findIndex(function(option) { return option.value === control.value; });
    }
    onActivated: { value = currentValue; changed(value); }
    contentItem: Text {
        text: control.displayText
        color: Commons.Color.foreground
        leftPadding: 10
        rightPadding: 26
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    background: Rectangle {
        color: Commons.Color.background
        radius: Commons.Style.cornerRadius
        border.width: 1
        border.color: control.activeFocus ? Commons.Color.accent : Commons.Color.popups.border
    }
    delegate: Controls.ItemDelegate {
        required property var modelData
        required property int index
        width: control.width
        text: modelData.label
        highlighted: control.highlightedIndex === index
        palette.text: Commons.Color.foreground
    }
    palette.window: Commons.Color.background
    palette.text: Commons.Color.foreground
    palette.highlight: Commons.Color.accent
}
