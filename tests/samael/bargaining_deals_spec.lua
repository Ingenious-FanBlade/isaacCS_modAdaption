return function(spec)
  local t = spec.game():load("tests/samael/support.lua")(spec)

  local function display()
    local e = t.load("client")
    local deal = e.mod.ENTITIES.BARGAINING_DEAL
    -- 普通交易和独立交易共用类型、变体，子类型分别为 0 和 2。
    return e.field(deal.ID, "bargainingDealDisplay", deal.Var)
  end

  spec.case("客机上交易实体没有价格和奖励图标", function()
    local data = {
      Offer = { Name = "ITEM", Anm2 = "example.anm2", Overlay = "Idle", Type = 5,
        Variant = 100, SubType = 17, Hidden = false, Quantity = 2 },
      Cost = { Name = "COINS", Type = 1, Quantity = 7 },
    }
    local actual = t.copy(display(), data)
    for section, values in pairs(data) do
      for k, v in pairs(values) do spec.equal(actual[section][k], v) end
    end
  end)

  spec.case("客机上交易数量错误，或故障道具的价格降为零时仍显示原价", function()
    local kind = display()
    for _, price in ipairs({ 5, 0 }) do
      local actual = t.copy(kind, { Offer = { Quantity = 3 }, Cost = { Quantity = price } })
      spec.equal(actual.Offer.Quantity, 3)
      spec.equal(actual.Cost.Quantity, price)
    end
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", t.offline)
end
