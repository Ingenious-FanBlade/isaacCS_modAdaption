return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  spec.case("客机在复活期间屏幕不变暗、不重绘玩家", function()
    local h, c = t.load("host"), t.load("client")
    local key = "SamaelPotgRevive"
    spec.equal(h.state(key).type, "int")
    for _, frame in ipairs({ 0, 32 }) do
      h.mod[key] = frame
      t.sync(h, c, key)
      spec.equal(c.mod[key], frame)
    end
  end)

  spec.case("客机看不到复活光柱", function()
    spec.equal(t.load("client").field(1, "potgReviveLight"), "entity")
  end)

  spec.case("复活结束后客机屏幕仍然变暗", function()
    local h, c = t.load("host"), t.load("client")
    c.mod.SamaelPotgRevive = 45
    t.sync(h, c, "SamaelPotgRevive")
    spec.equal(c.mod.SamaelPotgRevive, nil)
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
