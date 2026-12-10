-- 创意工坊 Mod 的源码不在仓库里，CI 拿不到原 Mod，接线补丁由 patch-apply 和实机 E2E 验证。
return function(spec)
  spec.manual("补丁不能应用到锁定的源码", "patch-apply")
  spec.manual("打完补丁后单机 Ctrl+R 不再重开到想要的特殊房间", "e2e")
  spec.manual("打完补丁后单机 R 菜单不能打开或改不了设置", "e2e")
end
