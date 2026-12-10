# 拆分审阅指南

一份拆分是一个 Mod 的适配计划，由 `/split-mod` 产出，经维护者审阅后合并。本指南说明拆分里每类文件怎么读、审阅时问什么。判定标准以 [`.claude/skills/split-mod/references/rules.md`](../.claude/skills/split-mod/references/rules.md) 为准，设计理由见[设计文档](design.md)的“任务拆分”一节。

## 一份拆分包含什么

一份拆分由五类文件组成，审阅时按下表从上到下读。分析表是核心：分类、接线点和要同步的状态都写在里面，其余文件都从它推出。

| 顺序 | 文件 | 位置 | 回答的问题 |
| --- | --- | --- | --- |
| 1 | 锁定文件 | `upstream/<mod>.lock` | 拆的是原 Mod 的哪个版本 |
| 2 | 分析表 | `analysis/<mod>.yml` | 客机上看到什么、要改原 Mod 哪里、哪些状态要同步 |
| 3 | 任务文件 | `tasks/<mod>/<id>.yml` | 每个可认领的任务做什么、能改哪些文件、怎么验收 |
| 4 | 规格测试 | `tests/<mod>/<名称>_spec.lua` | 每条失败方式怎样自动检查 |
| 5 | 骨架 | `adapters/<mod>/` | 兼容 Mod 怎样找到原 Mod 并挂上功能 |

- 补丁 `patches/<mod>/` 不在拆分 PR 里，由接线任务实现时产出。原 Mod 源码只在本地 `.upstream/<mod>/`，不进仓库。
- 仓库里有四个示例可以对照：`room-tally`（直接适配）、`player-card`（接线），以及创意工坊的 `restart-until-special-room` 和 `rangevis`（都需要接线）。下文用后两个举例。

## 文件之间的关系

接线点推出接线任务，功能和绘制读取的键推出功能任务，两类任务的每条失败方式各对应规格测试里的一个用例。

```mermaid
flowchart TB
  lock["<b>锁定文件</b><br/>upstream/*.lock<br/>原 Mod 的版本和注册名"]
  analysis["<b>分析表</b><br/>analysis/*.yml<br/>分类、功能、接线点、绘制读取的键"]
  wiring["<b>接线任务</b><br/>tasks/*/*-wiring.yml<br/>把接线点和钩子写进补丁"]
  spec["<b>规格测试</b><br/>tests/*/*_spec.lua<br/>每条失败方式一个用例"]
  feature["<b>功能任务</b><br/>tasks/*/*.yml<br/>用声明或 local_only 负责读取的键"]
  patch["<b>补丁</b><br/>patches/*/*.patch<br/>给原 Mod 挂上钩子表"]
  main["<b>骨架</b><br/>adapters/*/main.lua<br/>按注册名找到原 Mod<br/>取钩子表，挂上功能文件"]
  file["<b>功能文件</b><br/>adapters/*/features/*.lua<br/>拆分时是占位，实现时替换"]

  lock --> analysis
  analysis -->|接线点| wiring
  analysis -->|功能、绘制读取的键| feature
  wiring --> spec
  feature --> spec
  wiring -.->|实现时产出| patch
  feature -.->|实现时替换| file
  patch --> main
  main --> file

  classDef core fill:#e3effc,stroke:#1f6feb,stroke-width:2px,color:#000000
  classDef later stroke-dasharray:4 4
  class analysis core
  class patch later
```

补丁在拆分 PR 里还不存在，由接线任务实现时产出；功能文件在拆分 PR 里只是占位，由功能任务替换。骨架靠锁定文件里的注册名找到原 Mod。

## 锁定文件 `upstream/<mod>.lock`

锁定文件记下拆分依据的是原 Mod 的哪个版本。补丁、规格测试和验收都以这个版本为准，原 Mod 更新后要另开同步任务。

| 字段 | 含义 | 审阅时核对 |
| --- | --- | --- |
| `workshop_id`、`version`、`time_updated` | 创意工坊上的条目和版本 | 是否是当前想适配的版本 |
| `directory` | 创意工坊下载后的目录名 | 分析表的 `directory_references` 是否查过它 |
| `register_name` | 原 Mod 调用 `RegisterMod` 时用的名字，兼容 Mod 靠它找到原 Mod | 与源码一致；不是字符串字面量时，分析表的 `notes` 要写明取值依据 |

例：restart-until-special-room 锁定在创意工坊 2917382429 的 1.11 版，注册名是 `Restart Until Special Room`。

## 分析表 `analysis/<mod>.yml`

分析表是 agent 读源码后写下的判断，审阅的大部分时间应花在这里：分类错了，后面的任务都要重拆。

| 字段 | 含义 | restart-until-special-room 里的值 |
| --- | --- | --- |
| `classification` | `direct` 不改原 Mod；`wiring` 要给原 Mod 打补丁；`needs-upstream` 要原作者配合、暂不派发；`content` 是纯内容 Mod | `wiring` |
| `register_name` | 同锁定文件 | `Restart Until Special Room` |
| `callbacks` | 用大白话说明每个回调做什么，重点写与客机显示有关或要接线的回调 | `MC_POST_RENDER` 先调用 `mod:onUpdate()`（含重开逻辑），再画配置菜单 |
| `features` | 客机上能看到的每一样东西，以及它归哪个功能任务 | “重开与配置菜单只在 Host 运行” |
| `render_reads` | 客机绘制要读的状态键；每个键要么同步（任务的 `declarations`），要么各端用本机的值（`local_only`） | `[mod.showMenu]` |
| `wiring` | 接线点：`point` 原 Mod 要改的地方，`task` 归属的接线任务，`hook` 钩子名和参数，`implementation` 默认实现 | `runsGameplay()`，默认返回真 |
| `offline_hooks` | 功能文件在加载期就要用的钩子，离线检查会给它们打桩 | `[runsGameplay]` |
| `known_limitations` | 做不到或与原版不一致的地方 | 只有 Host 能重开和打开菜单 |
| `directory_references` | 代码里用到自己目录名的地方；测试副本的目录带 `_test` 后缀，这类代码会出错 | 无 |
| `notes` | 判断依据，写给维护者，引用源码位置（如 `main.lua:281`） | 为什么归为接线、为什么客机只剩 `mod.showMenu` |

### 钩子是怎么回事

补丁不把联机逻辑写进原 Mod，只在关键位置插一个“问钩子”的调用。钩子的默认实现等于原来的行为，所以只打补丁、不装联机层时，Mod 和原版完全一样；联机逻辑放在兼容 Mod 里，由它替换钩子。

例：restart-until-special-room 的补丁把“绘制时调用 `mod:onUpdate()`”改成“`runsGameplay()` 为真时才调用”，兼容 Mod 把钩子绑成“不是客机才为真”。这样客机不再在绘制回调里执行重开指令。

钩子是接线任务和功能任务之间的接口：接线任务按它改原 Mod，功能任务按它绑定，规格测试按它打桩，所以在拆分时就要定下来。

## 任务文件 `tasks/<mod>/<id>.yml`

每个任务文件会生成一个可认领的 issue。一个 Mod 通常有一个接线任务和一到几个功能任务。格式见 [`schemas/task.schema.json`](../schemas/task.schema.json)。

| 字段 | 含义 |
| --- | --- |
| `kind` | `wiring` 写补丁；`feature` 写兼容 Mod 的功能文件 |
| `scope` | 任务能改的全部文件，门禁按它检查 PR。接线任务只能改 `patches/<mod>/NNN-*.patch`，功能任务只能改 `features/<功能>.lua` 和 `scenarios/<功能>.lua` |
| `depends_on` | 前置任务。功能任务用接线任务提供的钩子，所以依赖它 |
| `declarations` | 要同步给客机的东西，是拆分时的预期，实现时可以调整但要说明理由 |
| `local_only` | 客机绘制要读、但不同步的键，以及不同步的理由 |
| `failure_modes` | 任务做错时会出现的现象。每条对应规格测试里一个同名用例，文字逐字一致 |
| `acceptance` | 实机验收：`trigger` 是控制台指令或操作，`expect` 是 Host 和客机上应看到的结果 |
| `size` | `S` 约 2 小时，`M` 约半天，`L` 约一天 |

### 声明的几种类型

| 类型 | 同步的是什么 |
| --- | --- |
| `State` | mod 对象上的状态，整局一份（`scope: global`）或每个参与者一份（`scope: player`） |
| `EntityData` | 实体 `GetData()` 里的键 |
| `EntityState` | 和实体绑定、自己写读写函数的状态 |
| `Intent` | 客机请求、由 Host 执行的操作；`hook` 写对应的钩子 |
| `Keys` | 需要随输入上传给 Host 的自定义键盘按键 |

### 例：rangevis 的功能任务

- `{ kind: State, name: swing, reads: melee.swing }`：近战缩放存在原 Mod 的文件级 local 里，只能经接线暴露的 `swingTables()` 钩子取得，所以要自己写读写函数。`reads` 说明它负责分析表里的哪个键。
- `{ kind: EntityData, name: isRvBeam }`：激光实体 `GetData()` 里的标记，用默认方式同步。
- `local_only: mod.shootTime`：蓄力计时由各端按本机身体推进，只影响本机显示，不同步。

好的失败方式描述一个能观察到的错误现象，如“客机的蓄力显示跟随房主的身体而不是本机身体”，而不是“没有实现某函数”。

## 规格测试 `tests/<mod>/<名称>_spec.lua`

规格测试把失败方式翻译成能自动运行的检查。它在拆分时写好，实现者只能读不能改，所以代表任务要求，而不是实现者自己的理解。写法见 [`references/spec-guide.md`](../.claude/skills/split-mod/references/spec-guide.md)。

- **一一对应**：每条失败方式对应一个 `spec.case("同一句话", function() ... end)`，名字逐字一致，`static` 会检查。
- **打桩**：创意工坊 Mod 的源码不进仓库，测试加载不了原 Mod，只能按分析表定下的钩子接口模拟钩子表和 mod 对象，测的是功能文件本身。仓库内的原创样例可以用 `spec.fixture`、`spec.patched` 加载真实的原 Mod。
- **离线测不了的用例**：创意工坊 Mod 的接线任务改的是补丁，用 `spec.manual("失败方式", "patch-apply")` 或 `"e2e"` 标明由补丁检查或实机测试负责。
- **待实现状态**：任务还没实现时，`static` 输出 `pending task, N of M cases fail until it is implemented`，用例失败不算错误。大部分用例应当在这时失败；在占位状态下就通过的用例只能防回归，如“单机时兼容 Mod 没有改动钩子”。

### 例：restart-until-special-room 的 `host_only_spec.lua`

测试用 `load("client")`、`load("host")`、`load(nil)` 分别模拟客机、Host 和不装联机层的单机，加载兼容 Mod 后检查钩子。

| 用例 | 占位状态 | 作用 |
| --- | --- | --- |
| 客机在本机执行重开逻辑 | 失败 | 检查任务本身：客机上 `runsGameplay()` 应为假 |
| Host 上重开逻辑不再运行 | 通过 | 防写错，如把钩子绑成 `IsClient()` |
| 单机时兼容 Mod 改动了原 Mod 的钩子 | 通过 | 防单机时乱改钩子 |

这个任务只有一件事要做，所以 3 条里只有 1 条在占位时失败是正常的。

## 骨架 `adapters/<mod>/`

骨架就是兼容 Mod 本身，由维护者在拆分 PR 里一起提交，任务不能改它。模板见 `rules.md` 的“骨架与维护者文件”。

- `metadata.xml`：兼容 Mod 的名字 `IsaacCS <原名>` 和目录 `isaaccs-<mod>`。
- `features/<功能>.lua`：每个功能任务一个，拆分时只是占位（一行注释加 `return false`），由功能任务换成 `return function(cs, mod, hooks) … end`，在里面写声明、替换钩子。
- `main.lua`：按以下顺序把功能挂到原 Mod 上。

1. 注册兼容 Mod，并声明自己。
2. 用 `cs.WhenModLoaded("<注册名>", …)` 等原 Mod 加载完。注册名必须与锁定文件一致，否则找不到原 Mod。
3. 取出 001 号补丁挂在原 Mod 上的钩子表 `mod.IsaacCSHooks`。补丁没打上、或功能文件还是占位时直接返回，不为原 Mod 声明任何东西。
4. 都齐了才为原 Mod 声明，并调用每个功能文件 `bind(cs, mod, hooks)`。

直接适配的 Mod 没有钩子表，`hooks` 为 `nil`。只有一个功能时 `main.lua` 可以写成单个 `bind`，如 restart-until-special-room。

## 审阅清单

拆分有两次把关：第 1–3 项在 agent 写完分析表、停下等确认时问，第 4–7 项在拆分 PR 里问。

1. **分类**：真的需要改原 Mod 吗？`notes` 里的依据是否指向具体的源码位置？是否该标 `needs-upstream`？
2. **接线点**：每个钩子的默认实现是否等于原行为？接线是否只改了必要的地方，逻辑是否留在兼容 Mod 里？
3. **客机看到的东西**：`features` 是否覆盖了客机上能看到的所有东西？`render_reads` 的每个键选“同步”还是“本机”，理由是否说得通？ImGui 界面和 `if REPENTOGON` 分支是否看过？
4. **任务划分**：`scope` 是否互不重叠，依赖是否正确，单个任务的声明数、改动量和工时是否合理？小 Mod 是否没有拆碎？
5. **失败方式**：每条是否描述一个能观察到的错误现象？对应的用例是否真的能抓住它？
6. **验收**：能否在实机上照着 `acceptance` 操作并看到结果？是否包含“关闭联机层后单机与原版一致”？
7. **已知限制**：能否接受？是否需要告诉玩家？

机械检查交给脚本：`python tools/tasks.py`、`python tools/check_phase2.py static`、`python tools/check_phase2.py decl-check` 都通过后，审阅只需关注上面这些判断。
