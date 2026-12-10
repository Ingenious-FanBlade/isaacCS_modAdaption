---@type IsaacCS
local cs = include("isaaccs_sdk")
local compat = RegisterMod("Restart Until Special Room Compat", 1)
cs.Declare(compat, "1.0.0")

local bind = include("features.host_only")
cs.WhenModLoaded("Restart Until Special Room", function(mod)
  local hooks = mod.IsaacCSHooks
  if not bind or not hooks then return end
  cs.Declare(mod, "1.0.0")
  bind(cs, mod, hooks)
end)
