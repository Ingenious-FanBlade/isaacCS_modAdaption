---@type IsaacCS
local cs = include("isaaccs_sdk")
local compat = RegisterMod("Phase 1 Player Card Compat", 1)
cs.Declare(compat, "1.0.0")

local bind = include("features.local_card")
cs.WhenModLoaded("Phase 1 Player Card", function(mod)
  local hooks = mod.IsaacCSHooks
  if not bind or not hooks then return end
  cs.Declare(mod, "1.0.0")
  bind(cs, mod, hooks)
end)
