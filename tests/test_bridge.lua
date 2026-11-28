local project = assert(arg[1])
local config = os.getenv("XDG_CONFIG_HOME") .. "/hypr/keybindings-editor/overrides.lua"
local catalog_path = os.getenv("XDG_STATE_HOME") .. "/omarchy-keybindings/catalog.json"
local live, scope, calls, count = {}, "", {}, 0
local function assert_eq(a, b, message) assert(a == b, (message or "mismatch") .. ": " .. tostring(a) .. " ~= " .. tostring(b)) end
local function raw_bind(keys, action, options)
  live[#live + 1] = {keys = keys, action = action, options = options or {}, scope = scope}
  return "bind-return"
end
local function raw_unbind(keys)
  local retained = {}
  for _, row in ipairs(live) do if row.keys ~= keys or row.scope ~= scope then retained[#retained + 1] = row end end
  live = retained
  return "unbind-return"
end
local function raw_submap(name, callback)
  local previous = scope; scope = name
  local ok, err = pcall(callback)
  scope = previous
  if not ok then error(err) end
end
local function raw_exec(command) return function() calls[#calls + 1] = command end end
hl = {bind = raw_bind, unbind = raw_unbind, define_submap = raw_submap, dsp = {exec_cmd = raw_exec}}
local function write_state(value)
  local file = assert(io.open(config, "w")); file:write("return " .. value); file:close()
end
local function read_catalog()
  local file = assert(io.open(catalog_path)); local raw = file:read("*a"); file:close(); return raw
end
local function fresh()
  live, scope, calls = {}, "", {}
  local bridge = dofile(project .. "/bridge.lua")
  bridge.start()
  return bridge
end
local function test(name, fn)
  write_state('{version=1,overrides={},additions={}}')
  fn()
  count = count + 1
  print("ok " .. count .. " - " .. name)
end
local function json_unquote(raw)
  return raw:gsub('\\u(%x%x%x%x)', function(hex) return string.char(tonumber(hex, 16)) end)
end
local function first_id()
  local raw = read_catalog()
  return json_unquote(assert(raw:match('"id":"(.-)"')))
end
local function fixture()
  hl.bind("SUPER + K", raw_exec("first"), {description = "First", repeating = true})
  hl.bind("SUPER + K", raw_exec("second"), {description = "Second", release = true})
  hl.bind("SUPER + J", raw_exec("third"), {description = "Third"})
end
local function load_fixture() local bridge = fresh(); fixture(); bridge.finish(); return first_id() end

test("empty overrides preserve callbacks flags order and API return", function()
  local bridge = fresh()
  local action = function() calls[#calls + 1] = "callback" end
  assert_eq(hl.bind("SUPER + K", action, {repeating = true}), "bind-return")
  bridge.finish()
  assert_eq(#live, 1); assert_eq(live[1].action, action); assert(live[1].options.repeating)
  assert_eq(#calls, 0); live[1].action(); assert_eq(calls[1], "callback")
  assert_eq(hl.bind, raw_bind); assert_eq(hl.unbind, raw_unbind); assert_eq(hl.dsp.exec_cmd, raw_exec)
end)

test("capture expanded loops", function()
  local bridge = fresh()
  for i = 1, 10 do hl.bind("SUPER + code:" .. (i + 9), function() return i end, {description = "Workspace " .. i}) end
  bridge.finish(); assert_eq(#live, 10)
  local _, matches = read_catalog():gsub('"id":', '"id":'); assert_eq(matches, 10)
end)

test("observed unbind removes only its original chord", function()
  local bridge = fresh(); fixture()
  assert_eq(hl.unbind("SUPER + K"), "unbind-return")
  bridge.finish(); assert_eq(#live, 1); assert_eq(live[1].keys, "SUPER + J")
end)

test("remap one duplicate without losing siblings or action", function()
  local id = load_fixture()
  write_state('{version=1,overrides={[' .. string.format('%q', id) .. ']={keys="SUPER + L"}},additions={}}')
  local bridge = fresh(); fixture(); local original = live[1].action; bridge.finish()
  assert_eq(#live, 3)
  local moved, sibling
  for _, row in ipairs(live) do
    if row.keys == "SUPER + L" then moved = row end
    if row.keys == "SUPER + K" then sibling = row end
  end
  assert(moved and sibling); assert_eq(moved.action, original); assert(sibling.options.release)
  assert_eq(#calls, 0)
end)

test("deletion keeps same-chord siblings", function()
  local id = load_fixture()
  write_state('{version=1,overrides={[' .. string.format('%q', id) .. ']={disabled=true}},additions={}}')
  local bridge = fresh(); fixture(); bridge.finish(); assert_eq(#live, 2)
  for _, row in ipairs(live) do assert(row.options.description ~= "First") end
end)

test("conflicting additions append without blocking or erasing", function()
  write_state('{version=1,overrides={},additions={{keys="SUPER + K",description="New",command="new",submap="",options={}}}}')
  local bridge = fresh(); fixture(); bridge.finish(); assert_eq(#live, 4)
  assert_eq(#calls, 0)
  local names = {}
  for _, row in ipairs(live) do if row.keys == "SUPER + K" then names[#names + 1] = row.options.description end end
  assert_eq(table.concat(names, ","), "First,Second,New")
end)

test("replacement command is not run during Apply", function()
  local id = load_fixture()
  write_state('{version=1,overrides={[' .. string.format('%q', id) .. ']={command="replacement"}},additions={}}')
  local bridge = fresh(); fixture(); bridge.finish(); assert_eq(#calls, 0)
  for _, row in ipairs(live) do if row.options.description == "First" then row.action() end end
  assert_eq(calls[1], "replacement")
end)

test("submaps and nesting restore context", function()
  local bridge = fresh()
  hl.define_submap("resize", function()
    hl.bind("K", raw_exec("outer"), {description = "Outer"})
    hl.define_submap("nested", function() hl.bind("K", raw_exec("inner"), {description = "Inner"}) end)
    hl.bind("J", raw_exec("after"), {description = "After"})
  end)
  hl.bind("K", raw_exec("global"), {description = "Global"})
  bridge.finish()
  assert_eq(live[1].scope, "resize"); assert_eq(live[2].scope, "nested"); assert_eq(live[3].scope, "resize"); assert_eq(live[4].scope, "")
  assert(read_catalog():find('"submap":"nested"', 1, true))
end)

test("category-only changes do not rebuild bindings", function()
  local id = load_fixture()
  write_state('{version=1,overrides={[' .. string.format('%q', id) .. ']={category="Favorite"}},additions={}}')
  local bridge = fresh(); fixture(); local before = live[1]; bridge.finish()
  assert_eq(live[1], before)
end)

test("API restoration after interrupted config", function()
  local first = fresh()
  assert(hl.bind ~= raw_bind)
  local second = dofile(project .. "/bridge.lua"); second.start(); second.finish()
  assert_eq(hl.bind, raw_bind); assert_eq(hl.define_submap, raw_submap)
end)

test("invalid state reports error after restoring APIs", function()
  write_state('error("broken state")')
  local bridge = fresh(); fixture()
  local ok = pcall(bridge.finish)
  assert(not ok); assert_eq(hl.bind, raw_bind)
end)

test("known exec commands and JSON escaping", function()
  local bridge = fresh()
  hl.bind("SUPER + K", hl.dsp.exec_cmd('echo "quoted" \\ text'), {description = "Tabs\tand\nlines"})
  bridge.finish()
  local raw = read_catalog()
  assert(raw:find('"command":', 1, true)); assert(raw:find('\\u0009', 1, true)); assert_eq(#calls, 0)
end)

test("native action metadata preserves callbacks arguments and factory restoration", function()
  local args = {}
  local focus = function(...) args[#args + 1] = table.pack(...); return function() return "focus" end end
  local close = function(...) args[#args + 1] = table.pack(...); return function() return "close" end end
  hl.dsp.focus, hl.dsp.window = focus, {close = close}
  local bridge = fresh()
  local params = {workspace = 3, ignored = function() end}
  local action = hl.dsp.focus(params)
  hl.bind("F3", action)
  hl.bind("SUPER + X", hl.dsp.window.close())
  params.workspace = 99
  bridge.finish()
  assert_eq(args[1].n, 1); assert_eq(args[1][1], params); assert_eq(args[2].n, 0)
  assert_eq(live[1].action, action); assert_eq(live[1].action(), "focus")
  assert_eq(live[1].options.description, nil)
  assert_eq(hl.dsp.focus, focus); assert_eq(hl.dsp.window.close, close)
  local raw = read_catalog()
  assert(raw:find('"dispatcher":{"name":"focus","params":{"workspace":3}}', 1, true))
  assert(raw:find('"dispatcher":{"name":"window.close"}', 1, true))
  assert(not raw:find('"ignored"', 1, true)); assert_eq(#calls, 0)
  hl.dsp.focus, hl.dsp.window = nil, nil
end)

local function system_fixture()
  local path = os.getenv("OMARCHY_PATH") .. "/default/hypr/fixture.lua"
  local file = assert(io.open(path, "w"))
  file:write('hl.bind("SUPER + K", function() return 42 end, {description="System default", repeating=true})')
  file:close()
  dofile(path)
end

test("catalog distinguishes system and user provenance", function()
  local bridge = fresh(); system_fixture()
  hl.bind("SUPER + J", function() end, {description="User binding"})
  bridge.finish()
  local raw = read_catalog()
  assert(raw:find('"system_default":true', 1, true))
  assert(raw:find('"system_default":false', 1, true))
end)

test("system reset after remap restores callback options and keys", function()
  local bridge = fresh(); system_fixture(); bridge.finish(); local id = first_id()
  write_state('{version=1,overrides={[' .. string.format('%q', id) .. ']={keys="SUPER + L",command="replacement",options={repeating=false}}},additions={}}')
  bridge = fresh(); system_fixture(); bridge.finish()
  assert_eq(live[1].keys, "SUPER + L"); assert_eq(live[1].options.repeating, false)
  write_state('{version=1,overrides={},additions={}}')
  bridge = fresh(); system_fixture(); bridge.finish()
  assert_eq(live[1].keys, "SUPER + K"); assert_eq(live[1].action(), 42); assert_eq(live[1].options.repeating, true)
  assert_eq(first_id(), id, "catalog metadata must not change identity")
end)

test("system reset restores an editor-disabled binding", function()
  local bridge = fresh(); system_fixture(); bridge.finish(); local id = first_id()
  write_state('{version=1,overrides={[' .. string.format('%q', id) .. ']={disabled=true}},additions={}}')
  bridge = fresh(); system_fixture(); bridge.finish(); assert_eq(#live, 0)
  write_state('{version=1,overrides={},additions={}}')
  bridge = fresh(); system_fixture(); bridge.finish(); assert_eq(#live, 1); assert_eq(live[1].action(), 42)
end)

test("portable sources omit roots and preserve occurrences", function()
  local bridge = fresh(); system_fixture()
  hl.bind("SUPER + J", hl.dsp.exec_cmd("known"), {description="User binding"})
  hl.bind("SUPER + J", hl.dsp.exec_cmd("known"), {description="User binding"})
  bridge.finish()
  local raw = read_catalog()
  assert(raw:find('"portable":{"kind":"omarchy","occurrence":1,"path":"default/hypr/fixture.lua"}', 1, true))
  assert(raw:find('"portable":{"kind":"unknown","occurrence":2,"path":""}', 1, true))
  assert_eq(#calls, 0)
end)

print("Passed " .. count .. " Lua bridge tests")
