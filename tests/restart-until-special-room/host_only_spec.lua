-- 按 analysis/restart-until-special-room.yml 的钩子接口打桩：runsGameplay()
return function(spec)
  local REGISTER = "Restart Until Special Room"

  -- side 为 "host"、"client" 时桩出联机层；为 nil 时不桩，走 SDK 的单机实现
  local function load(side)
    local api
    if side then
      api = {
        api = 2, _isaaccs = { native = true },
        Declare = function() end,
        IsClient = function() return side == "client" end,
        GetLocalPlayer = function() return nil end,
        IsLocalPlayer = function() return false end,
      }
    end
    local game = spec.game({ api = api })
    local original = game.env.RegisterMod(REGISTER, 1)
    local hooks = { runsGameplay = function() return true end }  -- 补丁里的默认实现
    local before = hooks.runsGameplay
    original.IsaacCSHooks = hooks
    if api then
      function api.WhenModLoaded(name, bind)
        spec.equal(name, REGISTER)
        bind(original)
      end
    end
    game.env.include("main")
    return hooks, before
  end

  spec.case("客机在本机执行重开逻辑", function()
    local hooks = load("client")
    assert(not hooks.runsGameplay(), "客机上 runsGameplay() 应为假，onRender 才会跳过 mod:onUpdate()")
  end)

  spec.case("Host 上重开逻辑不再运行", function()
    local hooks = load("host")
    assert(hooks.runsGameplay(), "Host 上 runsGameplay() 应为真")
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", function()
    local hooks, before = load(nil)
    spec.equal(hooks.runsGameplay, before)
  end)
end
