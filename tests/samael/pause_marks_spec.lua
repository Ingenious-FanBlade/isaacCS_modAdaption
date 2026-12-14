return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  spec.case("客机看不到 Host 存档里已获得的 Ending 标记", function()
    local h, c = t.load("host"), t.load("client")
    local key = "SamaelCustomMarkData"
    spec.equal(h.state(key).type.map.key, "int")
    h.mod[key] = {
      [42] = { Marks = { SAMAEL_ENDING = { Unlock = true, Hard = false } } },
      [77] = { Marks = { SAMAEL_ENDING = { Unlock = true, Hard = true } } },
    }
    t.sync(h, c, key)
    spec.equal(c.mod[key][42].Marks.SAMAEL_ENDING.Unlock, true)
    spec.equal(c.mod[key][42].Marks.SAMAEL_ENDING.Hard, false)
    spec.equal(c.mod[key][77].Marks.SAMAEL_ENDING.Hard, true)
  end)

  spec.case("客机暂停界面显示的是 Host 的角色而不是本机角色", function()
    local e = t.load("client")
    spec.equal(e.hooks.pauseScreenPlayer(), e.client)
    e.body = t.entity(1)
    spec.equal(e.hooks.pauseScreenPlayer(), e.body)
    local h = t.load("host")
    spec.equal(h.hooks.pauseScreenPlayer(), h.host)
  end)

  spec.case("客机的便签和主动道具 HUD 变暗按 Host 的按键推断暂停菜单", function()
    local e = t.load("client")
    for _, state in ipairs({ 1, 2, 1, 0 }) do
      e.pause = state
      spec.equal(e.hooks.pauseMenuState(), state)
    end
    local h = t.load("host")
    h.pause = 2
    spec.equal(h.hooks.pauseMenuState(), nil)
  end)

  spec.case("客机暂停时完成标记便签不出现", function()
    local e = t.load("client")
    local shader = "PauseScreenCompletionMarks"
    e.game:fire("MC_GET_SHADER_PARAMS", shader)
    spec.equal(#e.shaders, 1)
    spec.equal(e.shaders[1], shader)
    local h = t.load("host")
    h.game:fire("MC_GET_SHADER_PARAMS", shader)
    spec.equal(#h.shaders, 0)
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
