local mod = RegisterMod("Phase 1 Room Tally", 1)
mod.rooms = 0

mod:AddCallback(ModCallbacks.MC_POST_GAME_STARTED, function()
  mod.rooms = 0
end)
mod:AddCallback(ModCallbacks.MC_POST_NEW_ROOM, function()
  mod.rooms = mod.rooms + 1
end)
mod:AddCallback(ModCallbacks.MC_POST_RENDER, function()
  Isaac.RenderText("Rooms: " .. tostring(math.tointeger(mod.rooms) or 0), 28, 58, 1, 1, 1, 1)
end)
