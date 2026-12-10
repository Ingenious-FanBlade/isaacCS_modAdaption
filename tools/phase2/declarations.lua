-- The registration subset of IsaacCS API 2, using the handshake's declaration text.
local scalar = { bool = 1, int = 4, float = 4, number = 8, vector = 8, color = 28, kcolor = 16, entity = 2, player = 1 }

local function nameField(value)
  assert(type(value) == "string" and value ~= "" and not value:find("%z"), "expected a non-empty name")
  return #value .. ":" .. value
end

local function sortedNames(fields)
  assert(type(fields) == "table", "expected a field table")
  local names = {}
  for name in pairs(fields) do
    nameField(name)
    names[#names + 1] = name
  end
  assert(#names > 0, "expected at least one field")
  table.sort(names) -- The standalone Lua process uses the C locale.
  return names
end

local function bounded(value, max)
  local number = type(value) == "number" and math.tointeger(value)
  assert(number and number >= 0 and number <= max, "value outside integer range 0–" .. max)
  return number
end

local function compile(def, active)
  if scalar[def] then return def, scalar[def] end
  assert(type(def) == "table" and not active[def], "expected a finite IsaacCS type")
  local kind, opts = next(def)
  assert(type(opts) == "table" and next(def, kind) == nil, "expected one container type")
  active[def] = true
  local text, bytes
  if kind == "struct" then
    local fields = sortedNames(opts)
    local parts = { "struct{" }
    bytes = (#fields + 7) // 8
    for _, key in ipairs(fields) do
      local child, size = compile(opts[key], active)
      parts[#parts + 1] = nameField(key) .. "=" .. child .. ";"
      bytes = bytes + size
    end
    text = table.concat(parts) .. "}"
  else
    assert(kind == "string" or kind == "list" or kind == "map", "unknown container type")
    local max = bounded(opts.max, kind == "string" and 1024 or 65535)
    text, bytes = kind .. "(" .. max .. ")", 2 + max
    if kind ~= "string" then
      local child, itemBytes = compile(opts.of, active)
      if kind == "map" then
        local keySize
        if opts.key == "string" then
          keySize = bounded(opts.keymax == nil and 64 or opts.keymax, 65535)
          itemBytes = itemBytes + 2 + keySize
        else
          assert(opts.key == "int" and opts.keymax == nil, "invalid map key definition")
          keySize, itemBytes = 0, itemBytes + 4
        end
        text = text .. opts.key .. keySize .. ":"
      end
      text, bytes = text .. child, 2 + max * itemBytes
    end
  end
  assert(bytes <= 65536, "value encoding exceeds 64 KiB")
  active[def] = nil
  return text, bytes
end

local function selector(filter)
  assert(type(filter) == "table", "expected an entity filter")
  local parts = {}
  for i, key in ipairs({ "type", "variant", "subtype" }) do
    local value = filter[key]
    parts[i] = i > 1 and value == nil and "*" or bounded(value, 2147483647)
  end
  return table.concat(parts, "/")
end

return function(side)
  local api = { api = 2, _isaaccs = { native = true } }
  local entries, waiters, loading = {}, {}, true
  local invalid
  local function entry(mod)
    assert(loading and entries[mod], "declaration requires a mod object in its loading phase")
    return entries[mod]
  end
  local function append(mod, kind, name, text, filter, keys, defaultWrite)
    local target = entry(mod)
    local identity = kind .. " " .. nameField(name) .. (filter or "")
    assert(not target.names[identity], "duplicate declaration " .. identity)
    target.names[identity] = true
    table.insert(target.records, { kind = kind, name = name, text = text, keys = keys, defaultWrite = defaultWrite })
  end
  local function record(mod, kind, name, opts, filter)
    assert(type(opts) == "table", "expected declaration options")
    local scope = filter and "entity" or (opts.scope or "global")
    assert(filter or scope == "global" or scope == "player", "invalid scope")
    assert(opts.private == nil or (type(opts.private) == "boolean" and (not opts.private or scope == "player")),
      "private requires a player scope")
    local rate = opts.rate or "world"
    assert(rate == "world" or rate == "low" or rate == "mark", "invalid rate")
    for _, key in ipairs({ "get", "set", "reset", "handler" }) do
      assert(opts[key] == nil or type(opts[key]) == "function", key .. " must be a function")
    end
    local definition = opts.type
    if kind == "Intent" then definition = opts.args end
    local kindText = compile(definition, {})
    local text = table.concat({ kind, nameField(name), scope, rate, opts.private and "private" or "public",
      filter or "", kindText }, " ")
    append(mod, kind, name, text, kind == "EntityData" and filter or nil, nil,
      kind == "State" and opts.set == nil)
  end

  function api.Declare(mod, info)
    local target = entry(mod)
    assert(not target.version, "duplicate Declare")
    local version, required = info, api.api
    if type(info) == "table" then
      version = info.version
      if info.api ~= nil then required = info.api end
    end
    nameField(version)
    assert(math.type(required) == "integer" and required > 0 and required <= api.api, "unsupported SDK API")
    target.version, target.api = version, required
  end
  function api.State(mod, name, opts) record(mod, "State", name, opts) end
  function api.EntityData(mod, filter, fields)
    local match = selector(filter)
    for _, name in ipairs(sortedNames(fields)) do record(mod, "EntityData", name, { type = fields[name] }, match) end
  end
  function api.EntityState(mod, name, opts)
    assert(type(opts) == "table" and type(opts.get) == "function" and type(opts.set) == "function",
      "EntityState requires get and set")
    record(mod, "EntityState", name, opts, selector(opts.filter))
  end
  function api.Intent(mod, name, opts)
    assert(type(opts) == "table" and type(opts.handler) == "function", "Intent requires a handler")
    record(mod, "Intent", name, opts)
  end
  function api.Keys(mod, buttons)
    assert(type(buttons) == "table" and #buttons > 0, "Keys requires a non-empty array")
    local keys, seen = {}, {}
    for index, key in pairs(buttons) do
      assert(math.type(index) == "integer" and index >= 1 and index <= #buttons
        and math.type(key) == "integer" and key >= 0 and key <= 511 and not seen[key], "invalid or duplicate key")
      keys[#keys + 1], seen[key] = key, true
    end
    assert(#keys == #buttons, "Keys requires a dense array")
    table.sort(keys)
    append(mod, "Keys", "keys", "Keys " .. table.concat(keys, ","), nil, keys)
  end
  function api.WhenModLoaded(name, fn)
    assert(loading and type(fn) == "function", "WhenModLoaded requires a loading-phase callback")
    nameField(name)
    waiters[#waiters + 1] = { name, fn }
  end
  function api.IsClient() return side == "client" end
  for _, name in ipairs({ "SCENE_STARTED", "SCENE_ENDED", "ENTITY_INSTALLED", "ENTITY_REMOVED", "STATE_CHANGED", "INTENT_RESULT" }) do
    api["CLIENT_" .. name] = "CLIENT_" .. name
  end
  function api.AddCallback(mod, id, fn)
    assert(type(id) == "string" and api[id] == id and type(fn) == "function", "invalid IsaacCS callback")
    mod:AddCallback(id, fn)
  end
  function api.MarkDirty() end
  function api.GetParticipant() return 0 end
  function api.GetPlayerByParticipant() return nil end
  function api.GetLocalPlayer() return nil end
  function api.IsLocalPlayer() return false end
  function api.IsKeyPressed() return false end
  function api.IsKeyTriggered() return false end
  function api.SendIntent() return nil end

  for _, method in ipairs({ "Declare", "State", "EntityData", "EntityState", "Intent", "Keys", "WhenModLoaded" }) do
    local register = api[method]
    api[method] = function(...)
      local ok, message = pcall(register, ...)
      if not ok then
        invalid = invalid or message
        error(message, 2)
      end
    end
  end

  local function register(mod)
    entries[mod] = { names = {}, records = {} }
  end
  local function finish(targetName, target)
    for _, waiter in ipairs(waiters) do
      assert(waiter[1] == targetName, "WhenModLoaded target does not match upstream lock: " .. waiter[1])
      waiter[2](target)
    end
    loading = false
    assert(not invalid, invalid)
    for mod, declaration in pairs(entries) do
      -- The skeleton leaves the upstream mod undeclared until one of its features is implemented.
      assert(declaration.version or mod == target, "missing Declare for " .. mod.Name)
    end
    return entries
  end
  return api, register, finish
end
