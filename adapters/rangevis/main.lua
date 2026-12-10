---@type IsaacCS
local cs = include("isaaccs_sdk")
local compat = RegisterMod("Azazel's RangeVis Compat", 1)
cs.Declare(compat, "1.0.0")

local bind = include("features.aim_overlay")
cs.WhenModLoaded("Azazel's RangeVis", function(mod)
  local hooks = mod.IsaacCSHooks
  if not bind or not hooks then return end
  cs.Declare(mod, "1.0.0")
  bind(cs, mod, hooks)
end)
