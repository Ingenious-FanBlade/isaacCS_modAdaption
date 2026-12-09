return function(cs, mod, hooks)
  hooks.getPlayer = cs.GetLocalPlayer
  local original = hooks.getPlayerName
  hooks.getPlayerName = function(player)
    local name = original(player)
    if name ~= "" then return name end
    -- Replica players can have a valid PlayerType before their instance name is set.
    local config = EntityConfig.GetPlayer(player:GetPlayerType())
    return config and config:GetName() or name
  end
end
