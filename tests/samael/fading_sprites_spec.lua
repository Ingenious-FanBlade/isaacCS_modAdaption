return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)
  local key = "SamaelFadeEvents"

  spec.case("客机看不到死神雕像、Samael 消散等渐隐精灵", function()
    local h, c = t.load("host"), t.load("client")
    local event = { Seq = 5, Template = "Samael", Anm2 = "sample.anm2", Animation = "FakeDeath",
      Frame = 14, Position = { X = 11, Y = 12 }, Velocity = { X = 0, Y = -3.5 }, Delay = -80,
      SpritesheetReplacements = { [0] = "a.png", [3] = "b.png" } }
    h.mod[key] = { event }
    t.sync(h, c, key)
    local actual = c.mod[key][1]
    for _, name in ipairs({ "Seq", "Template", "Anm2", "Animation", "Frame", "Delay" }) do
      spec.equal(actual[name], event[name])
    end
    spec.equal(actual.Position.X, 11)
    spec.equal(actual.Velocity.Y, -3.5)
    spec.equal(actual.SpritesheetReplacements[0], "a.png")
    spec.equal(actual.SpritesheetReplacements[3], "b.png")
  end)

  spec.case("Host 连续触发多次渐隐时客机漏掉或截断事件", function()
    local h, c = t.load("host"), t.load("client")
    h.mod[key] = {}
    for i = 1, 8 do h.mod[key][i] = { Seq = 23 + i } end
    for _ = 1, 2 do
      t.sync(h, c, key)
      spec.equal(#c.mod[key], 8)
      for i = 1, 8 do spec.equal(c.mod[key][i].Seq, 23 + i) end
    end
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
