const {test} = require('node:test');
const assert = require('node:assert/strict');
const R = require('../plugin/Recorder.js');
const event = (key, modifiers = 0, scan = 0, repeat = false) => ({key, modifiers, nativeScanCode: scan, isAutoRepeat: repeat});
const listening = () => R.activate(R.begin());

test('wait for explicit activation before recording', () => {
    const state = R.begin();
    assert.equal(R.press(state, event(75, R.SUPER)).phase, 'arming');
    assert.equal(R.press(state, event(75, R.SUPER)).candidate, '');
});
test('canonical modifier order and readable letter', () => {
    assert.equal(R.describe(event(75, R.SHIFT | R.ALT | R.SUPER | R.CTRL)).chord, 'SUPER + CTRL + ALT + SHIFT + K');
});
test('modifier-only presses never finish recording', () => {
    let state = R.press(listening(), event(0x01000022, R.SUPER, 133));
    assert.equal(state.phase, 'listening');
    assert.equal(state.hint, 'SUPER');
    state = R.release(state, event(0x01000022, R.SUPER, 133));
    assert.equal(state.phase, 'listening');
    assert.equal(state.candidate, '');
});
test('repeat presses and repeat releases are ignored', () => {
    const state = listening();
    assert.equal(R.press(state, event(75, R.SUPER, 45, true)), state);
    const pressed = R.press(state, event(75, 0, 45));
    assert.equal(R.release(pressed, event(75, 0, 45, true)), pressed);
});
test('wait for primary key and modifiers to be released', () => {
    let state = R.press(listening(), event(0x01000022, R.SUPER, 133));
    state = R.press(state, event(75, R.SUPER, 45));
    assert.equal(state.phase, 'releasing');
    state = R.release(state, event(75, R.SUPER, 45));
    assert.equal(state.phase, 'releasing');
    state = R.release(state, event(0x01000022, R.SUPER, 133));
    assert.equal(state.phase, 'finished');
    assert.equal(state.candidate, 'SUPER + K');
});
test('a modifier held before recording is still drained', () => {
    let state = R.press(listening(), event(75, R.CTRL, 45));
    state = R.release(state, event(75, R.CTRL, 45));
    assert.equal(state.phase, 'releasing');
    state = R.release(state, event(0x01000021, 0, 37));
    assert.equal(state.phase, 'finished');
});
test('escape cancels on release; modified Escape is recordable', () => {
    let state = R.press(listening(), event(0x01000000));
    assert.equal(state.phase, 'releasing');
    state = R.release(state, event(0x01000000));
    assert.equal(state.phase, 'finished');
    assert.equal(state.cancelled, true);
    assert.equal(state.candidate, '');
    assert.equal(R.describe(event(0x01000000, R.SHIFT)).chord, 'SHIFT + Escape');
});
test('mouse cancel drains held keys and discards candidate', () => {
    let state = R.press(listening(), event(75));
    state = R.cancel(state);
    assert.equal(state.phase, 'releasing');
    assert.equal(state.candidate, '');
    state = R.release(state, event(75));
    assert.equal(state.phase, 'finished');
    assert.equal(state.cancelled, true);
    assert.equal(R.cancel(R.begin()).phase, 'finished');
});
test('Tab, Backtab, navigation, function and media key names', () => {
    const pairs = [[0x01000001,'Tab'],[0x01000002,'SHIFT + Tab'],[0x01000004,'Return'],[0x01000012,'Left'],[0x01000030,'F1'],[0x0100003b,'F12'],[0x01000072,'XF86AudioRaiseVolume'],[32,'space']];
    for (const [key, name] of pairs) assert.equal(R.describe(event(key)).chord, name);
});
test('keypad keys keep their distinct names', () => {
    assert.equal(R.describe(event(49, R.KEYPAD)).chord, 'KP_1');
    assert.equal(R.describe(event(43, R.KEYPAD)).chord, 'KP_Add');
    assert.equal(R.describe(event(0x01000005, R.KEYPAD)).chord, 'KP_Enter');
});
test('shifted punctuation uses native scan code instead of assuming a layout', () => {
    assert.deepEqual(R.describe(event(33, R.SHIFT, 10)), {chord: 'SHIFT + code:10', physical: true});
    // AZERTY can report a digit only after Shift; do not assume it is the base symbol.
    assert.deepEqual(R.describe(event(49, R.SHIFT, 10)), {chord: 'SHIFT + code:10', physical: true});
    assert.equal(R.describe(event(59)).chord, 'semicolon');
});
test('unknown key without reliable native code is an error', () => {
    for (const code of [0,7,256,-1,1.5]) assert.match(R.describe(event(0, 0, code)).error, /manual/);
    assert.equal(R.describe(event(0, R.ALT, 200)).chord, 'ALT + code:200');
});
test('AltGr is not silently treated as Ctrl+Alt', () => {
    assert.match(R.describe(event(64, R.GROUP | R.CTRL | R.ALT, 24)).error, /AltGr/);
});
test('extra simultaneous keys are drained without replacing first chord', () => {
    let state = R.press(listening(), event(75));
    state = R.press(state, event(74));
    state = R.release(state, event(75));
    assert.equal(state.phase, 'releasing');
    state = R.release(state, event(74));
    assert.equal(state.phase, 'finished');
    assert.equal(state.candidate, 'K');
});
test('state transitions do not mutate the prior state', () => {
    const state = listening();
    R.press(state, event(75));
    assert.deepEqual(state.down, {});
    assert.equal(state.candidate, '');
});
