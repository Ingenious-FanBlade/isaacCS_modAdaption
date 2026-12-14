-- 创意工坊 Mod 的源码不在仓库里，CI 拿不到原 Mod，接线补丁由 patch-apply 和实机 E2E 验证。
return function(spec)
  spec.manual("补丁不能应用到锁定的源码", "patch-apply")
  spec.manual("打完补丁后单机的加载警告、镰刀传送隐藏、Fragment 传送门或假死演出与原版不同", "e2e")
  spec.manual("打完补丁后单机投掷镰刀、Ludo 镰刀的刀刃或 Sigil of Lilith 宝宝的服装与原版不同", "e2e")
  spec.manual("打完补丁后单机该压制的声音重新出现，或别的声音被误压", "e2e")
  spec.manual("打完补丁后单机或本地多人打开 DSS 菜单时没有冻结全部玩家", "e2e")
  spec.manual("打完补丁后单机暂停界面的 Ending 便签、主动道具 HUD 的暂停变暗或存档里的自定义完成标记与原版不同", "e2e")
end
