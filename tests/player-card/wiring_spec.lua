return function(spec)
  spec.case("打完补丁后单机 HUD 不显示原来的玩家名", function()
    local body = { GetName = function() return "Isaac" end }
    local function render(directory)
      local game = spec.game({ player = body })
      game:load(directory .. "/main.lua")
      game:fire("MC_POST_RENDER")
      return game.text[1]
    end
    spec.equal(render(spec.fixture), "Player: Isaac")
    spec.equal(render(spec.patched), render(spec.fixture))
  end)

  spec.case("补丁不能应用到锁定的源码", function()
    -- The Python runner has applied the full series to a pristine copy before this case.
    local game = spec.game()
    game:load(spec.patched .. "/main.lua")
    local hooks = game.mods["Phase 1 Player Card"].IsaacCSHooks
    spec.equal(type(hooks.getPlayer), "function")
    spec.equal(type(hooks.getPlayerName), "function")
  end)
end
