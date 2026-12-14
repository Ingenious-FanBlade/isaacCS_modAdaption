return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  spec.case("客机看不到结局过场的白屏和结局动画", function()
    local h, c = t.load("host"), t.load("client")
    local key = "SamaelEndingScreen"
    for _, ending in ipairs({ false, true }) do
      h.mod[key] = { WhiteOut = not ending, Ending = ending }
      t.sync(h, c, key)
      spec.equal(c.mod[key].WhiteOut, not ending)
      spec.equal(c.mod[key].Ending, ending)
    end
  end)

  spec.case("客机看不到 XIII 逆位的闪白或 Fragment 的淡入", function()
    local h, c = t.load("host"), t.load("client")
    local key = "SamaelFlashSeq"
    h.mod[key] = { Xiii = 1, Fragment = 3 }
    t.sync(h, c, key)
    spec.equal(c.mod[key].Xiii, 1)
    spec.equal(c.mod[key].Fragment, 3)
  end)

  spec.case("客机看不到解锁成就弹窗，或弹窗贴图与 Host 不同", function()
    local h, c = t.load("host"), t.load("client")
    local key = "SamaelUnlockPopup"
    h.mod[key] = { Seq = 7, Gfx = "gfx/ui/test_ending.png" }
    t.sync(h, c, key)
    spec.equal(c.mod[key].Seq, 7)
    spec.equal(c.mod[key].Gfx, h.mod[key].Gfx)
  end)

  spec.case("同一次演出在客机上重复播放", function()
    -- 本地绘制按序号去重，重发完整基线时不得再递增。
    local h, c = t.load("host"), t.load("client")
    h.mod.SamaelFlashSeq = { Xiii = 5, Fragment = 8 }
    h.mod.SamaelUnlockPopup = { Seq = 2, Gfx = "popup.png" }
    for _ = 1, 2 do
      t.sync(h, c, "SamaelFlashSeq")
      t.sync(h, c, "SamaelUnlockPopup")
      spec.equal(c.mod.SamaelFlashSeq.Xiii, 5)
      spec.equal(c.mod.SamaelFlashSeq.Fragment, 8)
      spec.equal(c.mod.SamaelUnlockPopup.Seq, 2)
    end
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
