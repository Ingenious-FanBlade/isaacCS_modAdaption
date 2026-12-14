return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)
  local function decimal(kind)
    return kind == "number" or kind == "float"
  end

  spec.case("客机上 Samael 头顶的镰刀蓄力条不显示或停在 0", function()
    local field = t.load("client").field
    local charge = field(1, "samaelScytheCharge")
    assert(charge == "int" or decimal(charge))
    assert(decimal(field(1, "samaelScytheMaxCharge")))
  end)

  spec.case("带 Neptunus 时客机的海王星蓄力条与 Host 不一致", function()
    assert(decimal(t.load("client").field(1, "neptunusCharge")))
  end)

  spec.case("蓄力的小数部分在客机上被截断", function()
    local field = t.load("host").field
    assert(decimal(field(1, "samaelScytheMaxCharge")))
    assert(decimal(field(1, "neptunusCharge")))
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
