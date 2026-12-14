return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  local function knife(owner, subtype)
    local k = t.entity(8)
    k.SubType, k.SpriteScale, k.SpriteOffset = subtype, { X = 2, Y = 2 }, { X = 0, Y = -10 }
    k.sprite = { FlipX = true, Scale = k.SpriteScale }
    function k:GetSprite() return self.sprite end
    if subtype == 619 then
      k.Parent, k.SpawnerEntity = t.entity(617), owner
    else
      k.Parent = owner
    end
    owner.data.samaelScytheType = "brimstone"
    owner.data.samaelScytheColor = { R = 0.7 }
    owner.data.samaelScytheShouldColorHandle = false
    return k
  end

  local function blade(e, k, key)
    e.fire("CLIENT_ENTITY_INSTALLED", k)
    spec.equal(#e.blades, 1)
    local call = e.blades[1]
    spec.equal(call.player, e.client)
    spec.equal(call.bladeOnly, true)
    spec.equal(k.data[key], call.sprite)
    spec.equal(call.sprite.Color, e.client.data.samaelScytheColor)
    spec.equal(call.sprite.FlipX, true)
    spec.equal(call.sprite.Scale, k.SpriteScale)
    return call.sprite
  end

  spec.case("客机按错误的款式或颜色重建刀刃", function()
    local e = t.load("client")
    assert(e.field(1, "samaelScytheType").string.max >= #"brimstone")
    spec.equal(e.field(1, "samaelScytheColor"), "color")
    spec.equal(e.field(1, "samaelScytheShouldColorHandle"), "bool")
    local k = knife(e.client, 618)
    spec.equal(blade(e, k, "samaelScytheKnifeBladeSprite").Offset, k.SpriteOffset)
  end)

  spec.case("客机把 Ludo 镰刀的刀刃装到错误的持有者上，或为普通刀和整柄着色的镰刀重复绘制刀刃", function()
    local e = t.load("client")
    blade(e, knife(e.client, 619), "samaelLudoBladeSprite")
    e.fire("CLIENT_ENTITY_INSTALLED", knife(e.client, 0))
    local tinted = knife(e.client, 618)
    e.client.data.samaelScytheShouldColorHandle = true
    e.fire("CLIENT_ENTITY_INSTALLED", tinted)
    spec.equal(#e.blades, 1)
    spec.equal(tinted.data.samaelScytheKnifeBladeSprite, nil)
  end)

  spec.case("Host 上投掷镰刀的刀刃被兼容 Mod 改动", function()
    local h = t.load("host")
    local k, original = knife(h.host, 618), {}
    k.data.samaelScytheKnifeBladeSprite = original
    h.game:fire("MC_POST_KNIFE_RENDER", k)
    spec.equal(#h.blades, 0)
    spec.equal(k.data.samaelScytheKnifeBladeSprite, original)
  end)

  spec.case("被镰刀抓取的拾取物在客机上闪烁或停在原地", function()
    local field = t.load("client").field
    spec.equal(field(5, "samaelPickupActualPos"), "vector")
    spec.equal(field(5, "samaelPickupCountDown"), "int")
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
