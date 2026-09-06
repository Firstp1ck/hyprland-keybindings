// Qt key values are stable public enums. No commands or compositor writes here.
var SHIFT = 0x02000000, CTRL = 0x04000000, ALT = 0x08000000, SUPER = 0x10000000;
var KEYPAD = 0x20000000, GROUP = 0x40000000;
var modifierBits = { 16777248: SHIFT, 16777249: CTRL, 16777250: SUPER, 16777251: ALT,
    16777299: SUPER, 16777300: SUPER, 16781571: GROUP };
var namedKeys = {
    16777216: "Escape", 16777217: "Tab", 16777218: "Tab", 16777219: "BackSpace",
    16777220: "Return", 16777221: "KP_Enter", 16777222: "Insert", 16777223: "Delete",
    16777224: "Pause", 16777225: "Print", 16777232: "Home", 16777233: "End",
    16777234: "Left", 16777235: "Up", 16777236: "Right", 16777237: "Down",
    16777238: "Prior", 16777239: "Next", 16777252: "Caps_Lock",
    16777253: "Num_Lock", 16777254: "Scroll_Lock", 16777301: "Menu",
    16777328: "XF86AudioLowerVolume", 16777329: "XF86AudioMute", 16777330: "XF86AudioRaiseVolume",
    16777344: "XF86AudioPlay", 16777345: "XF86AudioStop", 16777346: "XF86AudioPrev",
    16777347: "XF86AudioNext", 16777348: "XF86AudioRecord", 16777349: "XF86AudioPause",
    16777350: "XF86AudioPlay"
};
var punctuation = {32: "space", 39: "apostrophe", 44: "comma", 45: "minus", 46: "period",
    47: "slash", 59: "semicolon", 61: "equal", 91: "bracketleft", 92: "backslash", 93: "bracketright", 96: "grave"};
var keypadKeys = {42: "KP_Multiply", 43: "KP_Add", 44: "KP_Separator", 45: "KP_Subtract", 46: "KP_Decimal", 47: "KP_Divide",
    16777220: "KP_Enter", 16777221: "KP_Enter", 16777222: "KP_Insert", 16777223: "KP_Delete",
    16777232: "KP_Home", 16777233: "KP_End", 16777234: "KP_Left", 16777235: "KP_Up",
    16777236: "KP_Right", 16777237: "KP_Down", 16777238: "KP_Prior", 16777239: "KP_Next"};
function copy(value) { return JSON.parse(JSON.stringify(value)); }
function idle() { return {phase: "idle", down: {}, candidate: "", cancelled: false, error: "", hint: ""}; }
function begin() { var state = idle(); state.phase = "arming"; return state; }
function activate(state) {
    var next = copy(state);
    if (next.phase === "arming") next.phase = "listening";
    return next;
}
function modifiers(mask) {
    var parts = [];
    if (mask & SUPER) parts.push("SUPER");
    if (mask & CTRL) parts.push("CTRL");
    if (mask & ALT) parts.push("ALT");
    if (mask & SHIFT) parts.push("SHIFT");
    return parts;
}
function describe(event) {
    var key = Number(event.key), mask = Number(event.modifiers) || 0;
    if (modifierBits[key]) return {modifier: true};
    if (mask & GROUP) return {error: "AltGr/group-switch combinations need manual entry."};
    // Escape is available with modifiers; bare Escape is reserved for cancel.
    if (key === 0x01000000 && !(mask & (SHIFT | CTRL | ALT | SUPER))) return {cancel: true};
    var name = "";
    if (mask & KEYPAD) {
        if (key >= 48 && key <= 57) name = "KP_" + String.fromCharCode(key);
        else name = keypadKeys[key] || "";
    } else if (key >= 65 && key <= 90) name = String.fromCharCode(key);
    else if (key >= 48 && key <= 57 && !(mask & SHIFT)) name = String.fromCharCode(key);
    else if (key >= 0x01000030 && key <= 0x01000052) name = "F" + (key - 0x01000030 + 1);
    else name = namedKeys[key] || ((!(mask & SHIFT) || key === 32) ? punctuation[key] : "") || "";
    if (key === 0x01000002) mask |= SHIFT; // Backtab is Shift+Tab.
    var physical = false;
    if (!name) {
        var scan = Number(event.nativeScanCode);
        if (!Number.isInteger(scan) || scan < 8 || scan > 255)
            return {error: "This key has no reliable XKB name or native keycode. Enter it manually."};
        name = "code:" + scan;
        physical = true;
    }
    return {chord: modifiers(mask).concat([name]).join(" + "), physical: physical};
}
function keyId(event) { return event.nativeScanCode ? "scan:" + event.nativeScanCode : "key:" + event.key; }
function press(state, event) {
    if ((state.phase !== "listening" && state.phase !== "releasing") || event.isAutoRepeat) return state;
    var next = copy(state);
    next.down[keyId(event)] = true;
    if (next.phase === "releasing") return next;
    var key = describe(event);
    if (key.modifier) {
        next.hint = modifiers((event.modifiers || 0) | modifierBits[event.key]).join(" + ");
        return next;
    }
    next.phase = "releasing";
    next.cancelled = !!key.cancel || !!key.error;
    next.candidate = key.chord || "";
    next.error = key.error || "";
    next.physical = !!key.physical;
    return next;
}
function release(state, event) {
    if (state.phase !== "listening" && state.phase !== "releasing") return state;
    if (event.isAutoRepeat) return state;
    var next = copy(state);
    delete next.down[keyId(event)];
    var mask = (event.modifiers || 0) & ~(modifierBits[event.key] || 0);
    next.hint = modifiers(mask).join(" + ");
    if (next.phase === "releasing" && Object.keys(next.down).length === 0 && !(mask & (SHIFT | CTRL | ALT | SUPER | GROUP)))
        next.phase = "finished";
    return next;
}
function cancel(state) {
    var next = copy(state);
    next.cancelled = true; next.candidate = "";
    next.phase = Object.keys(next.down).length ? "releasing" : "finished";
    return next;
}
if (typeof module !== "undefined") module.exports = {idle: idle, begin: begin, activate: activate, describe: describe,
    press: press, release: release, cancel: cancel, modifiers: modifiers, SHIFT: SHIFT, CTRL: CTRL, ALT: ALT, SUPER: SUPER, KEYPAD: KEYPAD, GROUP: GROUP};
