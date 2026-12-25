import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Hyprland
import qs.Commons as Commons
import qs.Ui as Ui
import "Model.js" as Model
import "Recorder.js" as Recorder

Item {
    id: root
    property var shell: null
    property var manifest: null
    property string hostMode: "omarchy"
    property bool firstRun: false
    signal firstRunInstalled()
    property string omarchyPath: Quickshell.env("OMARCHY_PATH")
    property bool opened: false
    property bool busy: false
    property string error: ""
    property string notice: ""
    property var snapshot: null
    property var draft: ({version: 1, overrides: {}, additions: []})
    property string selectedCategory: ""
    property bool onlyConflicts: false
    property bool editing: false
    property var editingRow: null
    property real editingScrollY: 0
    property string pendingFocusId: ""
    property var editedOptions: ({})
    property bool formDirty: false
    property string confirmAction: ""
    property string pendingRequest: ""
    property bool received: false
    property bool stderrReceived: false
    property bool processExited: false
    property int processExitCode: 0
    property string responseText: ""
    property string stderrText: ""
    property string requestAction: ""
    property var importUndo: null
    property bool importingDraft: false
    property string pendingTransfer: ""
    property bool transferTimedOut: false
    property string transferStopReason: ""
    property alias transferPanel: mapTransfer
    readonly property alias editorContent: card
    onDraftChanged: if (!importingDraft) importUndo = null
    property bool setupRequired: false
    property string setupNotice: ""
    property var recordingState: Recorder.idle()
    property string recordingNotice: ""
    readonly property bool recording: recordingState.phase !== "idle"
    readonly property bool canResetSystemDefault: Model.hasSystemDefault(editingRow)
    readonly property string formShortcut: shortcut.text
    onOpenedChanged: if (!opened) abortRecording("")
    onEditingChanged: if (!editing) abortRecording("")
    onConfirmActionChanged: if (confirmAction) abortRecording("")
    // Omarchy's own shell modules style that host. Only the standalone modules have the tokens read behind `standalone`.
    readonly property bool standalone: hostMode === "standalone"
    readonly property color advisory: standalone ? Commons.Color.warning : Commons.Color.urgent
    readonly property color titleColor: standalone ? Commons.Color.accent : Commons.Color.foreground
    readonly property color frameColor: standalone ? Commons.Color.accent : Commons.Color.popups.border
    readonly property int overlayBorder: standalone ? 1 : 2
    readonly property real overlayRadius: standalone ? Commons.Style.frameRadius : 0
    function titleSize(size) { return standalone ? Commons.Style.font.heading : Commons.Style.space(size); }
    function inset(size) { return standalone ? Commons.Style.inset : Commons.Style.space(size); }
    function gap(size) { return standalone ? Commons.Style.gap : Commons.Style.space(size); }
    readonly property color secondaryText: standalone ? Commons.Color.muted : Qt.rgba(Commons.Color.foreground.r, Commons.Color.foreground.g, Commons.Color.foreground.b, 0.75)
    readonly property string backendPath: Qt.resolvedUrl("backend.py").toString().replace(/^file:\/\//, "")
    readonly property string installerPath: Qt.resolvedUrl("install.py").toString().replace(/^file:\/\//, "")
    readonly property var keyNames: snapshot ? (snapshot.keyNames || {}) : ({})
    readonly property var rows: Model.derive(snapshot ? snapshot.rows : [], draft, keyNames)
    readonly property var conflictMap: Model.conflicts(rows)
    readonly property var categoryRows: Model.categories(rows)
    readonly property int conflictCount: Object.keys(conflictMap).length
    readonly property int changeCount: snapshot ? Model.changes(snapshot.state, draft) : 0
    readonly property var shownRows: Model.filtered(rows, search.text, selectedCategory, onlyConflicts, conflictMap)
    function clearSearch() {
        search.text = "";
        search.forceActiveFocus();
    }
    readonly property var flagNames: [
        {key: "repeating", label: "Repeat"}, {key: "release", label: "On release"},
        {key: "locked", label: "While locked"}, {key: "long_press", label: "Long press"},
        {key: "non_consuming", label: "Pass through"}, {key: "ignore_mods", label: "Ignore modifiers"},
        {key: "mouse", label: "Mouse action"}, {key: "submap_universal", label: "All submaps"}
    ]
    readonly property var previewConflicts: {
        if (!editing || !shortcut.text.trim()) return [];
        var candidate = {id: editingRow ? editingRow.id : "__preview", keys: shortcut.text,
            submap: submapField.text, options: editedOptions, description: description.text};
        return rows.filter(function(row) { return row.id !== candidate.id && Model.overlaps(candidate, row); })
                   .map(function(row) { return Model.label(row); });
    }

    function open(payloadJson) {
        opened = true;
        if (!snapshot && !busy) load();
        else if (!busy && changeCount === 0 && !editing) load();
        Qt.callLater(function() { if (!confirmAction) search.forceActiveFocus(); });
    }
    function close() {
        abortRecording("");
        if (mapTransfer.visible && !busy) mapTransfer.cancel();
        if (busy) return;
        if (changeCount || formDirty) { confirmAction = "close"; return; }
        editing = false;
        opened = false;
    }
    function dismiss() {
        abortRecording("");
        if (mapTransfer.visible) { mapTransfer.cancel(); return; }
        if (busy) return;
        if (changeCount || formDirty) { confirmAction = "close"; return; }
        if (shell && typeof shell.hide === "function") shell.hide((manifest && manifest.id) || "firstpick.keybindings");
        else close();
    }
    function request(action, data) {
        if (busy) return;
        busy = true; error = ""; notice = ""; received = false; transferTimedOut = false; transferStopReason = "";
        stderrReceived = false; processExited = false; processExitCode = 0;
        responseText = ""; stderrText = ""; requestAction = action;
        pendingRequest = data ? JSON.stringify(data) : "";
        backend.stdinEnabled = !!data;
        var script = action === "status" || action === "setup" ? installerPath : backendPath;
        // Status/setup must not create bytecode in the watched plugin directory.
        var installerAction = firstRun && action === "setup" ? "install" : action;
        backend.command = ["python3", "-B", decodeURIComponent(script), installerAction];
        if (script === installerPath) backend.command = backend.command.concat(["--mode", hostMode]);
        if (firstRun && action === "status") backend.command = backend.command.concat(["--first-run"]);
        backend.running = true;
    }
    function load() { importUndo = null; request("status", null); }
    function focusAfterTransfer() {
        Qt.callLater(function() { if (opened && !editing && !confirmAction && !busy) search.forceActiveFocus(); });
    }
    function openTransfer(kind) {
        if (!snapshot || busy) return;
        abortRecording("");
        if (editing && formDirty) { pendingTransfer = kind; confirmAction = "transferDirty"; return; }
        editing = false;
        mapTransfer.begin(kind);
    }
    function cancelTransferRequest() {
        if (!busy || ["list-maps", "export-check", "export-map", "preview-import", "stage-import"].indexOf(requestAction) < 0) return;
        transferTimedOut = true;
        transferStopReason = "Transfer cancelled.";
        backend.running = false;
    }
    function stageImported(state) {
        var before = Model.clone(draft);
        importingDraft = true;
        draft = Model.clone(state);
        importingDraft = false;
        importUndo = before;
        notice = "Map import staged. Review, then Apply changes to activate it.";
    }
    function undoImport() {
        if (!importUndo || busy) return;
        var before = importUndo;
        draft = Model.clone(before); importUndo = null;
        notice = "Import undone. Previous draft restored.";
    }
    function finishRequest() {
        if (!busy || !processExited || !received || !stderrReceived) return;
        busy = false;
        if (transferTimedOut) {
            error = (transferStopReason || "Transfer timed out.") + " Review again before retrying. If exporting, check the destination for a completed file.";
            mapTransfer.failed();
            return;
        }
        if (processExitCode !== 0) {
            var message = "";
            try { message = JSON.parse(responseText).error || ""; } catch (err) {}
            error = message || stderrText.trim().slice(0, 2000) || "Command failed with status " + processExitCode + ".";
            if (mapTransfer.visible) mapTransfer.failed();
            return;
        }
        if (stderrText.trim()) {
            error = stderrText.trim().slice(0, 2000);
            if (mapTransfer.visible) mapTransfer.failed();
            return;
        }
        consume(responseText);
    }
    function followUp(action) {
        // Leave the completed Process signal handler before starting another command.
        Qt.callLater(function() { if (!busy) request(action, null); });
    }
    function consume(raw) {
        try {
            var result = JSON.parse(raw);
            if (!result.ok) { error = result.error || "The backend rejected the request."; if (mapTransfer.visible) mapTransfer.failed(); return; }
            if (requestAction === "status") {
                if (typeof result.setupRequired !== "boolean") throw new Error("Missing setup status");
                setupRequired = result.setupRequired;
                if (setupRequired) {
                    snapshot = null;
                    draft = {version: 1, overrides: {}, additions: []};
                    confirmAction = "setup";
                    Qt.callLater(function() { setupCancel.forceActiveFocus(); });
                } else followUp("list");
                return;
            }
            if (requestAction === "setup") {
                if (result.mode !== (firstRun ? "install" : "setup") || result.shortcuts_unchanged !== true || !result.backup)
                    throw new Error("Setup did not return a verified result");
                if (firstRun) {
                    firstRunInstalled();
                    return;
                }
                setupRequired = false;
                confirmAction = "";
                setupNotice = "Setup complete. Backup: " + result.backup;
                followUp("list");
                return;
            }
            if (["list-maps", "export-check", "export-map", "preview-import", "stage-import"].indexOf(requestAction) >= 0) {
                mapTransfer.consume(result);
                return;
            }
            snapshot = result;
            draft = Model.clone(result.state);
            notice = result.backup ? "Applied. Backup saved before reload." : setupNotice;
        } catch (err) { error = "Could not read the backend response: " + err; if (mapTransfer.visible) mapTransfer.failed(); }
    }
    function apply() {
        importUndo = null;
        request("apply", {revision: snapshot.revision, generation: snapshot.generation, state: draft});
    }
    function editRow(row) {
        abortRecording("");
        recordingNotice = "";
        editingScrollY = bindingList.contentY;
        pendingFocusId = "";
        editingRow = row;
        shortcut.text = row ? row.keys : "";
        description.text = row ? row.description : "";
        categoryField.text = row ? row.category : (selectedCategory || "Custom");
        submapField.text = row ? (row.submap || "") : "";
        commandField.text = row ? (row.command || "") : "";
        actionMode.value = !row || row.custom || (draft.overrides[row.id] || {}).command !== undefined ? "command" : "original";
        editedOptions = row ? Model.clone(row.options || {}) : {};
        formDirty = false; error = ""; editing = true;
        Qt.callLater(function() { shortcut.forceActiveFocus(); shortcut.selectAll(); });
    }
    function stage() {
        if (recording) return;
        if (!shortcut.text.trim() || !categoryField.text.trim() || ((!editingRow || editingRow.custom) && !description.text.trim())
                || (actionMode.value === "command" && !commandField.text.trim())) {
            error = "Enter a shortcut, description, category, and command if selected."; return;
        }
        // Only boolean bind flags belong to an editable patch; native options stay in the bridge.
        var flags = {};
        Object.keys(editedOptions).forEach(function(key) {
            if (key !== "description" && typeof editedOptions[key] === "boolean") flags[key] = editedOptions[key];
        });
        var fields = {keys: shortcut.text.trim(), description: description.text.trim(), category: categoryField.text.trim(),
            submap: submapField.text.trim(), options: flags};
        if (actionMode.value === "command") fields.command = commandField.text;
        var next = Model.upsert(draft, editingRow, fields);
        var stagedId = editingRow ? editingRow.id : next.additions[next.additions.length - 1].id;
        draft = next;
        editing = false; formDirty = false; error = "";
        focusStagedBinding(stagedId, editingScrollY);
    }
    function focusStagedBinding(id, scrollY) {
        var row = rows.find(function(item) { return item.id === id; });
        if (!row) return;
        // Follow the edited row without clearing filters that still match it.
        if (selectedCategory && selectedCategory !== row.category) selectedCategory = row.category;
        if (onlyConflicts && !conflictMap[id]) onlyConflicts = false;
        if (Model.filtered([row], search.text, "", false, conflictMap).length === 0) search.text = "";
        pendingFocusId = id;
        Qt.callLater(function() {
            if (editing || confirmAction || pendingFocusId !== id) return;
            var index = shownRows.findIndex(function(item) { return item.id === id; });
            if (index < 0) return;
            // Replacing the JS-array model destroys delegates and resets contentY.
            bindingList.forceLayout();
            bindingList.currentIndex = index;
            bindingList.contentY = Math.max(bindingList.originY, Math.min(scrollY,
                bindingList.originY + Math.max(0, bindingList.contentHeight - bindingList.height)));
            bindingList.positionViewAtIndex(index, ListView.Contain);
            bindingList.forceLayout();
            if (bindingList.currentItem) bindingList.currentItem.forceActiveFocus();
            Qt.callLater(ensureFocusedRowVisible);
            pendingFocusId = "";
        });
    }
    function ensureFocusedRowVisible() {
        if (editing || confirmAction || !bindingList.currentItem || !bindingList.currentItem.activeFocus) return;
        bindingList.forceLayout();
        bindingList.positionViewAtIndex(bindingList.currentIndex, ListView.Contain);
    }
    function beginRecording() {
        if (busy || !opened || !editing || confirmAction) return;
        error = "";
        recordingNotice = "";
        recordingState = Recorder.begin();
        Qt.callLater(function() { if (recording) recordFocus.forceActiveFocus(); });
    }
    function abortRecording(message) {
        if (!recording) return;
        recordingState = Recorder.idle();
        if (message) recordingNotice = message;
    }
    function applyRecordingState(next) {
        if (next.phase !== "finished") { recordingState = next; return; }
        if (!next.cancelled && next.candidate) {
            shortcut.text = next.candidate;
            formDirty = true;
            recordingNotice = next.physical
                ? "Recorded a physical keycode. Symbol/keycode conflicts may need a manual check."
                : "Shortcut recorded. Stage changes, then Apply to save it.";
        } else recordingNotice = next.error || "Recording cancelled. Shortcut unchanged.";
        recordingState = Recorder.idle();
        Qt.callLater(function() { if (editing && opened) shortcut.forceActiveFocus(); });
    }
    function cancelRecording() { applyRecordingState(Recorder.cancel(recordingState)); }
    function requestSystemReset() {
        if (canResetSystemDefault) confirmAction = "systemReset";
    }
    function toggleFlag(key) {
        var next = Model.clone(editedOptions);
        next[key] = !next[key]; editedOptions = next; formDirty = true;
    }
    function cancelConfirmation() {
        if (busy) return;
        if (firstRun && confirmAction === "setup") dismiss();
        else confirmAction = "";
    }
    function confirm() {
        if (busy) return;
        var action = confirmAction;
        if (action === "setup") {
            if (setupRequired) request("setup", null);
            return;
        }
        confirmAction = "";
        if (action === "transferDirty") {
            editing = false; formDirty = false;
            openTransfer(pendingTransfer);
        } else if (action === "systemReset" && canResetSystemDefault) {
            draft = Model.resetSystemDefault(draft, editingRow);
            editing = false; formDirty = false;
            notice = changeCount ? "System default staged. Apply changes to save it." : "This binding uses its system default.";
        } else if (action === "delete") {
            draft = Model.remove(draft, editingRow); editing = false; formDirty = false;
        } else if (action === "discard" || action === "close") {
            if (snapshot) draft = Model.clone(snapshot.state);
            editing = false; formDirty = false;
            if (action === "close") dismiss(); else load();
        } else if (action === "cancelEdit") { editing = false; formDirty = false; }
        else if (action === "orphans") {
            var next = Model.clone(draft);
            snapshot.orphans.forEach(function(id) { delete next.overrides[id]; });
            draft = next;
        }
    }

    ShortcutInhibitor {
        id: shortcutInhibitor
        window: root.standalone ? standaloneWindow : editorWindow
        enabled: root.recording && root.opened && root.editing
        onActiveChanged: {
            if (!root.recording) return;
            if (active) {
                recordFocus.forceActiveFocus();
                root.recordingState = Recorder.activate(root.recordingState);
            } else if (root.recordingState.phase !== "arming") {
                root.abortRecording("Shortcut inhibition was lost. Shortcut unchanged.");
            }
        }
        onCancelled: root.abortRecording("The compositor cancelled recording. Shortcut unchanged.")
    }
    Timer {
        interval: 2000
        running: root.recordingState.phase === "arming"
        onTriggered: root.abortRecording("Shortcut inhibition was not granted. Enter the shortcut manually.")
    }
    Timer {
        interval: 15000
        running: root.recordingState.phase === "listening" || root.recordingState.phase === "releasing"
        onTriggered: root.abortRecording("Recording timed out. Shortcut unchanged.")
    }

    Timer {
        interval: 15000
        running: root.busy && ["list-maps", "export-check", "export-map", "preview-import", "stage-import"].indexOf(root.requestAction) >= 0
        onTriggered: {
            root.transferTimedOut = true;
            backend.running = false;
        }
    }

    Process {
        id: backend
        onStarted: {
            if (root.pendingRequest) { write(root.pendingRequest + "\n"); stdinEnabled = false; }
        }
        stdout: StdioCollector {
            onStreamFinished: {
                root.responseText = text; root.received = true;
                root.finishRequest();
            }
        }
        stderr: StdioCollector {
            onStreamFinished: {
                root.stderrText = text; root.stderrReceived = true;
                root.finishRequest();
            }
        }
        onExited: function(exitCode, exitStatus) {
            root.processExitCode = exitCode; root.processExited = true;
            root.finishRequest();
        }
    }

    component Label: Text {
        color: Commons.Color.foreground
        font.family: Commons.Style.font.family
        font.pixelSize: Commons.Style.font.body
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
    }
    component Action: Ui.Button {
        focusable: true
        bordered: true
        enabled: !root.busy
        opacity: enabled ? 1 : 0.45
    }
    component Divider: Rectangle {
        visible: root.standalone
        Layout.fillWidth: true
        implicitHeight: 1
        color: Commons.Color.popups.border
    }

    FloatingWindow {
        id: standaloneWindow
        title: "Keybindings"
        visible: root.standalone && root.opened
        implicitWidth: Commons.Style.space(1120)
        implicitHeight: Commons.Style.space(760)
        color: Commons.Color.background
    }

    Connections {
        // Use the native close event so a draft can be kept in the same window.
        target: root.standalone ? card.Window.window : null
        function onClosing(event) {
            event.accepted = false;
            root.dismiss();
        }
    }

    PanelWindow {
        id: editorWindow
        visible: !root.standalone && root.opened
        color: "transparent"
        screen: {
            var monitor = Hyprland.focusedMonitor;
            var matches = Quickshell.screens.filter(function(s) { return monitor && s.name === monitor.name; });
            return matches.length ? matches[0] : Quickshell.screens[0];
        }
        anchors { top: true; bottom: true; left: true; right: true }
        exclusionMode: ExclusionMode.Ignore
        WlrLayershell.namespace: "omarchy-keybinding-editor"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: !root.standalone && root.opened && !mapTransfer.picking ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

        Rectangle { anchors.fill: parent; color: Commons.Color.menu.scrim }
        MouseArea { anchors.fill: parent; onClicked: root.dismiss() }
        Rectangle {
            id: card
            parent: root.standalone ? standaloneWindow.contentItem : editorWindow.contentItem
            anchors.centerIn: parent
            width: root.standalone ? parent.width : Math.min(parent.width - Commons.Style.space(32), Commons.Style.space(1120))
            height: root.standalone ? parent.height : Math.min(parent.height - Commons.Style.space(40), Commons.Style.space(760))
            color: Commons.Color.background
            border.color: root.frameColor
            border.width: root.standalone ? 1 : Math.max(1, Commons.Style.space(2))
            radius: root.standalone ? Commons.Style.frameRadius : Commons.Style.cornerRadius
            MouseArea { anchors.fill: parent }
            Keys.onEscapePressed: {
                if (root.recording) root.cancelRecording();
                else if (root.confirmAction) root.cancelConfirmation();
                else if (mapTransfer.visible) mapTransfer.cancel();
                else if (root.editing) {
                    if (root.formDirty) root.confirmAction = "cancelEdit";
                    else root.editing = false;
                } else root.dismiss();
            }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.inset(22)
                spacing: root.gap(14)
                enabled: !root.editing && !root.confirmAction && !mapTransfer.visible
                RowLayout {
                    Layout.fillWidth: true
                    Image {
                        objectName: "appIcon"
                        visible: root.standalone
                        source: root.standalone ? Qt.resolvedUrl("icon.svg") : ""
                        sourceSize: Qt.size(26, 26)
                        Layout.preferredWidth: 26
                        Layout.preferredHeight: 26
                        Layout.rightMargin: 4
                    }
                    ColumnLayout {
                        Label { text: "Keybindings"; color: root.titleColor; font.pixelSize: root.titleSize(25); font.bold: true }
                        Label { visible: !root.standalone; text: "OMARCHY  /  HYPRLAND"; color: Commons.Color.accent; font.pixelSize: Commons.Style.font.caption }
                    }
                    Item { Layout.fillWidth: true }
                    Action { text: "Import…"; enabled: !!root.snapshot && !root.busy; onClicked: root.openTransfer("import") }
                    Action { text: "Export…"; enabled: !!root.snapshot && !root.busy; onClicked: root.openTransfer("export") }
                    Action { text: "+ New binding"; enabled: !!root.snapshot && !root.busy; onClicked: root.editRow(null) }
                    Action { text: "Close"; onClicked: root.dismiss() }
                }
                Divider {}
                RowLayout {
                    Layout.fillWidth: true
                    Ui.TextField { id: search; objectName: "bindingSearch"; Layout.fillWidth: true; placeholderText: "Search title, keybind, or section…" }
                    Action { objectName: "clearBindingSearch"; text: "Clear"; visible: search.text.length > 0; onClicked: root.clearSearch() }
                    Label { objectName: "bindingSearchCount"; text: root.shownRows.length + " / " + root.rows.length; color: root.secondaryText }
                    Action { text: root.conflictCount + " shared"; selected: root.onlyConflicts; foreground: root.conflictCount ? root.advisory : Commons.Color.foreground; onClicked: root.onlyConflicts = !root.onlyConflicts }
                }
                Label {
                    Layout.fillWidth: true
                    text: "Combine words from titles, keybinds, and sections. Spaces and + work alike · e.g. super d or windows super."
                    color: root.secondaryText
                    font.pixelSize: Commons.Style.font.bodySmall
                }
                Label {
                    Layout.fillWidth: true
                    text: "Shared shortcuts are allowed. Warnings never block Apply. Keycode/symbol aliases and device layouts may need a manual check."
                    color: root.secondaryText
                    font.pixelSize: Commons.Style.font.bodySmall
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!root.snapshot && root.snapshot.warnings.length > 0
                    text: root.snapshot ? root.snapshot.warnings.join("\n") : ""
                    color: root.advisory
                }
                Action {
                    visible: !!root.snapshot && root.snapshot.orphans.length > 0
                    text: "Remove stale overrides…"
                    onClicked: root.confirmAction = "orphans"
                }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: Commons.Style.space(16)
                    Controls.ScrollView {
                        Layout.preferredWidth: Math.min(Commons.Style.space(root.standalone ? 232 : 205), card.width * (root.standalone ? 0.37 : 0.26))
                        Layout.fillHeight: true
                        clip: true
                        contentWidth: availableWidth
                        Column {
                            width: parent.width
                            spacing: Commons.Style.space(5)
                            Action { width: parent.width; text: "All  ·  " + root.rows.length; selected: !root.selectedCategory; leftAlign: true; bordered: !root.standalone; onClicked: root.selectedCategory = "" }
                            Repeater {
                                model: root.categoryRows
                                delegate: Action {
                                    required property var modelData
                                    width: parent.width
                                    text: modelData.name + "  ·  " + modelData.count
                                    selected: root.selectedCategory === modelData.name
                                    leftAlign: true
                                    bordered: !root.standalone
                                    onClicked: root.selectedCategory = modelData.name
                                }
                            }
                        }
                    }
                    ListView {
                        id: bindingList
                        objectName: "bindingList"
                        currentIndex: -1
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: Commons.Style.space(root.standalone ? 2 : 6)
                        model: root.shownRows
                        Controls.ScrollBar.vertical: Controls.ScrollBar {
                            objectName: "bindingScrollbar"
                            policy: bindingList.contentHeight > bindingList.height
                                ? Controls.ScrollBar.AlwaysOn : Controls.ScrollBar.AlwaysOff
                            palette.mid: root.standalone ? Commons.Color.muted : Commons.Color.foreground
                            palette.dark: Commons.Color.accent
                        }
                        section.property: "category"
                        section.delegate: Label {
                            required property string section
                            width: bindingList.width
                            height: Commons.Style.space(30)
                            text: section
                            color: root.standalone ? Commons.Color.muted : Commons.Color.accent
                            font.pixelSize: root.standalone ? Commons.Style.font.bodySmall : Commons.Style.font.body
                            font.bold: true
                            verticalAlignment: Text.AlignVCenter
                        }
                        delegate: Rectangle {
                            id: bindingRow
                            required property var modelData
                            width: bindingList.width - Commons.Style.space(12)
                            height: rowContent.implicitHeight + Commons.Style.space(root.standalone ? 12 : 22)
                            color: ListView.isCurrentItem ? Commons.Style.selectedFillFor(Commons.Color.foreground, Commons.Color.accent)
                                : rowMouse.containsMouse || activeFocus ? Commons.Style.hoverFillFor(Commons.Color.foreground, Commons.Color.accent) : Commons.Style.normalFillFor(Commons.Color.foreground, Commons.Color.accent)
                            border.color: !root.standalone && root.conflictMap[modelData.id] ? Commons.Color.urgent : ((ListView.isCurrentItem && !root.standalone) || activeFocus ? Commons.Color.accent : "transparent")
                            border.width: 1
                            radius: Commons.Style.cornerRadius
                            activeFocusOnTab: true
                            // Wrapped conflict text can change height after the model's first layout.
                            onHeightChanged: if (activeFocus) Qt.callLater(root.ensureFocusedRowVisible)
                            opacity: modelData.disabled ? 0.55 : 1
                            Keys.onReturnPressed: root.editRow(modelData)
                            Keys.onSpacePressed: root.editRow(modelData)
                            Rectangle {
                                visible: root.standalone && bindingRow.ListView.isCurrentItem
                                anchors { left: parent.left; top: parent.top; bottom: parent.bottom; topMargin: 6; bottomMargin: 6 }
                                width: root.standalone ? Commons.Style.bar : 0
                                radius: width / 2
                                color: Commons.Color.accent
                            }
                            ColumnLayout {
                                id: rowContent
                                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                                anchors.margins: Commons.Style.space(root.standalone ? 6 : 11)
                                anchors.leftMargin: Commons.Style.space(root.standalone ? 10 : 11)
                                anchors.rightMargin: anchors.leftMargin
                                spacing: Commons.Style.space(root.standalone ? 2 : 4)
                                RowLayout {
                                    Layout.fillWidth: true
                                    Label { Layout.fillWidth: true; text: bindingRow.modelData.displayDescription; font.bold: !root.standalone; font.strikeout: !!bindingRow.modelData.disabled }
                                    Label { text: bindingRow.modelData.disabled ? "DISABLED" : bindingRow.modelData.modified ? "CUSTOMIZED" : ""; font.pixelSize: Commons.Style.font.caption; color: root.secondaryText }
                                }
                                Label { Layout.fillWidth: true; text: bindingRow.modelData.displayKeys + (bindingRow.modelData.submap ? "  [" + bindingRow.modelData.submap + "]" : ""); color: Commons.Color.accent; font.pixelSize: root.standalone ? Commons.Style.font.bodySmall : Commons.Style.font.body }
                                Label {
                                    Layout.fillWidth: true
                                    visible: !!root.conflictMap[bindingRow.modelData.id]
                                    text: "Shared shortcut · " + (root.conflictMap[bindingRow.modelData.id] || []).join(", ")
                                    color: root.advisory
                                    font.pixelSize: Commons.Style.font.bodySmall
                                }
                            }
                            MouseArea { id: rowMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.editRow(bindingRow.modelData) }
                        }
                        Label { anchors.centerIn: parent; visible: bindingList.count === 0; text: root.busy ? "Loading bindings…" : root.setupRequired ? "Set up the keybinding loader to get started" : "No matching bindings" }
                    }
                }
                Label { Layout.fillWidth: true; visible: !!root.error; text: root.error; color: Commons.Color.urgent }
                Divider {}
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.fillWidth: true; font.pixelSize: root.standalone ? Commons.Style.font.bodySmall : Commons.Style.font.body; text: root.busy ? "Working…" : root.changeCount ? root.changeCount + " staged change(s) · not applied" : root.notice || "Changes stay here until you apply them."; color: root.changeCount ? Commons.Color.accent : root.secondaryText }
                    Action { text: "Undo import"; visible: !!root.importUndo; onClicked: root.undoImport() }
                    Action { text: "Set up keybindings…"; visible: root.setupRequired; onClicked: root.confirmAction = "setup" }
                    Action { text: root.changeCount ? "Discard / reload…" : "Reload"; onClicked: root.changeCount ? root.confirmAction = "discard" : root.load() }
                    Action { text: "Apply changes"; selected: true; enabled: !!root.snapshot && root.changeCount > 0 && !root.busy; onClicked: root.apply() }
                }
            }

            Rectangle {
                anchors.fill: parent
                visible: root.editing
                color: Commons.Color.background
                border.color: root.frameColor
                border.width: root.overlayBorder
                radius: root.overlayRadius
                MouseArea { anchors.fill: parent }
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: root.inset(24); spacing: root.gap(12)
                    RowLayout {
                        Layout.fillWidth: true
                        Label { Layout.fillWidth: true; text: root.editingRow ? "Edit binding" : "New binding"; color: root.titleColor; font.pixelSize: root.titleSize(24); font.bold: true }
                        Action { text: "Cancel"; onClicked: root.formDirty ? root.confirmAction = "cancelEdit" : root.editing = false }
                    }
                    Divider {}
                    Controls.ScrollView {
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                        contentWidth: availableWidth
                        ColumnLayout {
                            width: parent.width
                            spacing: Commons.Style.space(12)
                            Label { text: "Shortcut" }
                            RowLayout {
                                Layout.fillWidth: true
                                Ui.TextField { id: shortcut; Layout.fillWidth: true; placeholderText: "SUPER + SHIFT + K"; onTextEdited: root.formDirty = true }
                                Action { text: "Record shortcut"; onClicked: root.beginRecording() }
                            }
                            Label { objectName: "shortcutName"; Layout.fillWidth: true; visible: !!shortcut.text; text: "Key name: " + Model.shortcutLabel(shortcut.text, root.keyNames, root.editedOptions.device); color: Commons.Color.accent }
                            Label { Layout.fillWidth: true; text: "Record a combination, or type XKB names such as Return, space, XF86AudioMute, or code:10. Compositor-reserved or inhibition-bypass shortcuts may still run while recording."; color: root.secondaryText; font.pixelSize: Commons.Style.font.bodySmall }
                            Label { Layout.fillWidth: true; visible: !!root.recordingNotice; text: root.recordingNotice; color: Commons.Color.accent }
                            Label { Layout.fillWidth: true; text: root.canResetSystemDefault ? "System default: " + Model.shortcutLabel(root.editingRow.original.keys, root.keyNames, (root.editingRow.original.options || {}).device) + " · " + Model.label(root.editingRow.original) : "No system default: this is a user-defined binding, or its default was not captured."; color: root.secondaryText; font.pixelSize: Commons.Style.font.bodySmall }
                            Label { text: "Description" }
                            Ui.TextField { id: description; objectName: "bindingDescription"; Layout.fillWidth: true; placeholderText: root.editingRow ? root.editingRow.displayDescription : "Open terminal"; onTextEdited: root.formDirty = true }
                            RowLayout {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Label { text: "Category" }
                                    Ui.TextField { id: categoryField; objectName: "bindingCategory"; Layout.fillWidth: true; placeholderText: "Applications"; onTextEdited: root.formDirty = true }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Label { text: "Submap · empty means global" }
                                    Ui.TextField { id: submapField; Layout.fillWidth: true; enabled: !root.editingRow || root.editingRow.custom; onTextEdited: root.formDirty = true }
                                }
                            }
                            Ui.Dropdown {
                                id: actionMode
                                Layout.fillWidth: true
                                label: "Action"
                                options: root.editingRow && !root.editingRow.custom ? [{value: "original", label: "Keep original action / Lua callback"}, {value: "command", label: "Run shell command instead"}] : [{value: "command", label: "Run shell command"}]
                                onChanged: function(value) { actionMode.value = value; root.formDirty = true; }
                            }
                            Ui.TextField { id: commandField; objectName: "bindingCommand"; Layout.fillWidth: true; visible: actionMode.value === "command"; placeholderText: "uwsm-app -- alacritty"; onTextEdited: root.formDirty = true }
                            Label { Layout.fillWidth: true; visible: actionMode.value === "original"; text: root.editingRow && root.editingRow.command ? "Original command: " + root.editingRow.command : "The original Lua action stays intact. It is not copied or executed by the editor."; color: root.secondaryText }
                            Label { Layout.fillWidth: true; visible: actionMode.value === "command"; text: "This command runs when the shortcut is pressed, never as a preview. Only enter commands you trust."; color: root.secondaryText }
                            Label { text: "Behavior" }
                            Flow {
                                Layout.fillWidth: true
                                spacing: Commons.Style.space(6)
                                Repeater {
                                    model: root.flagNames
                                    delegate: Action {
                                        required property var modelData
                                        text: modelData.label
                                        selected: !!root.editedOptions[modelData.key]
                                        onClicked: root.toggleFlag(modelData.key)
                                    }
                                }
                            }
                            Label { Layout.fillWidth: true; visible: root.previewConflicts.length > 0; text: "Shared shortcut with " + root.previewConflicts.join(", ") + ". You can still stage and apply it."; color: root.advisory }
                            Label { Layout.fillWidth: true; visible: !!root.editingRow; text: root.editingRow ? "Source: " + root.editingRow.source + (root.editingRow.line ? ":" + root.editingRow.line : "") : ""; color: root.secondaryText; font.pixelSize: Commons.Style.font.bodySmall }
                            Label { Layout.fillWidth: true; visible: !!root.error; text: root.error; color: Commons.Color.urgent }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Action { text: "Delete…"; visible: !!root.editingRow && !root.editingRow.disabled; foreground: Commons.Color.urgent; onClicked: root.confirmAction = "delete" }
                        Action { text: "Reset to system default…"; visible: root.canResetSystemDefault; enabled: !root.busy && !!root.editingRow && (root.editingRow.modified || root.formDirty); onClicked: root.requestSystemReset() }
                        Action { text: "Revert to user config"; visible: !!root.editingRow && !root.editingRow.custom && !root.canResetSystemDefault && root.editingRow.modified; onClicked: { root.draft = Model.restore(root.draft, root.editingRow); root.editing = false; root.formDirty = false; } }
                        Item { Layout.fillWidth: true }
                        Action { text: "Stage changes"; selected: true; onClicked: root.stage() }
                    }
                }
            }
            MapTransfer {
                id: mapTransfer
                anchors.fill: parent
                host: root
            }
            Rectangle {
                anchors.fill: parent; visible: !!root.confirmAction; color: Commons.Color.menu.scrim; radius: root.overlayRadius
                MouseArea { anchors.fill: parent }
                Rectangle {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - Commons.Style.space(40), Commons.Style.space(520))
                    height: confirmation.implicitHeight + Commons.Style.space(40)
                    color: Commons.Color.background; border.color: Commons.Color.accent; border.width: root.overlayBorder; radius: root.overlayRadius
                    ColumnLayout {
                        id: confirmation
                        anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        anchors.margins: Commons.Style.space(20); spacing: Commons.Style.space(18)
                        Label { Layout.fillWidth: true; font.bold: true; text: root.confirmAction === "transferDirty" ? "Stage or discard the open form?" : root.confirmAction === "setup" ? (root.busy ? "Setting up keybindings…" : "Set up keybindings?") : root.confirmAction === "systemReset" ? "Reset to system default?" : root.confirmAction === "delete" ? "Delete this binding?" : root.confirmAction === "orphans" ? "Remove stale overrides?" : "Discard unsaved changes?" }
                        Label {
                            Layout.fillWidth: true
                            text: root.confirmAction === "transferDirty" ? "Stage the form before opening the map dialog, discard only the form, or keep editing. Existing staged changes are preserved."
                                : root.confirmAction === "setup" ? (root.firstRun ? "Setup installs the editor, backs up and updates hyprland.lua, adds a launcher entry, and reloads Hyprland. It checks that your keybindings stay unchanged."
                                    : "One-time setup backs up and updates hyprland.lua, adds a launcher entry, and reloads Hyprland. It checks that your keybindings stay unchanged.")
                                : root.confirmAction === "systemReset" ? "Restore this binding's default shortcut, original action, behavior, and category. Other bindings are untouched. This stays staged until Apply."
                                : root.confirmAction === "delete" ? "This stages the deletion. Inherited bindings can be restored, and nothing changes until Apply."
                                : root.confirmAction === "orphans" ? "Only overrides whose original binding is missing will be removed. This is staged until Apply."
                                : "Your unsaved edits will be discarded. Applied bindings are not changed."
                        }
                        Label { Layout.fillWidth: true; visible: root.confirmAction === "setup" && !!root.error; text: root.error; color: Commons.Color.urgent }
                        RowLayout {
                            Item { Layout.fillWidth: true }
                            Action { id: setupCancel; text: root.confirmAction === "setup" ? "Not now" : "Keep editing"; onClicked: root.cancelConfirmation() }
                            Action { visible: root.confirmAction === "transferDirty"; text: "Stage form"; onClicked: { root.stage(); if (!root.editing) { root.confirmAction = ""; root.openTransfer(root.pendingTransfer); } } }
                            Action { objectName: "confirmActionButton"; text: root.confirmAction === "transferDirty" ? "Discard form" : "Confirm"; foreground: root.confirmAction === "setup" ? Commons.Color.accent : Commons.Color.urgent; onClicked: root.confirm() }
                        }
                    }
                }
            }
            FocusScope {
                id: recordFocus
                anchors.fill: parent
                visible: root.recording
                z: 100
                onActiveFocusChanged: if (!activeFocus && root.recording && root.recordingState.phase !== "arming") root.abortRecording("Recording lost keyboard focus. Shortcut unchanged.")
                Keys.priority: Keys.BeforeItem
                Keys.onShortcutOverride: function(event) { event.accepted = true; }
                Keys.onPressed: function(event) {
                    event.accepted = true;
                    if (shortcutInhibitor.active) root.applyRecordingState(Recorder.press(root.recordingState, event));
                }
                Keys.onReleased: function(event) {
                    event.accepted = true;
                    if (shortcutInhibitor.active) root.applyRecordingState(Recorder.release(root.recordingState, event));
                }
                Rectangle { anchors.fill: parent; color: Commons.Color.menu.scrim; radius: root.overlayRadius }
                MouseArea { anchors.fill: parent }
                Rectangle {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - Commons.Style.space(40), Commons.Style.space(620))
                    height: recordContent.implicitHeight + Commons.Style.space(44)
                    color: Commons.Color.background; border.color: Commons.Color.accent; border.width: root.overlayBorder; radius: root.overlayRadius
                    ColumnLayout {
                        id: recordContent
                        anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        anchors.margins: Commons.Style.space(22); spacing: Commons.Style.space(16)
                        Label { Layout.fillWidth: true; color: root.titleColor; font.pixelSize: root.titleSize(22); font.bold: true; text: root.recordingState.phase === "arming" ? "Preparing recorder…" : root.recordingState.phase === "releasing" ? "Release all keys" : "Press your shortcut" }
                        Label { Layout.fillWidth: true; color: Commons.Color.accent; font.pixelSize: Commons.Style.space(20); text: root.recordingState.candidate || root.recordingState.hint ? Model.shortcutLabel(root.recordingState.candidate || root.recordingState.hint, root.keyNames, root.editedOptions.device) : "Modifiers + key" }
                        Label { Layout.fillWidth: true; text: root.recordingState.phase === "arming" ? "Waiting for the compositor to inhibit ordinary shortcuts. Do not press the shortcut yet." : "Press and release one combination. Bare Escape cancels; modified Escape can be recorded. Reserved/bypass shortcuts may still run. Nothing is saved automatically."; color: root.secondaryText }
                        Label { Layout.fillWidth: true; visible: root.recordingState.cancelled; text: root.recordingState.error || "Cancelling after all keys are released."; color: Commons.Color.urgent }
                        Action { text: "Cancel recording"; onClicked: root.cancelRecording() }
                    }
                }
            }
        }
    }
}
