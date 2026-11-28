// Pure functions shared by the QML panel and Node tests.
var categoryOrder = ["Applications", "Windows", "Workspaces", "Media & brightness", "Capture & clipboard", "System", "Custom", "Other"];

function clone(value) { return JSON.parse(JSON.stringify(value)); }
function keyName(raw, names, device) {
    names = names || {};
    var key = String(raw || "").trim(), lower = key.toLowerCase();
    var mouse = {272: "Left mouse button", 273: "Right mouse button", 274: "Middle mouse button",
        275: "Mouse side button", 276: "Mouse extra button", 277: "Mouse forward button", 278: "Mouse back button", 279: "Mouse task button"};
    if (/^mouse:\d+$/.test(lower)) return mouse[Number(lower.slice(6))] || "Mouse button " + lower.slice(6);
    var scroll = {mouse_up: "Scroll up", mouse_down: "Scroll down", mouse_left: "Scroll left", mouse_right: "Scroll right"};
    if (scroll[lower]) return scroll[lower];
    if (/^code:\d+$/.test(lower)) {
        var mapping = device && names.devices && names.devices[device] || names.default || {};
        return mapping[lower] ? keyName(mapping[lower], names) : "Physical key " + lower.slice(5);
    }
    if (/^switch:/.test(lower)) return key.slice(7).replace(/^on:/i, "On · ").replace(/^off:/i, "Off · ").replace(/_/g, " ") + " switch";
    var aliases = {super: "Super", win: "Super", logo: "Super", ctrl: "Ctrl", control: "Ctrl", alt: "Alt", shift: "Shift",
        return: "Enter", enter: "Enter", space: "Space", escape: "Escape", esc: "Escape", backspace: "Backspace",
        prior: "Page Up", next: "Page Down", page_up: "Page Up", page_down: "Page Down", pgup: "Page Up", pgdn: "Page Down",
        left: "Left arrow", right: "Right arrow", up: "Up arrow", down: "Down arrow", print: "Print Screen",
        iso_left_tab: "Shift + Tab", iso_level3_shift: "AltGr", num_lock: "Num Lock", caps_lock: "Caps Lock", scroll_lock: "Scroll Lock",
        section: "§", less: "<", greater: ">", comma: ",", period: ".", slash: "/", backslash: "\\", semicolon: ";", colon: ":",
        apostrophe: "'", quotedbl: '"', grave: "`", asciitilde: "~", minus: "-", equal: "=", plus: "Plus (+)",
        bracketleft: "[", bracketright: "]", braceleft: "{", braceright: "}", exclam: "!", question: "?", at: "@", numbersign: "#",
        dollar: "$", percent: "%", asciicircum: "^", ampersand: "&", asterisk: "*", parenleft: "(", parenright: ")", underscore: "_", bar: "|",
        xf86audioraisevolume: "Volume up", xf86audiolowervolume: "Volume down", xf86audiomute: "Mute audio", xf86audiomicmute: "Mute microphone",
        xf86audioplay: "Play / pause", xf86audiopause: "Pause media", xf86audiostop: "Stop media", xf86audionext: "Next track", xf86audioprev: "Previous track",
        xf86monbrightnessup: "Brightness up", xf86monbrightnessdown: "Brightness down",
        xf86kbdbrightnessup: "Keyboard brightness up", xf86kbdbrightnessdown: "Keyboard brightness down", xf86kbdlightonoff: "Toggle keyboard light"};
    if (aliases[lower]) return aliases[lower];
    if (/^kp_/i.test(key)) {
        var pad = {add: "+", subtract: "-", multiply: "*", divide: "/", decimal: "Decimal", separator: "Separator", equal: "="};
        return "Numpad " + (pad[lower.slice(3)] || keyName(key.slice(3), names));
    }
    if (/^(super|control|shift|alt|meta)_[lr]$/i.test(key)) return (/_[l]$/i.test(key) ? "Left " : "Right ") + keyName(key.slice(0, -2), names);
    if (names.symbols && names.symbols[key]) return names.symbols[key].toUpperCase();
    if (key.length === 1) return key.toUpperCase();
    return key.replace(/^XF86/, "").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/_/g, " ").replace(/^\w/, function(c) { return c.toUpperCase(); });
}
function shortcutLabel(raw, names, device) {
    return String(raw || "").split("+").map(function(part) { return keyName(part, names, device); }).join(" + ");
}
function words(value) {
    return String(value).replace(/\.(sh|py|desktop|appimage)$/i, "").replace(/[_-]+/g, " ").replace(/\b\w/g, function(c) { return c.toUpperCase(); });
}
function commandInfo(command) {
    // Tokenize for labels only. Never evaluate shell syntax or display arbitrary arguments.
    var tokens = String(command || "").match(/(?:[^\s"']+|"[^"]*"|'[^']*')+/g) || [];
    tokens = tokens.map(function(token) { return token.replace(/["']/g, ""); });
    var index = 0;
    while (index < tokens.length && (/^[\w]+=.*/.test(tokens[index]) || /^(env|exec|nohup|setsid)$/.test(tokens[index]))) index++;
    while (index < tokens.length && /^-/.test(tokens[index])) index++;
    var executable = (tokens[index] || "").split("/").pop();
    var args = tokens.slice(index + 1);
    if (!executable) return {description: "Run shell command", category: "System"};
    if (/^(bash|sh|python3?|fish)$/.test(executable) && args[0] && !/^-/.test(args[0])) {
        executable = args[0].split("/").pop(); args.shift();
    }
    var name = executable.toLowerCase();
    if (name === "wpctl" || name === "pactl" || name === "amixer") {
        var audio = args.join(" ");
        return {description: /mute/.test(audio) ? (/SOURCE|source|capture/.test(audio) ? "Toggle microphone mute" : "Toggle audio mute")
            : /(?:\d[%]?\+|\+\d)/.test(audio) ? "Increase volume" : /\d[%]?-/.test(audio) ? "Decrease volume" : "Adjust volume", category: "Media & brightness"};
    }
    if (name === "brightnessctl") return {description: /-/.test(args.join(" ")) ? "Decrease brightness" : "Increase brightness", category: "Media & brightness"};
    if (name === "playerctl") {
        var media = {next: "Next track", previous: "Previous track", "play-pause": "Play / pause media", play: "Play media", pause: "Pause media", stop: "Stop media"};
        return {description: media[args[0]] || "Control media playback", category: "Media & brightness"};
    }
    if (/^(hyprshot|grim|slurp|satty|swappy)$/.test(name)) return {description: "Take screenshot", category: "Capture & clipboard"};
    if (/^(wf-recorder|obs-cmd|gpu-screen-recorder)$/.test(name)) return {description: "Control screen recording", category: "Capture & clipboard"};
    if (name === "pypr" && args[0] === "toggle") return {description: "Toggle " + words(args[1] || "scratchpad") + " scratchpad", category: "Workspaces"};
    if (/^(hyprlock|swaylock)$/.test(name)) return {description: "Lock screen", category: "System"};
    if (name === "hyprsunset" || name === "hyprsunset.sh") return {description: "Toggle night light", category: "System"};
    if (name === "flatpak" && args[0] === "run") {
        executable = args.filter(function(arg, i) { return i > 0 && !/^-/.test(arg); })[0] || "Flatpak application";
    }
    if (/\.(sh|py)$/i.test(executable)) return {description: words(executable)};
    return {description: "Open " + words(executable), category: "Applications"};
}
function actionInfo(row) {
    if (row.command) return commandInfo(row.command);
    var action = row.dispatcher || {}, params = action.params || {};
    if (action.name === "focus") {
        if (params.workspace !== undefined) return {description: params.workspace === "e+1" ? "Next workspace" : params.workspace === "e-1" ? "Previous workspace" : "Open workspace " + params.workspace, category: "Workspaces"};
        return {description: params.direction ? "Focus " + params.direction : "Focus window", category: "Windows"};
    }
    if (action.name === "window.move" && params.workspace !== undefined) return {description: "Move window to workspace " + params.workspace, category: "Workspaces"};
    var names = {"window.close": "Close window", "window.fullscreen_state": "Change window fullscreen state",
        "window.pseudo": "Toggle pseudo tiling", "window.drag": "Move window with mouse", "window.resize": "Resize window",
        "window.move": "Move window", "group.toggle": "Toggle window group", "group.next": "Next window in group",
        "group.previous": "Previous window in group", "no_op": "Ignore key", "exit": "Exit Hyprland", "reload_config": "Reload configuration"};
    if (action.name === "window.fullscreen_state" && params.action === "toggle") return {description: "Toggle fullscreen window", category: "Windows"};
    if (action.name === "layout") return {description: action.params === "togglesplit" ? "Toggle split layout" : "Change window layout", category: "Windows"};
    if (action.name === "submap") return {description: "Switch to " + (action.params || "default") + " submap", category: "System"};
    if (names[action.name]) return {description: names[action.name], category: /^(window\.|group\.)/.test(action.name) ? "Windows" : "System"};
    if (action.name) return {description: "Hyprland: " + words(action.name.replace(/\./g, " ")), category: "System"};
    var source = String(row.source || "").split("/").pop();
    return {description: "Lua callback" + (source ? " · " + source + (row.line ? ":" + row.line : "") : ""), category: "Custom"};
}
function label(row) { return row.description || actionInfo(row).description; }
function category(row) {
    if (row.category) return row.category;
    var inferred = actionInfo(row);
    var description = String(row.description || inferred.description).toLowerCase();
    var source = String(row.source || "").toLowerCase();
    if (/workspace|scratchpad/.test(description)) return "Workspaces";
    if (/volume|audio|mute|microphone|brightness|media|player/.test(description) || /\/media\.lua$/.test(source)) return "Media & brightness";
    if (/screenshot|screenrecord|clipboard|color picker|record|replay|dictat|voxtype/.test(description) || /clipboard|voxtype/.test(source)) return "Capture & clipboard";
    if (/window|focus|group|monitor|tiling|floating|split layout|minimize/.test(description) || /\/tiling\.lua$/.test(source)) return "Windows";
    if (/\/applications\.lua$/.test(source) || /browser|terminal|file manager|launch|calculator|editor/.test(description)) return "Applications";
    if (/menu|lock|theme|notification|night ?light|system|keyboard|power|wifi|bluetooth|wallpaper|waybar|sunset/.test(description)) return "System";
    return row.custom ? "Custom" : inferred.category || "Applications";
}
function derive(base, state, keyNames) {
    var rows = base.map(function(raw) {
        var row = clone(raw), patch = state.overrides[row.id] || {};
        row.category = category(row);
        row.original = clone(raw);
        row.options = row.options || {};
        Object.keys(patch).forEach(function(key) {
            if (key === "options") Object.keys(patch.options).forEach(function(flag) { row.options[flag] = patch.options[flag]; });
            else row[key] = patch[key];
        });
        row.displayDescription = label(row);
        row.displayKeys = shortcutLabel(row.keys, keyNames, row.options.device);
        row.modified = Object.keys(patch).length > 0;
        row.custom = false;
        return row;
    });
    state.additions.forEach(function(raw) {
        var row = clone(raw);
        row.custom = true;
        row.source = "Created in keybinding editor";
        row.displayDescription = label(row);
        row.displayKeys = shortcutLabel(row.keys, keyNames, (row.options || {}).device);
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
                result[rows[i].id].push(label(rows[j]));
                result[rows[j].id].push(label(rows[i]));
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
function searchWords(value) {
    return String(value || "").toLowerCase().split(/[\s+]+/).reduce(function(words, word) {
        // Retain punctuation keys while also finding words in Speech-to-text and KP_Enter.
        return words.concat([word], word.split(/[_/-]+/));
    }, []).filter(function(word) { return word.length > 0; });
}
function filtered(rows, query, selectedCategory, onlyConflicts, conflictMap) {
    // Keep XKB names such as KP_Enter intact until their readable aliases are resolved.
    var terms = String(query || "").toLowerCase().split(/[\s+]+/).filter(function(term) { return term.length > 0; }).map(function(term) {
        return {text: term, key: searchWords(keyName(term))};
    });
    return rows.filter(function(row) {
        if (selectedCategory && row.category !== selectedCategory) return false;
        if (onlyConflicts && !conflictMap[row.id]) return false;
        var visibleWords = searchWords((row.displayDescription || label(row)) + " " + row.category);
        var keyWords = searchWords(row.keys + " " + (row.displayKeys || shortcutLabel(row.keys)));
        function startsWith(words, term) {
            return words.some(function(word) { return word.indexOf(term) === 0; });
        }
        // Prefixes avoid incidental letters inside paths or words; separators never change search modes.
        return terms.every(function(term) {
            return startsWith(visibleWords, term.text) || startsWith(keyWords, term.text)
                || term.key.every(function(word) { return startsWith(keyWords, word); });
        });
    }).sort(function(a, b) {
        var ai = categoryOrder.indexOf(a.category), bi = categoryOrder.indexOf(b.category);
        if (ai < 0) ai = categoryOrder.length;
        if (bi < 0) bi = categoryOrder.length;
        return ai - bi || a.category.localeCompare(b.category) || label(a).localeCompare(label(b)) || a.keys.localeCompare(b.keys);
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
if (typeof module !== "undefined") module.exports = { keyName: keyName, shortcutLabel: shortcutLabel, label: label, category: category, derive: derive, chord: chord, overlaps: overlaps, conflicts: conflicts, categories: categories, filtered: filtered, upsert: upsert, remove: remove, restore: restore, hasSystemDefault: hasSystemDefault, resetSystemDefault: resetSystemDefault, changes: changes };
