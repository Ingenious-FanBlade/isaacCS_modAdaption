local directory, sdk, config = table.unpack(arg)
local makeGame = dofile(directory .. "/game.lua")
local makeDeclarations = dofile(directory .. "/declarations.lua")
local input = assert(loadfile(config, "t", {}))()

local function field(value)
  value = tostring(value)
  io.write(#value, ":", value)
end

local api, register, finish = makeDeclarations(input.side)
local game = makeGame(input.folder, sdk, { api = api, register = register })
local original = game.env.RegisterMod(input.target, 1)
if input.patched then
  original.IsaacCSHooks = {}
  for _, name in ipairs(input.hooks) do original.IsaacCSHooks[name] = function() end end
end
game:load(input.folder .. "/main.lua")
local entries = finish(input.target, original)
local compat
for mod in pairs(entries) do
  if mod ~= original then
    assert(compat == nil, "expected one compatibility mod object")
    compat = mod
  end
end
assert(compat, "missing compatibility mod object")
for _, mod in ipairs({ original, compat }) do
  local entry = entries[mod]
  field(mod.Name)
  field(entry.version or "")  -- empty: the upstream mod is not declared yet
  field(entry.api or 0)
  field(#entry.records)
  for _, record in ipairs(entry.records) do
    field(record.kind)
    field(record.name)
    field(record.text)
    field(table.concat(record.keys or {}, ","))
    field(record.defaultWrite and "1" or "0")
  end
end
