return function(spec)
  local function player(name, kind)
    return { GetName = function() return name end, GetPlayerType = function() return kind end }
  end

  local function render(localBody, connect, configName, translatedName)
    local game = spec.game({ player = player("Isaac", 0) })
    game:load(spec.patched .. "/main.lua")
    local mod = game.mods["Phase 1 Player Card"]
    game.playerConfig = { [8] = { GetName = function() return configName end } }
    game.translations = { ["#AZAZEL"] = translatedName }
    if connect then
      game.env.IsaacCS = {
        api = 2, _isaaccs = { native = true }, Declare = function() end,
        WhenModLoaded = function(name, bind)
          spec.equal(name, mod.Name)
          bind(mod)
        end,
        GetLocalPlayer = function() return localBody end,
      }
    end
    game.env.include("main")
    game:fire("MC_POST_RENDER")
    return game.text[1]
  end

  spec.case("客机 HUD 显示房主角色名", function()
    spec.equal(render(player("Azazel", 8), true), "Player: Azazel")
  end)

  spec.case("客机本地身体存在但实例名称为空，HUD 只显示 Player 标签", function()
    spec.equal(render(player("", 8), true, "#AZAZEL", "Azazel"), "Player: Azazel")
  end)

  spec.case("单机 HUD 不显示角色名", function()
    spec.equal(render(nil, false), "Player: Isaac")
  end)
end
