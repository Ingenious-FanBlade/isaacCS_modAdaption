return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  local function exchange(data)
    local h, c = t.load("host"), t.load("client")
    local src = h.entityState("SamaelFakeDeath", 1)
    local dest = c.entityState("SamaelFakeDeath", 1)
    h.host.data = data
    c.host.data.fakeDeathLastRender = 75
    local function send()
      dest.set(c.host, t.copy(src.type, src.get(h.host)))
      spec.equal(c.host.data.fakeDeathLastRender, 75)
      return c.host.data
    end
    return send
  end

  spec.case("客机上假死的 Samael 没有倒地尸体动画，或假死结束后仍不可见", function()
    local data = { fakeDeathPillActive = true, fakeDeathPillTime = 8, fakeDeathPillLastFrame = 20,
      fakeDeathAnimOriginalColor = { R = 0.4 }, fakeDeathAnimOriginalScale = { X = 1, Y = 2 },
      fakeDeathScaleMult = { X = 0.5, Y = 0.8 } }
    local send = exchange(data)
    local actual = send()
    spec.equal(actual.fakeDeathPillActive, true)
    spec.equal(actual.fakeDeathPillTime, 8)
    spec.equal(actual.fakeDeathPillLastFrame, 20)
    spec.equal(actual.fakeDeathAnimOriginalColor.R, 0.4)
    spec.equal(actual.fakeDeathAnimOriginalScale.Y, 2)
    spec.equal(actual.fakeDeathScaleMult.X, 0.5)
    data.fakeDeathPillActive, data.fakeDeathPillTime, data.fakeDeathScaleMult = false, nil, nil
    actual = send()
    assert(not actual.fakeDeathPillActive)
    spec.equal(actual.fakeDeathPillTime, nil)
    spec.equal(actual.fakeDeathScaleMult, nil)
  end)

  spec.case("客机上服用马丸假死时看不到日记屏", function()
    local send = exchange({ fakeDeathPillActive = true, fakeDeathUltra = true,
      fakeDeathPillTime = 38, fakeDeathPillLastFrame = 20 })
    local actual = send()
    spec.equal(actual.fakeDeathUltra, true)
    spec.equal(math.floor(actual.fakeDeathPillTime * 0.5), actual.fakeDeathPillLastFrame - 1)
  end)

  spec.case("客机上角色专属的假死动画退回默认动画", function()
    local e = t.load("client")
    e.fire("CLIENT_SCENE_STARTED")
    assert(e.overrides > 0)
  end)

  spec.case("客机击杀以撒或羔羊时听不到 Samael 的 Cut 音效", function()
    local e = t.load("client")
    for _, kind in ipairs({ 102, 273 }) do
      spec.equal(e.field(kind, "samael"), "player")
    end
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
