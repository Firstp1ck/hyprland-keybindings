// Pure functions shared by the QML panel and Node tests.
var categoryOrder = ["Applications", "Windows", "Workspaces", "Media & brightness", "Capture & clipboard", "System", "Custom", "Other"];

function clone(value) { return JSON.parse(JSON.stringify(value)); }
function category(row) {
    var description = String(row.description || "").toLowerCase();
    var source = String(row.source || "").toLowerCase();
    if (/workspace|scratchpad/.test(description)) return "Workspaces";
    if (/volume|audio|mute|microphone|brightness|media|player/.test(description) || /\/media\.lua$/.test(source)) return "Media & brightness";
    if (/screenshot|screenrecord|clipboard|color picker|record|dictat|voxtype/.test(description) || /clipboard|voxtype/.test(source)) return "Capture & clipboard";
    if (/window|focus|group|monitor|tiling/.test(description) || /\/tiling\.lua$/.test(source)) return "Windows";
    if (/\/applications\.lua$/.test(source) || /browser|terminal|file manager|launch|calculator|editor/.test(description)) return "Applications";
    if (/menu|lock|theme|notification|nightlight|system|keyboard|power|wifi|bluetooth/.test(description)) return "System";
    return row.custom ? "Custom" : "Other";
}
function derive(base, state) {
    var rows = base.map(function(raw) {
        var row = clone(raw), patch = state.overrides[row.id] || {};
        row.category = category(row);
        row.original = clone(raw);
        row.options = row.options || {};
        Object.keys(patch).forEach(function(key) {
            if (key === "options") Object.keys(patch.options).forEach(function(flag) { row.options[flag] = patch.options[flag]; });
            else row[key] = patch[key];
        });
        row.modified = Object.keys(patch).length > 0;
        row.custom = false;
        return row;
    });
    state.additions.forEach(function(raw) {
        var row = clone(raw);
        row.custom = true;
        row.source = "Created in keybinding editor";
        row.modified = true;
        rows.push(row);
    });
    return rows;
}
function chord(raw) {
    var parts = String(raw || "").split("+").map(function(s) { return s.trim().toLowerCase(); });
    var key = parts.pop();
    var aliases = { control: "ctrl", win: "super", logo: "super" };
    var symbolAliases = { enter: "return", esc: "escape", pgup: "prior", page_up: "prior", pgdn: "next", page_down: "next" };
    var mods = parts.map(function(p) { return aliases[p] || p; }).sort();
    return { key: symbolAliases[key] || key, mods: mods.join("+") };
}
function overlaps(left, right) {
    if (left.disabled || right.disabled) return false;
    var a = chord(left.keys), b = chord(right.keys);
    if (a.key !== b.key) return false;
    var ao = left.options || {}, bo = right.options || {};
    if (a.mods !== b.mods && !ao.ignore_mods && !bo.ignore_mods) return false;
    if ((left.submap || "") !== (right.submap || "") && !ao.submap_universal && !bo.submap_universal) return false;
    if (ao.device && bo.device && ao.device !== bo.device) return false;
    var phase = function(o) { return o.drag ? "drag" : o.click ? "click" : o.release ? "release" : o.long_press ? "long" : "press"; };
    return phase(ao) === phase(bo);
}
function conflicts(rows) {
    var result = {};
    for (var i = 0; i < rows.length; i++) {
        for (var j = i + 1; j < rows.length; j++) {
            if (overlaps(rows[i], rows[j])) {
                if (!result[rows[i].id]) result[rows[i].id] = [];
                if (!result[rows[j].id]) result[rows[j].id] = [];
                result[rows[i].id].push(rows[j].description || rows[j].keys);
                result[rows[j].id].push(rows[i].description || rows[i].keys);
            }
        }
    }
    return result;
}
function categories(rows) {
    var names = {};
    rows.forEach(function(row) { names[row.category] = (names[row.category] || 0) + 1; });
    return Object.keys(names).sort(function(a, b) {
        var ai = categoryOrder.indexOf(a), bi = categoryOrder.indexOf(b);
        if (ai < 0) ai = categoryOrder.length;
        if (bi < 0) bi = categoryOrder.length;
        return ai - bi || a.localeCompare(b);
    }).map(function(name) { return { name: name, count: names[name] }; });
}
function filtered(rows, query, selectedCategory, onlyConflicts, conflictMap) {
    var terms = String(query || "").toLowerCase().trim().split(/\s+/);
    return rows.filter(function(row) {
        if (selectedCategory && row.category !== selectedCategory) return false;
        if (onlyConflicts && !conflictMap[row.id]) return false;
        var haystack = [row.keys, row.description, row.category, row.command, row.submap, row.source].join(" ").toLowerCase();
        return terms.every(function(term) { return haystack.indexOf(term) >= 0; });
    }).sort(function(a, b) {
        var ai = categoryOrder.indexOf(a.category), bi = categoryOrder.indexOf(b.category);
        if (ai < 0) ai = categoryOrder.length;
        if (bi < 0) bi = categoryOrder.length;
        return ai - bi || a.category.localeCompare(b.category) || String(a.description || a.keys).localeCompare(String(b.description || b.keys)) || a.keys.localeCompare(b.keys);
    });
}
function upsert(state, row, fields) {
    var next = clone(state);
    if (!row || row.custom) {
        var item = clone(fields);
        item.id = row ? row.id : "custom-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
        var index = next.additions.findIndex(function(r) { return r.id === item.id; });
        if (index < 0) next.additions.push(item); else next.additions[index] = item;
    } else {
        var original = row.original, patch = {};
        ["keys", "description"].forEach(function(key) { if (fields[key] !== (original[key] || "")) patch[key] = fields[key]; });
        if (fields.category !== category(original)) patch.category = fields.category;
        if (fields.command !== undefined) patch.command = fields.command;
        var opts = {};
        Object.keys(fields.options).forEach(function(key) { if (!!fields.options[key] !== !!(original.options || {})[key]) opts[key] = fields.options[key]; });
        if (Object.keys(opts).length) patch.options = opts;
        if (Object.keys(patch).length) next.overrides[row.id] = patch; else delete next.overrides[row.id];
    }
    return next;
}
function remove(state, row) {
    var next = clone(state);
    if (row.custom) next.additions = next.additions.filter(function(item) { return item.id !== row.id; });
    else { next.overrides[row.id] = next.overrides[row.id] || {}; next.overrides[row.id].disabled = true; }
    return next;
}
function restore(state, row) {
    var next = clone(state);
    delete next.overrides[row.id];
    return next;
}
function hasSystemDefault(row) {
    return !!row && !row.custom && row.system_default === true
        && !!row.original && row.original.system_default === true;
}
function resetSystemDefault(state, row) {
    if (!hasSystemDefault(row)) throw new Error("This binding has no captured Omarchy system default.");
    return restore(state, row);
}
function changes(saved, draft) {
    var count = 0, ids = {};
    Object.keys(saved.overrides).concat(Object.keys(draft.overrides)).forEach(function(id) { ids[id] = true; });
    Object.keys(ids).forEach(function(id) { if (JSON.stringify(saved.overrides[id]) !== JSON.stringify(draft.overrides[id])) count++; });
    var before = {}, after = {};
    saved.additions.forEach(function(row) { before[row.id] = row; });
    draft.additions.forEach(function(row) { after[row.id] = row; });
    Object.keys(before).concat(Object.keys(after)).filter(function(id, index, all) { return all.indexOf(id) === index; }).forEach(function(id) {
        if (JSON.stringify(before[id]) !== JSON.stringify(after[id])) count++;
    });
    return count;
}
if (typeof module !== "undefined") module.exports = { category: category, derive: derive, chord: chord, overlaps: overlaps, conflicts: conflicts, categories: categories, filtered: filtered, upsert: upsert, remove: remove, restore: restore, hasSystemDefault: hasSystemDefault, resetSystemDefault: resetSystemDefault, changes: changes };
