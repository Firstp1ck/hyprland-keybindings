const { test } = require('node:test');
const assert = require('node:assert/strict');
const M = require('../plugin/Model.js');
const empty = () => ({version: 1, overrides: {}, additions: []});
const row = (id, keys = 'SUPER + K', extra = {}) => ({id, keys, description: id, options: {}, submap: '', source: '/defaults/applications.lua', ...extra});

test('categories follow descriptions and source', () => {
    assert.equal(M.category(row('Switch workspace 2')), 'Workspaces');
    assert.equal(M.category(row('Volume up')), 'Media & brightness');
    assert.equal(M.category(row('Close window')), 'Windows');
    assert.equal(M.category(row('Screenshot')), 'Capture & clipboard');
    assert.equal(M.category(row('Terminal')), 'Applications');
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
