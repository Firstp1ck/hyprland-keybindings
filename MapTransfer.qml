import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import QtQuick.Dialogs
import Quickshell
import qs.Commons as Commons
import qs.Ui as Ui
import "Model.js" as Model

Rectangle {
    id: transfer
    objectName: "mapTransfer"
    property var host
    property string operation: "import"
    property string mode: "merge"
    property string source: "saved"
    property var preview: null
    property var resolutions: ({})
    property var sourceFile: null
    property string requestDraft: ""
    property bool confirmingReplace: false
    property bool partialConfirmed: false
    property bool showOverlaps: false
    property bool saveAfterCheck: false
    property bool customDestination: false
    property string exportStamp: ""
    property var directoryFiles: []
    property string directoryRequest: ""
    property string listedDirectory: ""
    property bool directoryExists: false
    property int directorySkipped: 0
    readonly property string defaultExportDirectory: host && host.snapshot ? (host.snapshot.exportDirectory || "") : ""
    readonly property var exportState: !host ? null : source === "staged" ? host.draft : (host.snapshot ? host.snapshot.state : null)
    onSourceChanged: invalidate()
    readonly property bool picking: picker.visible || folderPicker.visible
    readonly property var previewRows: preview && preview.state ? Model.derive(host.snapshot.rows, preview.state, host.keyNames) : []
    readonly property var overlaps: Model.conflicts(previewRows)
    readonly property string overlapDetails: previewRows.filter(function(row) { return !!overlaps[row.id]; }).map(function(row) { return row.displayKeys + " · " + row.displayDescription; }).join("\n")
    visible: false
    onVisibleChanged: if (!visible && host) host.focusAfterTransfer()
    color: Commons.Color.background
    border.color: host.frameColor
    border.width: host.overlayBorder
    radius: host.overlayRadius

    function begin(kind) {
        operation = kind; mode = "merge"; source = "saved";
        resolutions = {}; sourceFile = null; preview = null; confirmingReplace = false; partialConfirmed = false;
        customDestination = false;
        exportStamp = new Date().toISOString().replace(/[-:.]/g, "");
        mapName.text = "My shortcuts"; pathField.text = "";
        directoryField.text = defaultExportDirectory;
        directoryFiles = []; listedDirectory = ""; directorySkipped = 0; directoryExists = false;
        if (kind === "export") updateDefaultPath();
        host.error = ""; visible = true;
        if (kind === "import") refreshMaps();
        Qt.callLater(function() { if (visible && operation === "export") exportSave.forceActiveFocus(); });
    }
    function invalidate() {
        preview = null; confirmingReplace = false; partialConfirmed = false; saveAfterCheck = false;
    }
    function updateDefaultPath() {
        if (operation !== "export" || customDestination || !defaultExportDirectory) return;
        var stem = mapName.text.replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80) || "shortcuts";
        pathField.text = defaultExportDirectory + "/" + stem + "-" + exportStamp + ".keymap.json";
    }
    function failed() {
        invalidate(); resolutions = {}; sourceFile = null;
        if (host.requestAction === "list-maps") { directoryFiles = []; listedDirectory = ""; }
    }
    function clearSelection() {
        invalidate(); resolutions = {}; sourceFile = null; pathField.text = "";
    }
    function directoryEdited() {
        clearSelection(); directoryFiles = []; listedDirectory = ""; directorySkipped = 0;
    }
    function refreshMaps() {
        if (host.busy || !visible || operation !== "import") return;
        directoryEdited();
        directoryRequest = directoryField.text;
        host.request("list-maps", {directory: directoryRequest});
    }
    function pickDirectory() {
        invalidate();
        var start = directoryExists ? directoryField.text : defaultExportDirectory.slice(0, defaultExportDirectory.lastIndexOf("/"));
        folderPicker.currentFolder = fileUrl(start || Quickshell.env("HOME"));
        folderPicker.open();
    }
    function selectedDirectory(url) {
        if (host.busy) return;
        var value = url.toString();
        if (value.indexOf("file:///") !== 0) { host.error = "Choose a local directory."; return; }
        try { directoryField.text = decodeURIComponent(value.slice(7)); }
        catch (err) { host.error = "Could not decode the directory name."; return; }
        refreshMaps();
    }
    function selectMap(entry) {
        if (host.busy || !directoryFiles.some(function(row) { return row.path === entry.path && row.file === entry.file; })) return;
        selected(fileUrl(entry.path), entry.file);
    }
    function cancel() {
        if (host.busy) { host.cancelTransferRequest(); return; }
        picker.close(); folderPicker.close(); visible = false; invalidate(); host.error = "";
    }
    function fileUrl(path) {
        return "file://" + path.split("/").map(function(part) { return encodeURIComponent(part); }).join("/");
    }
    function pick() {
        invalidate();
        picker.fileMode = operation === "export" ? FileDialog.SaveFile : FileDialog.OpenFile;
        picker.title = operation === "export" ? "Export keybind map" : "Import keybind map";
        picker.currentFolder = fileUrl(operation === "export" && pathField.text.indexOf("/") === 0 ? pathField.text.slice(0, pathField.text.lastIndexOf("/")) : defaultExportDirectory);
        if (operation === "export") picker.selectedFile = fileUrl(pathField.text);
        picker.open();
    }
    function selected(url, expectedFile) {
        if (host.busy) return;
        var value = url.toString();
        if (value.indexOf("file:///") !== 0) { host.error = "Choose a local file."; return; }
        try { customDestination = true; pathField.text = decodeURIComponent(value.slice(7)); resolutions = {}; sourceFile = expectedFile || null; }
        catch (err) { host.error = "Could not decode the selected filename."; return; }
        invalidate();
        review();
    }
    function requestData() {
        return {revision: host.snapshot.revision, generation: host.snapshot.generation,
            state: Model.clone(host.draft), path: pathField.text};
    }
    function review(thenSave) {
        if (host.busy || !host.snapshot) return;
        invalidate();
        saveAfterCheck = operation === "export" && thenSave === true;
        requestDraft = JSON.stringify(host.draft);
        var data = requestData();
        if (operation === "import") {
            data.mode = mode; data.resolutions = resolutions; data.file = sourceFile;
            host.request("preview-import", data);
        } else {
            data.name = mapName.text; data.source = source;
            host.request("export-check", data);
        }
    }
    function resolve(key, field, value) {
        if (host.busy) return;
        var next = Model.clone(resolutions);
        next[key] = next[key] || {};
        if (field.indexOf("fields.") === 0) {
            next[key].fields = next[key].fields || {};
            next[key].fields[field.slice(7)] = value;
        } else next[key][field] = value;
        resolutions = next;
        review();
    }
    function stage(confirmed) {
        if (!preview || host.busy || preview.blocked) return;
        if (mode === "replace" && !confirmed) { confirmingReplace = true; return; }
        if (mode === "replace" && preview.skipped && !partialConfirmed) {
            host.error = "Review skipped entries and confirm the partial replacement first."; return;
        }
        var data = requestData();
        data.mode = mode; data.resolutions = resolutions; data.preview = preview.preview; data.file = sourceFile;
        data.confirmReplace = mode === "replace" && confirmed === true;
        data.confirmPartial = partialConfirmed;
        host.request("stage-import", data);
    }
    function save() {
        if (!visible || operation !== "export" || host.busy || !host.snapshot) return;
        if (!preview) { review(true); return; }
        var data = requestData();
        data.name = mapName.text; data.source = source;
        data.destination = preview.destination; data.preview = preview.preview;
        host.request("export-map", data);
    }
    function consume(result) {
        if (!visible || result.action !== host.requestAction) throw new Error("Unexpected map response");
        if (result.action === "list-maps") {
            if (directoryField.text !== directoryRequest) throw new Error("Directory changed. Refresh the list again.");
            if (!Array.isArray(result.files) || typeof result.directory !== "string" || typeof result.exists !== "boolean") throw new Error("Invalid directory response");
            directoryField.text = result.directory;
            directoryFiles = result.files; directorySkipped = result.skipped;
            directoryExists = result.exists; listedDirectory = result.directory;
            Qt.callLater(function() { if (visible && !host.busy) directoryBrowse.forceActiveFocus(); });
            return;
        }
        if (requestDraft !== JSON.stringify(host.draft)) throw new Error("Draft changed. Review the map again.");
        if (result.action === "export-map") {
            host.notice = "Map exported to " + result.path;
            visible = false; invalidate();
        } else if (result.action === "stage-import") {
            if (!result.state || result.blocked) throw new Error("Import was not ready to stage");
            host.stageImported(result.state);
            visible = false; invalidate();
        } else {
            if (!result.preview) throw new Error("Missing preview identity");
            var continueSave = result.action === "export-check" && saveAfterCheck && result.destination === null;
            saveAfterCheck = false;
            preview = result;
            if (result.file) sourceFile = result.file;
            if (continueSave) {
                // Wait until the completed Process handler has returned. Invalidation
                // or closing/reopening the dialog must cancel this queued write.
                Qt.callLater(function() {
                    if (visible && operation === "export" && preview === result && !host.busy) save();
                });
            }
        }
    }

    Connections {
        target: transfer.host
        function onDraftChanged() { transfer.invalidate(); }
        function onSnapshotChanged() { transfer.invalidate(); }
        function onOpenedChanged() { if (!transfer.host.opened && !transfer.host.busy) transfer.cancel(); }
    }
    FileDialog {
        id: picker
        nameFilters: ["Keybind maps (*.keymap.json)"]
        defaultSuffix: "keymap.json"
        options: FileDialog.DontUseNativeDialog | FileDialog.DontConfirmOverwrite
        onAccepted: transfer.selected(selectedFile)
    }
    FolderDialog {
        id: folderPicker
        title: "Choose a keybind map directory"
        options: FolderDialog.DontUseNativeDialog
        onAccepted: transfer.selectedDirectory(selectedFolder)
    }
    component Label: Text {
        color: Commons.Color.foreground
        font.family: Commons.Style.font.family
        font.pixelSize: Commons.Style.font.body
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }
    component Action: Ui.Button {
        focusable: true; bordered: true
        enabled: !transfer.host.busy
        opacity: enabled ? 1 : 0.45
    }
    // Qt's stock controls on this page take their colors from the palette. On Omarchy it stays untouched.
    component Themed: Binding { when: transfer.host.standalone }
    Themed { target: transfer; property: "palette.window"; value: Commons.Color.background }
    Themed { target: transfer; property: "palette.base"; value: Commons.Color.background }
    Themed { target: transfer; property: "palette.text"; value: Commons.Color.foreground }
    Themed { target: transfer; property: "palette.windowText"; value: Commons.Color.foreground }
    Themed { target: transfer; property: "palette.buttonText"; value: Commons.Color.foreground }
    Themed { target: transfer; property: "palette.button"; value: Commons.Style.selectedFillFor(Commons.Color.foreground, Commons.Color.accent) }
    Themed { target: transfer; property: "palette.light"; value: Commons.Style.hoverFillFor(Commons.Color.foreground, Commons.Color.accent) }
    Themed { target: transfer; property: "palette.midlight"; value: Commons.Color.popups.border }
    Themed { target: transfer; property: "palette.mid"; value: Commons.Color.popups.border }
    Themed { target: transfer; property: "palette.dark"; value: Commons.Color.accent }
    Themed { target: transfer; property: "palette.highlight"; value: Commons.Color.accent }
    Themed { target: transfer; property: "palette.highlightedText"; value: Commons.Color.background }
    MouseArea { anchors.fill: parent }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: transfer.host.inset(22); spacing: Commons.Style.space(10)
        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: transfer.operation === "import" ? "Import keybind map" : "Export keybind map"; color: transfer.host.titleColor; font.pixelSize: transfer.host.titleSize(24); font.bold: true }
            Action { text: transfer.host.busy ? "Cancel transfer" : "Cancel"; enabled: true; onClicked: transfer.cancel() }
        }
        Rectangle { visible: transfer.host.standalone; Layout.fillWidth: true; implicitHeight: 1; color: Commons.Color.popups.border }
        Label {
            Layout.fillWidth: true
            text: transfer.operation === "import"
                ? "Maps contain editor customizations, not a complete Lua configuration. Review commands before staging. Nothing activates until Apply."
                : "Exported commands and descriptions may contain private paths or secrets. Review the file before sharing. Lua callbacks and absolute source filenames are not exported."
        }
        RowLayout {
            visible: transfer.operation === "export"; Layout.fillWidth: true
            Ui.TextField { id: mapName; objectName: "mapName"; Layout.fillWidth: true; enabled: !transfer.host.busy; placeholderText: "Map name"; onTextChanged: { transfer.invalidate(); transfer.updateDefaultPath(); } }
            Action { text: "Saved map"; selected: transfer.source === "saved"; onClicked: { transfer.source = "saved"; transfer.invalidate(); } }
            Action { text: "Staged map"; selected: transfer.source === "staged"; enabled: !transfer.host.busy && transfer.host.changeCount > 0; onClicked: { transfer.source = "staged"; transfer.invalidate(); } }
        }
        RowLayout {
            visible: transfer.operation === "import"; Layout.fillWidth: true
            Ui.TextField { id: directoryField; objectName: "mapDirectory"; Layout.fillWidth: true; enabled: !transfer.host.busy; placeholderText: "Directory containing .keymap.json files"; onTextEdited: transfer.directoryEdited() }
            Action { id: directoryBrowse; text: "Choose directory…"; onClicked: transfer.pickDirectory() }
            Action { text: "Refresh"; onClicked: transfer.refreshMaps() }
        }
        RowLayout {
            Layout.fillWidth: true; visible: transfer.operation === "export"
            Ui.TextField { id: pathField; objectName: "mapPath"; Layout.fillWidth: true; enabled: !transfer.host.busy; placeholderText: "/home/user/Documents/shortcuts.keymap.json"; onTextChanged: transfer.invalidate(); onTextEdited: { transfer.customDestination = true; transfer.resolutions = {}; transfer.sourceFile = null; } }
            Action { id: browse; text: "Choose file…"; onClicked: transfer.pick() }
        }
        RowLayout {
            Layout.fillWidth: true; visible: transfer.operation === "import" && !!pathField.text
            Label { Layout.fillWidth: true; text: "Selected: " + pathField.text }
            Action { text: "Back to maps"; onClicked: transfer.clearSelection() }
            Action { text: "Review again"; onClicked: transfer.review() }
        }
        Label {
            Layout.fillWidth: true; visible: transfer.operation === "export"
            text: "Save map validates and saves to the path above. Choose file is optional. Existing files require confirmation."
        }
        Label {
            Layout.fillWidth: true; visible: transfer.operation === "export" && !!transfer.exportState
            text: transfer.exportState ? Object.keys(transfer.exportState.overrides).length + " override(s), " + Object.keys(transfer.exportState.overrides).filter(function(id) { return transfer.exportState.overrides[id].disabled === true; }).length + " disabled binding(s), " + transfer.exportState.additions.length + " custom command(s)" + (Object.keys(transfer.exportState.overrides).length + transfer.exportState.additions.length === 0 ? " · Empty map" : "") : ""
        }
        RowLayout {
            visible: transfer.operation === "import"; Layout.fillWidth: true
            Action { text: "Merge"; selected: transfer.mode === "merge"; onClicked: { transfer.mode = "merge"; if (pathField.text) transfer.review(); } }
            Action { text: "Replace"; selected: transfer.mode === "replace"; onClicked: { transfer.mode = "replace"; if (pathField.text) transfer.review(); } }
            Label { Layout.fillWidth: true; text: transfer.mode === "merge" ? "Keep unrelated current edits. Resolve overlapping fields below." : "Replaces ALL editor customizations, including the current draft. Base Lua configuration remains unchanged."; color: transfer.mode === "replace" ? Commons.Color.urgent : Commons.Color.foreground }
        }
        Label {
            Layout.fillWidth: true; visible: !!transfer.preview
            text: !transfer.preview ? "" : transfer.operation === "export"
                ? transfer.preview.overrides + " override(s), " + transfer.preview.disabled + " disabled binding(s), " + transfer.preview.additions + " custom command(s). " + (transfer.preview.destination ? "Existing file will be replaced only when you confirm below." : "A new file will be created when you save.")
                : transfer.preview.name + " · exported by " + transfer.preview.producer.app + " " + transfer.preview.producer.version + "\n" + transfer.preview.entries.length + " entry/entries, " + transfer.preview.blocked + " blocked, " + transfer.preview.skipped + " skipped, " + transfer.preview.removals.length + " existing customization(s) removed or replaced."
        }
        RowLayout {
            visible: transfer.operation === "import" && !!transfer.preview; Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: Object.keys(transfer.overlaps).length + " overlapping binding(s) in the result. Overlaps remain advisory."; color: transfer.host.advisory }
            Action { text: transfer.showOverlaps ? "Hide overlaps" : "Show overlaps"; onClicked: transfer.showOverlaps = !transfer.showOverlaps }
        }
        Label {
            Layout.fillWidth: true; visible: transfer.operation === "import" && !transfer.preview && !transfer.host.busy && !!transfer.listedDirectory
            text: transfer.directoryFiles.length ? "Select a map to preview. File contents have been validated; imported commands still require your review."
                : transfer.directoryExists ? "No valid .keymap.json maps in this directory. Choose another directory or export a map first."
                : "No exports yet. This folder will be created when you save your first map. You can also choose another directory."
        }
        Label {
            Layout.fillWidth: true; visible: transfer.operation === "import" && !transfer.preview && transfer.directorySkipped > 0
            text: transfer.directorySkipped + " candidate file(s) excluded: invalid, unreadable, oversized, or not regular files."
            color: transfer.host.advisory
        }
        ListView {
            id: mapFileList
            objectName: "mapFileList"
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            visible: transfer.operation === "import" && !transfer.preview
            model: transfer.directoryFiles
            spacing: Commons.Style.space(6)
            Controls.ScrollBar.vertical: Controls.ScrollBar {}
            delegate: Controls.ItemDelegate {
                required property var modelData
                width: mapFileList.width
                enabled: !transfer.host.busy
                highlighted: transfer.host.standalone && hovered
                contentItem: Label {
                    text: modelData.name + " · " + modelData.filename + "\n" + modelData.overrides + " override(s), " + modelData.additions + " custom command(s) · app " + modelData.producer.version
                }
                onClicked: transfer.selectMap(modelData)
            }
        }
        Controls.ScrollView {
            visible: transfer.operation !== "import" || !!transfer.preview
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; contentWidth: availableWidth
            ColumnLayout {
                width: parent.width; spacing: Commons.Style.space(10)
                Label { Layout.fillWidth: true; visible: transfer.showOverlaps; text: transfer.overlapDetails; color: transfer.host.advisory }
                Label { Layout.fillWidth: true; visible: transfer.operation === "import" && !!transfer.preview; text: transfer.preview && transfer.preview.warnings ? transfer.preview.warnings.join("\n") : "" }
                Repeater {
                    model: transfer.preview && transfer.preview.entries ? transfer.preview.entries : []
                    delegate: Rectangle {
                        id: entryCard
                        required property var modelData
                        property bool details: false
                        Layout.fillWidth: true
                        implicitHeight: entryLayout.implicitHeight + Commons.Style.space(20)
                        color: Commons.Color.background; border.color: Commons.Color.popups.border; radius: Commons.Style.cornerRadius
                        ColumnLayout {
                            id: entryLayout
                            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: Commons.Style.space(10)
                            Label { Layout.fillWidth: true; text: entryCard.modelData.label + " · " + entryCard.modelData.status; font.bold: true }
                            Label { Layout.fillWidth: true; visible: !!entryCard.modelData.message || !!entryCard.modelData.warning; text: entryCard.modelData.message || entryCard.modelData.warning || ""; color: Commons.Color.urgent }
                            RowLayout {
                                Layout.fillWidth: true
                                Action { text: entryCard.details ? "Hide values" : "Before / after and commands"; onClicked: entryCard.details = !entryCard.details }
                                Action { text: entryCard.modelData.status === "skipped" ? "Include" : "Skip"; onClicked: transfer.resolve(entryCard.modelData.key, "skip", entryCard.modelData.status !== "skipped") }
                                Action { visible: entryCard.modelData.status === "submap"; text: "Accept unfamiliar submap"; onClicked: transfer.resolve(entryCard.modelData.key, "allowSubmap", true) }
                            }
                            Controls.TextArea {
                                id: values
                                Themed { target: values; property: "font.family"; value: Commons.Style.font.family }
                                Themed { target: values; property: "font.pixelSize"; value: Commons.Style.font.bodySmall }
                                Layout.fillWidth: true; visible: entryCard.details
                                readOnly: true; selectByMouse: true; textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap
                                color: Commons.Color.foreground
                                text: "Before:\n" + JSON.stringify(entryCard.modelData.before, null, 2) + "\nAfter:\n" + JSON.stringify(entryCard.modelData.after, null, 2) + (entryCard.modelData.imported ? "\nImported reference and patch:\n" + JSON.stringify(entryCard.modelData.imported, null, 2) : "")
                            }
                            Controls.ComboBox {
                                Layout.fillWidth: true; visible: !!entryCard.modelData.targets && entryCard.modelData.targets.length > 0
                                enabled: !transfer.host.busy; textRole: "label"
                                model: [{id: "", label: "Choose a compatible local action…"}].concat(entryCard.modelData.targets || [])
                                contentItem: Label { text: parent.displayText; leftPadding: transfer.host.standalone ? 10 : 0; verticalAlignment: Text.AlignVCenter }
                                delegate: Controls.ItemDelegate {
                                    required property var modelData
                                    width: parent ? parent.width : 200
                                    contentItem: Label { text: modelData.label }
                                }
                                onActivated: function(index) { if (index > 0) transfer.resolve(entryCard.modelData.key, "target", model[index].id); }
                            }
                            Repeater {
                                model: entryCard.modelData.conflicts
                                delegate: ColumnLayout {
                                    id: conflict
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Label { Layout.fillWidth: true; text: conflict.modelData.field + " · local: " + JSON.stringify(conflict.modelData.local) + " · imported: " + JSON.stringify(conflict.modelData.imported) }
                                    RowLayout {
                                        Action { text: "Keep local"; selected: conflict.modelData.choice === "local"; onClicked: transfer.resolve(entryCard.modelData.key, "fields." + conflict.modelData.field, "local") }
                                        Action { text: "Use imported"; selected: conflict.modelData.choice === "import"; onClicked: transfer.resolve(entryCard.modelData.key, "fields." + conflict.modelData.field, "import") }
                                    }
                                }
                            }
                        }
                    }
                }
                Repeater {
                    model: transfer.preview && transfer.preview.removals ? transfer.preview.removals : []
                    delegate: Label {
                        required property var modelData
                        Layout.fillWidth: true
                        text: (modelData.restored ? "Restore captured base binding" : "Remove/replace current customization") + ":\n" + JSON.stringify(modelData.before) + "\nAfter: " + JSON.stringify(modelData.after)
                        color: Commons.Color.urgent
                    }
                }
            }
        }
        Label { Layout.fillWidth: true; visible: !!transfer.host.error; text: transfer.host.error; color: Commons.Color.urgent }
        Label { Layout.fillWidth: true; visible: transfer.host.busy; text: "Working… transfers time out after 15 seconds." }
        ColumnLayout {
            Layout.fillWidth: true; visible: transfer.confirmingReplace && !!transfer.preview
            Label { Layout.fillWidth: true; color: Commons.Color.urgent; text: "Confirm replacement of all editor customizations. " + (transfer.preview && transfer.preview.removals ? transfer.preview.removals.length : 0) + " current customization(s) will be removed or replaced. Removed overrides restore captured base actions. An empty map resets every editor customization. This is staged, not applied." }
            Controls.CheckBox {
                id: partialConsent
                Themed { target: partialConsent; property: "font.family"; value: Commons.Style.font.family }
                Themed { target: partialConsent; property: "font.pixelSize"; value: Commons.Style.font.body }
                Themed { target: partialConsent.contentItem; property: "wrapMode"; value: Text.Wrap }
                Layout.fillWidth: transfer.host.standalone
                visible: !!transfer.preview && transfer.preview.skipped > 0
                enabled: !transfer.host.busy; checked: transfer.partialConfirmed
                text: "I reviewed the skipped entries and accept this partial replacement."
                onToggled: transfer.partialConfirmed = checked
            }
            RowLayout {
                Action { text: "Back to preview"; onClicked: transfer.confirmingReplace = false }
                Action { text: "Confirm replace and stage"; foreground: Commons.Color.urgent; enabled: !transfer.host.busy && !!transfer.preview && (transfer.preview.skipped === 0 || transfer.partialConfirmed); onClicked: transfer.stage(true) }
            }
        }
        RowLayout {
            Layout.fillWidth: true; visible: !transfer.confirmingReplace
            Item { Layout.fillWidth: true }
            Action { id: exportSave; objectName: "exportSave"; visible: transfer.operation === "export"; text: transfer.preview && transfer.preview.destination ? "Confirm overwrite" : "Save map"; enabled: !!transfer.host.snapshot && !!pathField.text.trim() && !!mapName.text.trim() && !transfer.host.busy; onClicked: transfer.save() }
            Action { visible: transfer.operation === "import"; text: "Stage import"; selected: true; enabled: !!transfer.preview && transfer.preview.blocked === 0 && !transfer.host.busy; onClicked: transfer.stage(false) }
        }
    }
}
