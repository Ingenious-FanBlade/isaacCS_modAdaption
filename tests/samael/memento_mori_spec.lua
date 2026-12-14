return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  spec.case("客机上 Memento Mori 口袋道具的灵魂数停在 0", function()
    spec.equal(t.load("client").field(1, "mementoMoriSouls"), "int")
  end)

  spec.case("装了 Fiend Folio 时客机上符印的表情图标与 Host 不同或不动", function()
    local e = t.load("client")
    local function sigil(key) return e.field(3, key, e.mod.ENTITIES.MEMENTO_MORI_SIGIL.Var) end
    spec.equal(sigil("EmojiGlassesEffect"), "int")
    local angle = sigil("emojiSigilShootAngle")
    assert(angle == "float" or angle == "number")
    spec.equal(sigil("emojiGunFlip"), "bool")
    spec.equal(sigil("emojiSigilNoFlip"), "bool")
    spec.equal(sigil("mementoMoriSigilEmojiMovement"), "vector")
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
