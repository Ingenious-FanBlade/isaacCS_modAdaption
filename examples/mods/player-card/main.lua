local mod = RegisterMod("Phase 1 Player Card", 1)

mod:AddCallback(ModCallbacks.MC_POST_RENDER, function()
  if Game():GetNumPlayers() == 0 then return end
  local player = Isaac.GetPlayer(0)
  Isaac.RenderText("Player: " .. player:GetName(), 28, 70, 1, 1, 1, 1)
end)
