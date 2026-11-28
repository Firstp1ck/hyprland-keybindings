const { test } = require('node:test');
const assert = require('node:assert/strict');
const M = require('../Model.js');
const empty = () => ({version: 1, overrides: {}, additions: []});
const row = (id, keys = 'SUPER + K', extra = {}) => ({id, keys, description: id, options: {}, submap: '', source: '/defaults/applications.lua', ...extra});

test('mouse buttons, scrolling and named keyboard keys have readable names', () => {
    const samples = {
        'mouse:272': 'Left mouse button', 'mouse:273': 'Right mouse button', 'mouse:274': 'Middle mouse button',
        'mouse:275': 'Mouse side button', 'mouse:276': 'Mouse extra button', 'mouse:277': 'Mouse forward button',
        'mouse:278': 'Mouse back button', 'mouse:279': 'Mouse task button', 'mouse:280': 'Mouse button 280',
        mouse_up: 'Scroll up', mouse_down: 'Scroll down', mouse_left: 'Scroll left', mouse_right: 'Scroll right',
        Return: 'Enter', space: 'Space', Prior: 'Page Up', KP_Enter: 'Numpad Enter', KP_1: 'Numpad 1',
        XF86AudioRaiseVolume: 'Volume up', XF86AudioMicMute: 'Mute microphone', XF86MonBrightnessDown: 'Brightness down',
        XF86PowerOff: 'Power Off', section: '§', less: '<', Shift_L: 'Left Shift', F13: 'F13',
    };
    for (const [raw, expected] of Object.entries(samples)) assert.equal(M.shortcutLabel(raw), expected, raw);
    assert.equal(M.shortcutLabel('SUPER + CTRL + mouse:272'), 'Super + Ctrl + Left mouse button');
    assert.equal(M.shortcutLabel('SHIFT + XF86AudioPlay'), 'Shift + Play / pause');
});
test('physical keys use layout and device metadata without guessing missing codes', () => {
    const names = {default: {'code:29': 'z', 'code:104': 'KP_Enter', 'code:49': '§'}, devices: {other: {'code:29': 'y'}}, symbols: {odiaeresis: 'ö'}};
    assert.equal(M.shortcutLabel('SUPER + code:29', names), 'Super + Z');
    assert.equal(M.shortcutLabel('SUPER + code:29', names, 'other'), 'Super + Y');
    assert.equal(M.shortcutLabel('code:104', names), 'Numpad Enter');
    assert.equal(M.shortcutLabel('code:49', names), '§');
    assert.equal(M.shortcutLabel('odiaeresis', names), 'Ö');
    assert.equal(M.shortcutLabel('code:244', names), 'Physical key 244');
    assert.equal(M.shortcutLabel('code:29'), 'Physical key 29');
});
test('friendly shortcuts remain searchable while staging and persistence use raw keys', () => {
    const state = empty(), base = [row('mouse', 'SUPER + mouse:272'), row('keypad', 'code:104')];
    const names = {default: {'code:104': 'KP_Enter'}};
    const rows = M.derive(base, state, names);
    for (const query of ['left mouse', 'mouse:272']) assert.equal(M.filtered(rows, query, '', false, {}).length, 1);
    assert.equal(M.filtered(rows, 'numpad enter', '', false, {}).length, 1);
    for (const target of rows) {
        assert.deepEqual(M.upsert(state, target, {keys: target.keys, description: target.description, category: target.category, options: {}}), state);
        assert.equal(target.keys, target.original.keys);
    }
    assert.equal(base[0].keys, 'SUPER + mouse:272');
    assert.equal(base[0].displayKeys, undefined);
});

test('categories follow descriptions and source', () => {
    assert.equal(M.category(row('Switch workspace 2')), 'Workspaces');
    assert.equal(M.category(row('Volume up')), 'Media & brightness');
    assert.equal(M.category(row('Close window')), 'Windows');
    assert.equal(M.category(row('Screenshot')), 'Capture & clipboard');
    assert.equal(M.category(row('Terminal')), 'Applications');
});
test('unlabelled standalone bindings get action names and useful categories', () => {
    const base = [
        row('workspace', 'F3', {description: '', source: '/config/keybindings.lua', dispatcher: {name: 'focus', params: {workspace: 3}}}),
        row('move', 'SHIFT + F3', {description: '', source: '/config/keybindings.lua', dispatcher: {name: 'window.move', params: {workspace: 3}}}),
        row('close', 'SUPER + X', {description: '', source: '/config/keybindings.lua', dispatcher: {name: 'window.close'}}),
        row('volume', 'XF86AudioRaiseVolume', {description: '', source: '/config/keybindings.lua', command: 'wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+'}),
        row('browser', 'SUPER + B', {description: '', source: '/config/keybindings.lua', command: 'env FEATURE=1 firefox --private-window'}),
    ];
    const output = M.derive(base, empty());
    assert.deepEqual(output.map(r => [r.displayDescription, r.category]), [
        ['Open workspace 3', 'Workspaces'], ['Move window to workspace 3', 'Workspaces'],
        ['Close window', 'Windows'], ['Increase volume', 'Media & brightness'], ['Open Firefox', 'Applications']
    ]);
    assert(output.every(r => r.description === ''));
    assert(base.every(r => r.description === ''));
    assert.equal(M.filtered(output, 'workspace 3', 'Workspaces', false, {}).length, 2);
});
test('fallback labels never expose arbitrary command arguments', () => {
    assert.equal(M.label({command: 'env TOKEN=private-secret "/opt/My Tools/app" --password private-secret'}), 'Open App');
    assert.equal(M.label({command: "obs-cmd --websocket 'ws://user:private-secret@localhost' recording toggle"}), 'Control screen recording');
    assert.equal(M.label({command: 'bash "$HOME/scripts/toggle_keyboardlayouts.sh"'}), 'Toggle Keyboardlayouts');
    assert.equal(M.label({command: 'brightnessctl s 10%-'}), 'Decrease brightness');
    assert.equal(M.label({command: 'wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle'}), 'Toggle microphone mute');
    assert.equal(M.label({dispatcher: {name: 'focus', params: {workspace: 'e-1'}}}), 'Previous workspace');
});
test('explicit descriptions and categories take precedence and callbacks stay identifiable', () => {
    const raw = row('callback', 'F13', {description: '', source: '/config/keybindings.lua', line: 42});
    const state = {...empty(), overrides: {callback: {description: 'Clean mode', category: 'My tools'}}};
    assert.deepEqual(M.derive([raw], state).map(r => [r.displayDescription, r.category]), [['Clean mode', 'My tools']]);
    assert.equal(M.label(raw), 'Lua callback · keybindings.lua:42');
    assert.equal(M.category(raw), 'Custom');
    assert.equal(M.label({...raw, description: 'User label'}), 'User label');
});
test('staging an inferred name unchanged does not save it or alter portable identity', () => {
    const raw = row('workspace', 'F3', {description: '', source: '/config/keybindings.lua', dispatcher: {name: 'focus', params: {workspace: 3}}});
    const target = M.derive([raw], empty())[0];
    const fields = {keys: target.keys, description: target.description, category: target.category, options: {}};
    assert.deepEqual(M.upsert(empty(), target, fields), empty());
    assert.deepEqual(M.upsert(empty(), target, {...fields, keys: 'F4'}).overrides, {workspace: {keys: 'F4'}});
    assert.deepEqual(target.original, raw);
    assert.deepEqual(M.upsert(empty(), target, {...fields, description: 'My workspace'}).overrides, {workspace: {description: 'My workspace'}});
});
test('modifier order case and aliases normalize', () => {
    assert.deepEqual(M.chord('shift + WIN + K'), M.chord('SUPER+SHIFT+k'));
    assert(M.overlaps(row('a', 'CTRL + Return'), row('b', 'CONTROL + ENTER')));
});
test('duplicates warn on both rows and include affected actions', () => {
    assert.deepEqual(M.conflicts([row('a'), row('b')]), {a: ['b'], b: ['a']});
});
test('disabled, separate submaps, and different triggers do not conflict', () => {
    assert.deepEqual(M.conflicts([row('a'), row('b', undefined, {disabled: true})]), {});
    assert(!M.overlaps(row('a'), row('b', undefined, {submap: 'resize'})));
    assert(!M.overlaps(row('a'), row('b', undefined, {options: {release: true}})));
});
test('universal and ignore-modifier flags broaden conflicts', () => {
    assert(M.overlaps(row('a', undefined, {options: {submap_universal: true}}), row('b', undefined, {submap: 'resize'})));
    assert(M.overlaps(row('a', 'K', {options: {ignore_mods: true}}), row('b')));
});
test('device-specific pairs are separate, global bindings overlap', () => {
    assert(!M.overlaps(row('a', undefined, {options: {device: 'a'}}), row('b', undefined, {options: {device: 'b'}})));
    assert(M.overlaps(row('a'), row('b', undefined, {options: {device: 'b'}})));
});
test('derive does not mutate originals and preserves unexposed options', () => {
    const base = [row('a', undefined, {options: {device: 'kbd', locked: true}})];
    const state = { ...empty(), overrides: {a: {keys: 'SUPER + J', options: {locked: false}}}};
    const output = M.derive(base, state);
    assert.equal(output[0].keys, 'SUPER + J');
    assert.equal(output[0].options.device, 'kbd');
    assert.equal(base[0].options.locked, true);
});
test('staging conflicting additions is permitted', () => {
    const fields = {keys: 'SUPER + K', description: 'New', category: 'Custom', command: 'true', submap: '', options: {}};
    const draft = M.upsert(empty(), null, fields);
    assert.equal(draft.additions.length, 1);
    assert.equal(Object.keys(M.conflicts(M.derive([row('a')], draft))).length, 2);
});
test('remap restore deletion and change counts', () => {
    const original = M.derive([row('a')], empty())[0];
    let draft = M.upsert(empty(), original, {keys: 'SUPER + J', description: 'New', category: 'Favorites', options: {}});
    assert.equal(M.changes(empty(), draft), 1);
    assert.equal(draft.overrides.a.command, undefined);
    draft = M.remove(draft, original);
    assert.equal(draft.overrides.a.disabled, true);
    draft = M.restore(draft, original);
    assert.equal(M.changes(empty(), draft), 0);
});
test('filter search category conflicts and sorting', () => {
    const rows = M.derive([row('Zoom'), row('Alpha'), row('Move window', 'SUPER + J')], empty());
    const conflictMap = M.conflicts(rows);
    assert.deepEqual(M.filtered(rows, '', '', true, conflictMap).map(r => r.description), ['Alpha', 'Zoom']);
    assert.equal(M.filtered(rows, 'SUPER window', 'Windows', false, conflictMap).length, 1);
});
const searchRows = () => M.derive([
    row('discord', 'SUPER + D', {description: 'Open Discord', category: 'Applications', command: 'hidden-command', source: '/hidden-source.lua', submap: 'hidden-submap'}),
    row('calendar', 'SUPER + K', {description: 'Float Calendar', category: 'Applications'}),
    row('fullscreen', 'SUPER + Q', {description: 'Toggle fullscreen window', category: 'Windows'}),
    row('calculator', 'SUPER + code:104', {description: 'Open Qalculate Gtk', category: 'Applications'}),
    row('dictation', 'SUPER + ALT + D', {description: 'Speech-to-text', category: 'Capture & clipboard'}),
    row('other-modifiers', 'CTRL + D', {description: 'Another action', category: 'Custom'}),
], empty(), {default: {'code:104': 'KP_Enter'}});
const searchIds = (query, section = '', shared = false, conflicts = {}) =>
    M.filtered(searchRows(), query, section, shared, conflicts).map(r => r.id);

test('search ignores whitespace and plus separators through every typing step', () => {
    const all = searchIds('');
    for (const query of [' ', '   ', '\t\n', '+', ' +  ']) assert.deepEqual(searchIds(query), all, JSON.stringify(query));
    const superRows = ['calendar', 'discord', 'calculator', 'fullscreen', 'dictation'];
    for (const query of ['super', ' super ', 'super ', 'super +', 'super + ', 'super+', 'super+  ']) {
        assert.deepEqual(searchIds(query), superRows, JSON.stringify(query));
    }
    for (const query of ['super d', 'super+d', 'Super + D ', 'super   +   d', 'd super']) {
        assert.deepEqual(searchIds(query), ['discord', 'dictation'], query);
    }
});
test('search combines title keybind and section words without changing modes', () => {
    assert.deepEqual(searchIds('super discord'), ['discord']);
    assert.deepEqual(searchIds('applications + super + d'), ['discord']);
    assert.deepEqual(searchIds('windows super q'), ['fullscreen']);
    assert.deepEqual(searchIds('capture alt speech'), ['dictation']);
    assert.deepEqual(searchIds('super + q'), ['calculator', 'fullscreen']);
    assert.deepEqual(searchIds('speech to text'), ['dictation']);
    for (const query of ['hidden-command', 'hidden-source', 'hidden-submap']) assert.deepEqual(searchIds(query), [], query);
});
test('search supports word prefixes readable keys raw codes and key aliases', () => {
    assert.deepEqual(searchIds('disc'), ['discord']);
    assert.deepEqual(searchIds('full'), ['fullscreen']);
    assert.deepEqual(searchIds('appl qal'), ['calculator']);
    assert.deepEqual(searchIds('alt win d'), ['dictation']);
    assert.deepEqual(searchIds('logo+d'), ['discord', 'dictation']);
    assert.deepEqual(searchIds('control d'), ['other-modifiers']);
    for (const query of ['super+code:104', 'super numpad enter', 'super + KP_Enter', 'super return']) {
        assert.deepEqual(searchIds(query), ['calculator'], query);
    }
});
test('search keeps section and shared filters and clears back to all rows', () => {
    assert.deepEqual(searchIds('super d', 'Applications'), ['discord']);
    assert.deepEqual(searchIds('super d', 'Windows'), []);
    assert.deepEqual(searchIds('super d', '', true), []);
    assert.deepEqual(searchIds('super d', '', true, {dictation: ['Shared']}), ['dictation']);
    assert.deepEqual(searchIds('super f12'), []);
    assert.equal(searchIds(' ').length, 6);
});
test('punctuation keys and their XKB names remain searchable', () => {
    const rows = M.derive([row('minus', 'SUPER + minus'), row('slash', 'SUPER + slash'),
        row('underscore', 'SUPER + underscore'), row('letter', 'SUPER + K')], empty());
    for (const [query, id] of [['-', 'minus'], ['minus', 'minus'], ['/', 'slash'], ['slash', 'slash'],
        ['_', 'underscore'], ['underscore', 'underscore']]) {
        assert.deepEqual(M.filtered(rows, query, '', false, {}).map(r => r.id), [id], query);
    }
});
test('delete custom addition and staged restore accounting', () => {
    const state = {...empty(), additions: [row('custom-a', 'K', {category: 'Custom', command: 'true'})]};
    const derived = M.derive([], state)[0];
    const next = M.remove(state, derived);
    assert.equal(next.additions.length, 0);
    assert.equal(M.changes(state, next), 1);
});
test('system reset removes all fields only from the selected override', () => {
    const base = [row('a', 'SUPER + K', {system_default: true, options: {repeating: true}}), row('b')];
    const saved = {...empty(), overrides: {a: {keys: 'SUPER + J', command: 'replacement', disabled: true, category: 'Mine', options: {repeating: false}}, b: {disabled: true}}};
    const target = M.derive(base, saved)[0];
    assert.equal(M.hasSystemDefault(target), true);
    const next = M.resetSystemDefault(saved, target);
    assert.deepEqual(next.overrides, {b: {disabled: true}});
    assert.equal(saved.overrides.a.keys, 'SUPER + J');
    const restored = M.derive(base, next)[0];
    assert.equal(restored.keys, 'SUPER + K');
    assert.equal(restored.options.repeating, true);
    assert.equal(restored.disabled, undefined);
});
test('custom and user-config bindings do not get guessed system defaults', () => {
    for (const target of [null, row('custom-a', 'K', {custom: true}), M.derive([row('user')], empty())[0]]) {
        assert.equal(M.hasSystemDefault(target), false);
        assert.throws(() => M.resetSystemDefault(empty(), target), /no captured/);
    }
});
test('resetting an unchanged system binding is a no-op', () => {
    const original = M.derive([row('a', 'K', {system_default: true})], empty())[0];
    assert.equal(M.changes(empty(), M.resetSystemDefault(empty(), original)), 0);
});
test('system provenance survives normal remapping', () => {
    const state = {...empty(), overrides: {a: {keys: 'SUPER + J'}}};
    assert.equal(M.hasSystemDefault(M.derive([row('a', 'K', {system_default: true})], state)[0]), true);
});

test('switch from custom command back to original callback', () => {
    const state = {...empty(), overrides: {a: {command: 'new-command'}}};
    const derived = M.derive([row('a')], state)[0];
    const next = M.upsert(state, derived, {keys: derived.keys, description: derived.description, category: derived.category, options: {}});
    assert.deepEqual(next.overrides, {});
});
