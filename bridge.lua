-- Captures real callbacks during normal config loading; never evaluates source text.
local M = {}
local home = assert(os.getenv("HOME"), "HOME is required")
local config = (os.getenv("XDG_CONFIG_HOME") or home .. "/.config") .. "/hypr/keybindings-editor"
local state_dir = (os.getenv("XDG_STATE_HOME") or home .. "/.local/state") .. "/omarchy-keybindings"
local original, records, counts, commands, dispatchers, current_submap
local this_source = debug.getinfo(1, "S").source
local system_prefix = (os.getenv("OMARCHY_PATH") or "/usr/share/omarchy"):gsub("/+$", "") .. "/default/hypr/"

local function copy(t)
  local out = {}
  for k, v in pairs(t or {}) do out[k] = v end
  return out
end

local function json(value)
  local kind = type(value)
  if kind == "nil" then return "null" end
  if kind == "boolean" or kind == "number" then return tostring(value) end
  if kind == "string" then
    return '"' .. value:gsub('[%z\1-\31\\"]', function(c)
      return string.format("\\u%04x", c:byte())
    end) .. '"'
  end
  assert(kind == "table", "unsupported catalog value: " .. kind)
  local result = {}
  if #value > 0 then
    for _, v in ipairs(value) do result[#result + 1] = json(v) end
    return "[" .. table.concat(result, ",") .. "]"
  end
  for k, v in pairs(value) do result[#result + 1] = json(tostring(k)) .. ":" .. json(v) end
  table.sort(result)
  return "{" .. table.concat(result, ",") .. "}"
end

local modifiers = { SUPER = 64, WIN = 64, LOGO = 64, SHIFT = 1, CTRL = 4, CONTROL = 4, ALT = 8, MOD2 = 16, MOD3 = 32, MOD5 = 128 }
local function chord(keys)
  local mask, key, seen = 0, "", {}
  for token in tostring(keys):gmatch("[^+]+") do
    local part = token:match("^%s*(.-)%s*$")
    local bit = modifiers[part:upper()]
    if bit then
      if not seen[bit] then mask = mask + bit; seen[bit] = true end
    else key = part end
  end
  -- Keep symbol case: Hyprland's unbind is case-sensitive.
  return tostring(mask) .. ":" .. key
end

local function group(keys, submap) return submap .. "\31" .. chord(keys) end

local function source_location()
  for level = 3, 16 do
    local info = debug.getinfo(level, "Sl")
    if not info then break end
    if info.source ~= this_source and info.source:sub(1, 1) == "@"
        and not info.source:match("/default/hypr/helpers%.lua$") then
      return info.source:sub(2), info.currentline
    end
  end
  return "runtime", 0
end

local function portable_source(source, occurrence)
  local roots = {
    {kind = "omarchy", path = (os.getenv("OMARCHY_PATH") or "/usr/share/omarchy"):gsub("/+$", "") .. "/"},
    {kind = "config", path = (os.getenv("XDG_CONFIG_HOME") or home .. "/.config"):gsub("/+$", "") .. "/"},
  }
  for _, root in ipairs(roots) do
    if source:sub(1, #root.path) == root.path then
      return {kind = root.kind, path = source:sub(#root.path + 1), occurrence = occurrence}
    end
  end
  return {kind = "unknown", path = "", occurrence = occurrence}
end

local function clean_options(options)
  local result = {}
  for k, v in pairs(options) do
    if type(v) == "string" or type(v) == "boolean" or type(v) == "number" then result[k] = v end
  end
  return result
end

local function restore()
  if not original then return end
  hl.bind, hl.unbind, hl.define_submap = original.bind, original.unbind, original.define_submap
  for _, entry in ipairs(original.dispatchers) do entry.owner[entry.key] = entry.fn end
  _G.__omarchy_keybindings_restore = nil
end

function M.start()
  if _G.__omarchy_keybindings_restore then _G.__omarchy_keybindings_restore() end
  original = { bind = hl.bind, unbind = hl.unbind, define_submap = hl.define_submap, exec_cmd = hl.dsp.exec_cmd, dispatchers = {} }
  records, counts, commands, dispatchers, current_submap = {}, {}, {}, {}, ""
  _G.__omarchy_keybindings_restore = restore
  local seen = {}
  local function capture_factories(owner, prefix)
    if seen[owner] then return end
    seen[owner] = true
    for key, fn in pairs(owner) do
      local name = prefix .. key
      if type(fn) == "table" then capture_factories(fn, name .. ".")
      elseif type(fn) == "function" then
        original.dispatchers[#original.dispatchers + 1] = {owner = owner, key = key, fn = fn}
        owner[key] = function(...)
          local action = fn(...)
          if action ~= nil then
            -- Presentation metadata only; never part of binding IDs or saved overrides.
            local param = select(1, ...)
            local kind = type(param)
            local params
            if kind == "table" then params = clean_options(param)
            elseif kind == "string" or kind == "number" or kind == "boolean" then params = param end
            if name == "exec_cmd" then params = nil end
            dispatchers[action] = {name = name, params = params}
            if name == "exec_cmd" then commands[action] = param end
          end
          return action
        end
      end
    end
  end
  capture_factories(hl.dsp, "")
  hl.bind = function(keys, action, options)
    options = copy(options)
    local source, line = source_location()
    local identity_source = source:gsub("^" .. home:gsub("([^%w])", "%%%1"), "~")
    local stem = table.concat({identity_source, current_submap, tostring(keys), options.description or "", json(clean_options(options))}, "\31")
    counts[stem] = (counts[stem] or 0) + 1
    records[#records + 1] = {
      id = stem .. "\31" .. counts[stem], keys = keys, action = action,
      options = options, command = commands[action], dispatcher = dispatchers[action], submap = current_submap,
      source = source, line = line, active = true,
      portable = portable_source(source, counts[stem]),
    }
    return original.bind(keys, action, options)
  end
  hl.unbind = function(keys, ...)
    local key_group = group(keys, current_submap)
    for _, row in ipairs(records) do
      if group(row.keys, row.submap) == key_group then row.active = false end
    end
    return original.unbind(keys, ...)
  end
  hl.define_submap = function(name, callback, ...)
    local parent = current_submap
    return original.define_submap(name, function(...)
      current_submap = name
      local results = table.pack(pcall(callback, ...))
      current_submap = parent
      if not results[1] then error(results[2], 0) end
      return table.unpack(results, 2, results.n)
    end, ...)
  end
end

local function in_submap(name, callback)
  if name == "" then return callback() end
  -- Nested definitions restore their parent's context, but names remain flat.
  return original.define_submap(name, callback)
end

local function load_state()
  local file = io.open(config .. "/overrides.lua", "r")
  if not file then return {version = 1, overrides = {}, additions = {}} end
  file:close()
  local data = dofile(config .. "/overrides.lua")
  assert(type(data) == "table" and data.version == 1 and type(data.overrides) == "table" and type(data.additions) == "table", "invalid keybinding editor state")
  return data
end

local function apply_and_export()
  local data = load_state()
  local touched, by_id, effective, base = {}, {}, {}, {}
  for _, row in ipairs(records) do
    if row.active then
      by_id[row.id] = true
      base[#base + 1] = {
        id = row.id, keys = row.keys, description = row.options.description or "",
        options = clean_options(row.options), command = row.command, dispatcher = row.dispatcher,
        submap = row.submap, source = row.source, line = row.line, portable = row.portable,
        system_default = row.source:sub(1, #system_prefix) == system_prefix,
      }
      local patch = data.overrides[row.id]
      local result = copy(row)
      result.options = copy(row.options)
      if patch then
        result.keys = patch.keys or row.keys
        if patch.description ~= nil then result.options.description = patch.description end
        for k, v in pairs(patch.options or {}) do result.options[k] = v end
        if patch.command ~= nil then result.action = original.exec_cmd(patch.command) end
        result.active = patch.disabled ~= true
        -- Category-only edits do not touch compositor bindings.
        if patch.keys or patch.description or patch.options or patch.command or patch.disabled then
          touched[group(row.keys, row.submap)] = { keys = row.keys, submap = row.submap }
          if result.active then touched[group(result.keys, result.submap)] = { keys = result.keys, submap = result.submap } end
        end
      end
      effective[#effective + 1] = result
    end
  end
  for _, row in ipairs(data.additions) do
    touched[group(row.keys, row.submap or "")] = {keys = row.keys, submap = row.submap or ""}
  end
  for _, item in pairs(touched) do
    in_submap(item.submap, function() original.unbind(item.keys) end)
  end
  for _, row in ipairs(effective) do
    if row.active and touched[group(row.keys, row.submap)] then
      in_submap(row.submap, function() original.bind(row.keys, row.action, row.options) end)
    end
  end
  for _, row in ipairs(data.additions) do
    if not row.disabled then
      local options = copy(row.options)
      options.description = row.description
      in_submap(row.submap or "", function() original.bind(row.keys, original.exec_cmd(row.command), options) end)
    end
  end
  local orphans = {}
  for id in pairs(data.overrides) do if not by_id[id] then orphans[#orphans + 1] = id end end
  local generation = tostring(os.time()) .. ":" .. tostring(os.clock()) .. ":" .. tostring({})
  local catalog = {version = 1, generation = generation, rows = base, orphans = orphans}
  -- Encode empty arrays explicitly, unlike the generic table encoder.
  local encoded = json(catalog):gsub('"rows":{}', '"rows":[]'):gsub('"orphans":{}', '"orphans":[]')
  local temp = state_dir .. "/catalog.json.tmp"
  local file = assert(io.open(temp, "w"), "keybinding editor catalog directory is missing")
  assert(file:write(encoded .. "\n"))
  assert(file:close())
  assert(os.rename(temp, state_dir .. "/catalog.json"))
end

function M.finish()
  restore()
  local ok, err = pcall(apply_and_export)
  if not ok then error("Keybinding editor: " .. tostring(err), 0) end
end

return M
