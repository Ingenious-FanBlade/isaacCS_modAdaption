---@type IsaacCS
local cs = include("isaaccs_sdk")
local compat = RegisterMod("Phase 1 Room Tally Compat", 1)
cs.Declare(compat, "1.0.0")

local bind = include("features.room_count")
cs.WhenModLoaded("Phase 1 Room Tally", function(mod)
  if not bind then return end
  cs.Declare(mod, "1.0.0")
  bind(cs, mod)
end)
