return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  spec.case("客机在绘制回调里执行加载警告、镰刀传送隐藏、传送门同步或死亡演出的副作用", function()
    spec.equal(t.load("client").hooks.runsGameplay(), false)
  end)

  spec.case("Host 上这些逻辑不再运行", function()
    spec.equal(t.load("host").hooks.runsGameplay(), true)
  end)

  spec.case("Host 打开 DSS 菜单时冻住了远端玩家", function()
    local h = t.load("host")
    spec.equal(h.hooks.isLocalPlayer(h.client), false)
  end)

  spec.case("Host 打开 DSS 菜单时没有冻住自己的身体", function()
    local h = t.load("host")
    h.secondBody = t.entity(1)
    spec.equal(h.hooks.isLocalPlayer(h.host), true)
    spec.equal(h.hooks.isLocalPlayer(h.secondBody), true)
  end)

  spec.case("加载后切换联机身份时仍按旧身份执行绘制副作用", function()
    local e = t.load("host")
    e.side = "client"
    spec.equal(e.hooks.runsGameplay(), false)
    e.side = "host"
    spec.equal(e.hooks.runsGameplay(), true)
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
