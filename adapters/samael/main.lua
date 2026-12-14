---@type IsaacCS
local cs = include("isaaccs_sdk")
local compat = RegisterMod("Samael Compat", 1)
cs.Declare(compat, "1.0.0")

-- 声明序号取决于加载顺序。待实现的功能返回 false，不影响后面的功能。
local features = {
  include("features.host_only"),
  include("features.charge_bar"),
  include("features.scythe_visuals"),
  include("features.memento_mori"),
  include("features.familiar_visuals"),
  include("features.reaper_hud"),
  include("features.death_scenes"),
  include("features.grave_revive"),
  include("features.screen_overlays"),
  include("features.fading_sprites"),
  include("features.bargaining_deals"),
  include("features.pause_marks"),
}

cs.WhenModLoaded("Samael", function(mod)
  local hooks = mod.IsaacCSHooks
  if not hooks then return end

  local ready = {}
  for _, bind in ipairs(features) do
    if bind then ready[#ready + 1] = bind end
  end
  if #ready == 0 then return end

  cs.Declare(mod, "1.0.0")
  -- 暂停便签的转调回调需要注册在已声明的兼容 Mod 上。
  for _, bind in ipairs(ready) do bind(cs, mod, hooks, compat) end
end)
