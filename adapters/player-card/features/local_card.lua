---@class PlayerCardHooks
---@field getPlayer fun(): EntityPlayer?
---@field getPlayerName fun(player: EntityPlayer): string

---@param cs IsaacCS
---@param mod table
---@param hooks PlayerCardHooks
return function(cs, mod, hooks)
  hooks.getPlayer = cs.GetLocalPlayer
  local original = hooks.getPlayerName
  hooks.getPlayerName = function(player)
    local name = original(player)
    -- Replica players can have a valid PlayerType before their instance name is set.
    if name == "" then
      local config = EntityConfig.GetPlayer(player:GetPlayerType())
      name = config and config:GetName() or name
    end
    if name:sub(1, 1) == "#" then
      local translated = Isaac.GetString("Players", name)
      if translated and translated ~= "" then return translated end
    end
    return name
  end
end
