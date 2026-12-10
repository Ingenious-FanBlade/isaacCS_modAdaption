-- 创意工坊 Mod 的源码不在仓库里，CI 拿不到原 Mod，接线补丁由 patch-apply 和实机 E2E 验证。
return function(spec)
  spec.manual("补丁不能应用到锁定的源码", "patch-apply")
  spec.manual("打完补丁后单机默认模式的瞄准线、蓄力显示或近战挥砍范围与原版不同", "e2e")
  spec.manual("打完补丁后单机牵引光束模式的瞄准激光与原版不同", "e2e")
end
