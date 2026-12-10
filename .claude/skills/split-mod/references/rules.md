# 拆分规则

本文件是分类、接线点判定和拆分规则的唯一出处，设计文档只保留理由并引用这里。`tools/tasks.py` 能机械检查的规则在条目后注明。

## 第 0 步：分类

| 类别 | `classification` | 判定 | 处理 |
| --- | --- | --- | --- |
| 纯内容 Mod | `content` | 没有 `main.lua` | 不生成任务 |
| 可直接适配 | `direct` | 客机绘制需要的状态都能从公开位置访问（`mod.*`、`GetData()`、Mod 自己的全局表），不需要运行时接口 | 只生成功能任务，只分发兼容 Mod |
| 需要接线 | `wiring` | 需要运行时接口，或需要暴露 local 状态，见下表 | 先生成接线任务，功能任务依赖它 |
| 需上游配合 | `needs-upstream` | 所需改动超出接线范围（要改玩法逻辑本身），或作者明确反对分发补丁 | 任务加 `status: needs-upstream`，不派发 |

只要有一个接线点，整个 Mod 就是 `wiring`。`direct` 不能有接线点和接线任务，`wiring` 至少有一个接线点（`tasks.py` 检查）。是否标为 `needs-upstream` 由维护者决定：列出依据，不要自己定。

## 回调分级

`facts.json` 的 `callbacks[].tier` 是 IsaacCS 在客机上对这个回调的处理，以它为准：

| `tier` | 在客机上 | 包括 |
| --- | --- | --- |
| `display` | 在原生显示作用域执行 | 菜单类以外名字带 RENDER 的回调（实体、HUD、小地图、网格实体等的绘制），`MC_GET_SHADER_PARAMS`、`MC_PRE_GET_LIGHTING_ALPHA` |
| `hud` | 在本机 HUD 维护入口执行 | `MC_HUD_UPDATE`、`MC_POST_HUD_UPDATE`、`MC_POST_HISTORYHUD_RECOMPUTE` |
| `menu` | 随主菜单、角色选择、暂停界面执行 | 主菜单、角色选择、完成标记和暂停界面的绘制，`MC_MENU_INPUT_ACTION` |
| `audio` | 只对客机本地发出的声音执行 | `MC_PRE_SFX_PLAY`、`MC_POST_SFX_PLAY`、`MC_PRE_MUSIC_PLAY`、`MC_PRE_MUSIC_LAYER_TOGGLE`、`MC_PRE_MUSIC_PLAY_JINGLE` |
| `imgui` | 执行（REPENTOGON 直接调用，不经过联机层的回调放行） | `ImGui.AddCallback` 和 `ImGui.AddButton`、`AddCheckbox` 等元素的回调参数 |
| `host` | 不执行 | 其余回调，包括 Mod 自定义的字符串回调 ID |
| `unknown` | 回源码确定 | 回调 ID 在运行时才算出，如 `mod:AddCallback(entry.id, entry.fn)` |

大致规律：REPENTOGON 1.1.3 里名字带 RENDER 或 HUD 的回调都在客机执行，另外只有上表列出的 8 个例外（`MC_GET_SHADER_PARAMS`、`MC_PRE_GET_LIGHTING_ALPHA`、`MC_MENU_INPUT_ACTION` 和 5 个音频回调）；其余都只在 Host 执行。

## 第 1 步：接线点判定

“客机可达”指从 `tier` 为 `display`、`hud`、`menu`、`audio`、`imgui` 的回调的处理函数沿调用链能执行到的代码。读源码时按下表判定。判断看 API 的实际作用，REPENTOGON 新增的接口同样要看。

| 发现 | 怎么找 | 接线点类型 |
| --- | --- | --- |
| 客机可达代码中的玩法副作用 | 生成或移除实体、增减道具和消耗品、伤害、执行控制台指令、切换房间或楼层、存档、改道具池或网格，包括 REPENTOGON 的同类接口（如 `AddInnateCollectible`、`RemoveGridEntityImmediate`）；读后改状态的辅助函数同时被玩法回调调用也算 | 用 `IsClient()` 隔开，或抽成函数改为意图 |
| 客机可达代码写 Host 也写的状态 | 对 `mod.*`、`GetData()`、Mod 全局表或文件级 local 的赋值和 `table.insert` 等修改，且同一个键 Host 回调也写、要声明 | 同上。只在客机显示用的变量改写到未声明的本地变量 |
| 客机可达代码取固定玩家 | `Isaac.GetPlayer(0)`、`Isaac.GetPlayer()`、`Game():GetPlayer(0)`、`PlayerManager.GetPlayers()[1]` 等 | 换成钩子，兼容 Mod 绑定 `GetLocalPlayer()` / `IsLocalPlayer()` |
| Host 玩法回调中的原始键盘输入 | `Input.IsButtonPressed` / `IsButtonTriggered` / `GetButtonValue`，或参数为 `Keyboard.*`、固定控制器号的 `Input.IsAction*` | 换成钩子，兼容 Mod 用 `Keys` 加 `IsKeyPressed` / `IsKeyTriggered`。`Input.IsActionPressed(action, player.ControllerIndex)` 由联机层自动路由，不算 |
| 适配层访问不到的状态或显示初始化函数 | 客机读取的文件级 local（不在 mod 对象、`GetData()` 或全局表上），且 Host 回调会改写它 | 暴露：钩子返回或设置这份状态 |
| Mod 自建 Sprite 在玩法回调中推进 | Host 回调里对 `Sprite()` 创建的对象调 `Play`、`Update`、`SetFrame`、`LoadGraphics` 等 | 移到绘制回调。实体自带的 Sprite（`GetSprite()`）由原生同步，不算 |
| 玩法回调中修改配置表 | Host 回调里改道具配置的 `Weight`，或调 `AddCustomTag`、`SetAvailabilityCondition`、`AddCustomCacheTag` 等 | 记入 `known_limitations`，不接线 |
| 代码里出现自己的目录名或 `luamod` | 搜索锁定文件的 `directory`、`metadata.xml` 的 `<directory>` 和 `luamod` | 记入 `directory_references`。`_test` 副本里会出错，交给维护者判断 |

不需要接线的情况：

- `mod.*`、`GetData()`、Mod 自己的全局表里的状态，功能任务直接声明 `State` / `EntityData`。
- 客机只读、没有任何回调写入的键（常量表、加载期配置）不声明。
- 只影响显示的本机设置（MCM 显示选项等）各端用本地值，写进 `local_only`。

每个接线点写明钩子：`hook` 为 `名字(参数)`，`implementation` 写默认实现，默认实现必须等于原行为。钩子是接线任务与功能任务之间的接口：接线任务按它修改原 Mod，功能任务按它绑定，规格测试按它打桩，所以拆分时就定下来，之后改钩子要走 `/request-hook`。

钩子表由 001 号补丁创建：在 `main.lua` 的 `RegisterMod` 之后加 `local hooks = {}` 和 `mod.IsaacCSHooks = hooks`，并给 `metadata.xml` 的版本加 `+isaaccs.1` 后缀。之后的补丁逐处接线。功能文件在加载期就要用的钩子名写进分析表的 `offline_hooks`，`decl-check` 会为它们打桩。

## 分析表

格式见 `schemas/analysis.schema.json`，示例见 `analysis/room-tally.yml`（直接适配）和 `analysis/player-card.yml`（接线）。

| 字段 | 写法 |
| --- | --- |
| `classification` | 上面的四个值之一 |
| `register_name` | 与 `upstream/<mod>.lock` 一致。`RegisterMod` 的第一个参数不是字符串字面量时，列出表达式和你在源码里找到的取值依据，由维护者确认 |
| `callbacks` | 每种回调一行，写它做什么。只写与客机显示有关或会被接线的回调，纯玩法回调合并成一句 |
| `features` | 客机上可见的每样东西一条：`name`、负责的 `task`、`summary` |
| `render_reads` | 客机绘制需要的键。`mod` 对象上的状态写 `mod.<键>`，`GetData()` 里的写 `data.<键>`，这两种可被默认写回覆盖；Mod 全局表、文件级 local 和钩子返回的值用语义名（如 `player.name`），与任务的 `local_only` 或声明的 `reads` 对上 |
| `offline_hooks` | 功能文件加载期调用或替换的钩子名 |
| `wiring` | 接线点：`point`、`task`、`hook`、`implementation` |
| `known_limitations` | 已知限制，如玩法回调中改配置表 |
| `directory_references` | 目录名出现的位置和用途 |
| `notes` | 维护者需要知道的其他判断 |

`tasks.py` 检查：每个接线点归属一个同 Mod 的 `wiring` 任务，每个接线任务至少有一个接线点，`features[].task` 存在。

## 第 2 步：拆分

- **顺序**：骨架由维护者或其 agent 在拆分 PR 里完成，不派发；需要时接着是接线任务；最后是功能任务，功能任务 `depends_on` 它用到的接线任务。
- **按功能纵向拆**：一个任务对应客机上可见的一样东西，如一个 HUD 面板、一个跟班、一个 Boss 特效，包含它读取的全部声明和需要的意图。不按声明类型横向拆。
- **上限（初始值，阶段 4 按实际任务数据调整）**：声明不超过约 6 条（schema 硬性 6 条），意图不超过 2 个（`tasks.py` 检查），改动不超过约 300 行（task-gate 对 PR 硬性检查），人工 2–6 小时。
- **下限**：整个 Mod 需要声明的状态不超过约 5 条时，整个 Mod 只拆一个功能任务；过小的功能合并（`tasks.py` 对多于一个功能任务的小 Mod 警告）。
- **接线任务**：一个 Mod 的接线点通常合成一个接线任务，补丁按 `001-hooks`、`002-<接线点>` 依次编号；接线点多到超过约 300 行补丁时按功能拆成几个接线任务，后一个 `depends_on` 前一个，补丁编号接续。
- **独占文件**：每个任务的 `scope` 互不重叠（`tasks.py` 检查）。功能任务只能写 `adapters/<mod>/features/*.lua` 和 `adapters/<mod>/scenarios/*.lua`，接线任务只能写 `patches/<mod>/NNN-<name>.patch`。
- **可独立验收**：`acceptance.trigger` 写控制台指令，`expect` 写 Host 和客机上应看到什么。没有验收条件的任务不合格。
- **依赖显式**：写在 `depends_on` 里，不能成环（`tasks.py` 检查）。
- **大小**：`S` 约 2 小时以内，`M` 半天，`L` 一天。超过 `L` 就继续拆。

## 任务文件

格式见 `schemas/task.schema.json`，示例见 `tasks/room-tally/` 和 `tasks/player-card/`。

- `id` 为 `<mod>-<功能>`，文件名为 `tasks/<mod>/<id>.yml`。
- `declarations` 是分析阶段的预期，执行人可调整但要说明理由。`State` 的 `name` 默认覆盖 `mod.<name>`，`EntityData` 覆盖 `data.<name>`；数据放在别处、需要自己写 `get`/`set` 时，在 `reads` 填分析表里的键。`Intent` 写 `hook`。
- `local_only` 按“键 → 理由”写客机本地处理、不声明的绘制读取。
- `render_reads` 里的每个键都要被某个任务的声明或 `local_only` 覆盖，不能两者都有（`tasks.py` 检查，规则同 `decl-check`）。
- `failure_modes` 先写失败方式再写代码，每条对应规格测试里的一个用例，文字逐字一致。

## 骨架与维护者文件

拆分 PR 同时提交以下维护者文件，任务不能改它们：

- `upstream/<mod>.lock`：`upstream.py fetch --update-lock` 生成。
- `adapters/<mod>/metadata.xml`：`<name>IsaacCS <原 Mod 名></name>`、`<directory>isaaccs-<mod></directory>`、`<version>1.0.0</version>`。
- `adapters/<mod>/main.lua`：按下面的模板，功能文件按固定顺序 include，顺序决定声明序号。
- `adapters/<mod>/features/<feature>.lua`：每个功能任务一个占位文件，内容为一行注释加 `return false`。

```lua
---@type IsaacCS
local cs = include("isaaccs_sdk")
local compat = RegisterMod("<注册名> Compat", 1)
cs.Declare(compat, "1.0.0")

-- 固定顺序：外层声明按调用顺序编号
local features = {
  include("features.<feature_a>"),
  include("features.<feature_b>"),
}

cs.WhenModLoaded("<注册名>", function(mod)
  local hooks = mod.IsaacCSHooks              -- 接线 Mod：001 号补丁挂上的钩子表
  if not hooks then return end                -- 接线 Mod：补丁没打上时不声明
  local ready = {}
  for _, bind in ipairs(features) do
    if bind then ready[#ready + 1] = bind end -- 占位文件返回 false，不计入
  end
  if #ready == 0 then return end              -- 一个功能都没实现时不为原 Mod 声明
  cs.Declare(mod, "1.0.0")
  for _, bind in ipairs(ready) do bind(cs, mod, hooks) end
end)
```

直接适配的 Mod 把标注“接线 Mod”的两行换成 `local hooks = nil`，`bind` 收到的 `hooks` 为 `nil`。只有一个功能时可以照阶段 1 的示例写成单个 `bind`。
