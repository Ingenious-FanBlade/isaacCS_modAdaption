return function(cs, mod, hooks)
  local original = hooks.getPlayer
  hooks.getPlayer = function()
    return cs.GetLocalPlayer() or original()
  end
end
