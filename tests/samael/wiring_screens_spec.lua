-- 创意工坊 Mod 的源码不在仓库里，CI 拿不到原 Mod，接线补丁由 patch-apply 和实机 E2E 验证。
return function(spec)
  spec.manual("补丁不能应用到锁定的源码", "patch-apply")
  spec.manual("打完补丁后单机 Punishment of the Grave 的复活遮罩、光柱或白色闪光与原版不同", "e2e")
  spec.manual("打完补丁后单机服用 Thanatosis 马丸时日记屏、音乐或暂停与原版不同", "e2e")
  spec.manual("打完补丁后单机的结局过场、白屏或 HUD 隐藏与原版不同", "e2e")
  spec.manual("打完补丁后单机 XIII 逆位的闪白或进出 Fragment 时的淡入与原版不同", "e2e")
  spec.manual("打完补丁后单机解锁成就弹窗的贴图、音效或暂停与原版不同", "e2e")
  spec.manual("打完补丁后单机的渐隐精灵、余烬粒子或蜡烛音效与原版不同", "e2e")
end
