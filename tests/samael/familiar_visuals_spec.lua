return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  local function link(key, field, kind)
    local h, c = t.load("host"), t.load("client")
    local variant = kind == 3 and 903 or nil
    local src, dest = h.entityState(key, kind, variant), c.entityState(key, kind, variant)
    spec.equal(src.type, "entity")
    local a, b = t.entity(kind, variant), t.entity(kind, variant)
    local first, other = t.entity(3, 903), t.entity(3, 903)
    a.data[field] = h.game.env.EntityPtr(first)
    spec.equal(src.get(a), first)
    -- 成员号在客机解析为另一实体实例。
    dest.set(b, other)
    spec.equal(b.data[field].Ref, other)
    a.data[field] = nil
    spec.equal(src.get(a), nil)
    dest.set(b, nil)
    spec.equal(b.data[field], nil)
  end

  spec.case("客机上玩家与 Thanatos 棺材之间的锁链不显示", function()
    link("SamaelPlayerCoffin", "thanatosCoffin", 1)
  end)

  spec.case("客机上棺材之间的锁链不显示或连错了棺材", function()
    link("SamaelCoffinChild", "thanatosCoffin", 3)
    link("SamaelCoffinParent", "thanatosParent", 3)
  end)

  spec.case("客机上 Sigil of Lilith 宝宝没有戴对应角色的服装", function()
    local h, c = t.load("host"), t.load("client")
    local src = h.entityState("SamaelLilithBaby", 3, 228)
    local dest = c.entityState("SamaelLilithBaby", 3, 228)
    local a, b = t.entity(3, 228), t.entity(3, 228)
    h.babies.APOLLYON, c.babies.APOLLYON = { Name = "APOLLYON" }, { Name = "APOLLYON" }
    a.data.sigilOfLilithBaby = 4
    a.data.sigilOfLilithBabyInfo = h.babies.APOLLYON
    dest.set(b, t.copy(src.type, src.get(a)))
    assert(b.data.sigilOfLilithBaby)
    spec.equal(b.data.sigilOfLilithBabyInfo, c.babies.APOLLYON)
    a.data = {}
    dest.set(b, t.copy(src.type, src.get(a)))
    assert(not b.data.sigilOfLilithBaby)
    spec.equal(b.data.sigilOfLilithBabyInfo, nil)
  end)

  spec.case("客机上遗忘之魂的锁链连错玩家或在跟班移除后残留", function()
    local e = t.load("client")
    local soul = t.entity(3, e.mod.ENTITIES.FORGOTTEN_SOUL.Var)
    soul.Player, soul.InitSeed = e.client, 731
    e.fire("CLIENT_ENTITY_INSTALLED", soul)
    spec.equal(e.client.data.samaelRotfData[731], soul)
    spec.equal((e.host.data.samaelRotfData or {})[731], nil)
    e.fire("CLIENT_ENTITY_REMOVED", soul)
    spec.equal((e.client.data.samaelRotfData or {})[731], nil)
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
