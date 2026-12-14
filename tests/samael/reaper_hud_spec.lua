return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  spec.case("客机的死神挑战 HUD 停在 0，不随 Host 救下和失去的灵魂数变化", function()
    local h, c = t.load("host"), t.load("client")
    local run = h.mod:GetAllRunData()
    c.mod:GetAllRunData().other = 6
    for _, count in ipairs({ 1, 4 }) do
      run.lostSoulsSaved, run.lostSoulsKilled = count, count + 2
      t.sync(h, c, "SamaelReaperRun")
      local actual = c.mod:GetAllRunData()
      spec.equal(actual.lostSoulsSaved, count)
      spec.equal(actual.lostSoulsKilled, count + 2)
      spec.equal(actual.other, 6)
    end
  end)

  spec.case("客机首个房间显示的最好记录与 Host 存档不同", function()
    local h, c = t.load("host"), t.load("client")
    local record = h.mod:GetPersistentData("REAPER_CHALLENGE")
    record.mostSoulsSaved, record.leastSoulsKilled = 24, 0
    t.sync(h, c, "SamaelReaperRecord")
    local actual = c.mod:GetPersistentData("REAPER_CHALLENGE")
    spec.equal(actual.mostSoulsSaved, 24)
    spec.equal(actual.leastSoulsKilled, 0)
  end)

  spec.case("Host 还没有最好记录时客机显示 0 而不是 N/A", function()
    local h, c = t.load("host"), t.load("client")
    local old = c.mod:GetPersistentData("REAPER_CHALLENGE")
    old.mostSoulsSaved, old.leastSoulsKilled = 10, 2
    t.sync(h, c, "SamaelReaperRecord")
    local actual = c.mod:GetPersistentData("REAPER_CHALLENGE")
    spec.equal(actual.mostSoulsSaved, nil)
    spec.equal(actual.leastSoulsKilled, nil)
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
