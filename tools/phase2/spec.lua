local directory, sdk, config = table.unpack(arg)
local makeGame = dofile(directory .. "/game.lua")
local input = assert(loadfile(config, "t", {}))()
local expected, failures, manual, waiting = {}, 0, {}, 0
for _, name in ipairs(input.cases) do expected[name] = true end

local spec = { fixture = input.fixture, patched = input.patched }
function spec.game(options)
  return makeGame(input.adapter, sdk, options or {})
end

function spec.equal(actual, wanted)
  assert(actual == wanted, ("expected %s, got %s"):format(tostring(wanted), tostring(actual)))
end

local function claim(name)
  assert(expected[name], "unknown or duplicate failure mode: " .. tostring(name))
  expected[name] = nil
end

function spec.case(name, run)
  claim(name)
  local ok, message = xpcall(run, debug.traceback)
  if ok then return end
  -- A task nobody has implemented yet is expected to fail its cases; only the case list must already match.
  if input.pending then
    waiting = waiting + 1
    return
  end
  io.stderr:write(name, "\n", message, "\n")
  failures = failures + 1
end

-- A workshop mod's source is not in the repository, so its wiring patch cannot be tested offline.
-- Such a failure mode is verified by patch-apply or the real-game E2E run instead.
function spec.manual(name, how)
  assert(input.manual, "spec.manual is only for wiring tasks of workshop mods")
  assert(how == "patch-apply" or how == "e2e", "spec.manual needs \"patch-apply\" or \"e2e\"")
  claim(name)
  manual[#manual + 1] = how
end

local source = makeGame(input.adapter, sdk, {}).env
local run = assert(loadfile(input.path, "t", source))()
assert(type(run) == "function", "spec must return a function accepting spec")
run(spec)
for _, name in ipairs(input.cases) do
  if expected[name] then
    io.stderr:write("Missing specification: ", name, "\n")
    failures = failures + 1
  end
end
if failures > 0 then os.exit(1) end
local automatic = #input.cases - #manual
local parts = {}
if input.pending and automatic > 0 then
  parts[1] = "pending task, " .. waiting .. " of " .. automatic .. " cases fail until it is implemented"
elseif automatic > 0 or #manual == 0 then
  parts[1] = automatic .. " cases passed"
end
if #manual > 0 then parts[#parts + 1] = #manual .. " verified by " .. table.concat(manual, "/") end
print(input.label .. ": " .. table.concat(parts, ", "))
