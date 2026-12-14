-- 创意工坊 Mod 的源码不在仓库里，CI 拿不到原 Mod，接线补丁由 patch-apply 和实机 E2E 验证。
return function(spec)
  spec.manual("补丁不能应用到锁定的源码", "patch-apply")
  spec.manual("打完补丁后单机交易的价格、奖励图标或数量与原版不同", "e2e")
  spec.manual("打完补丁后单机生成交易时多生成了实体或多从道具池抽取了道具", "e2e")
end
