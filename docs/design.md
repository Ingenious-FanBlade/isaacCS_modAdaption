# IsaacCS Mod 适配协作平台设计

最后更新：2026-12-10

## 背景与目标

本平台把第三方 Mod 的 IsaacCS 适配拆成可认领的小任务，依托 GitHub 完成派发、提交和审阅，让多人和 agent 并行产出适配包。

IsaacCS 通过声明式接口接入第三方 Lua Mod（见 IsaacCS 仓库 `docs/mod-api.md`）。每个带 `main.lua` 的 Mod 都要补上声明才能联机，未声明的 Lua Mod 会让握手被拒绝。需要适配的 Mod 数量多，单人完成工作量过大。

**目标**

1. agent 分析 Mod 并拆分成粒度适中的任务，维护者审批后发布。
2. 一个任务同时只能被一个人认领；agent 以操作者的身份认领。
3. 只有任务的认领人能为该任务提交可合并的 PR，认领了任务 A 的人不能为任务 B 提交。
4. 每个合并的 PR 都通过分层检查，其中包括实机 E2E。

**不做的事**

- 不自建任务数据库。任务、认领、提交的状态全部以 GitHub 为准。
- 不自动合并。最终合并由维护者审阅决定。
- 不改变 IsaacCS 接口的语义。适配遵循 mod-api 的规则，需要的新能力回到 IsaacCS 本体解决。
- 没有 `main.lua` 的纯内容 Mod 由二进制同步直接覆盖，不进入平台。

## 总体架构

GitHub 是唯一事实来源：任务是仓库里的 YAML 文件，认领状态记在 issue 上，成果通过 PR 提交，规则由 Actions 和 ruleset 执行。网站只做展示。

```mermaid
flowchart TB
  subgraph S1["发布任务"]
    direction LR
    A1["拆分 agent<br/>提取事实、拆分任务"] --> A2["任务文件 PR<br/>tasks/ 下的 YAML"] --> A3["维护者审批<br/>审阅拆分后合并"] --> A4["创建 issue<br/>按任务文件生成"]
  end
  subgraph S2["认领与开发"]
    direction LR
    B1["/claim 认领<br/>一个任务一个指派人"] --> B2["开发<br/>只改 scope 内的文件"] --> B3["本地 E2E 与提交 PR<br/>日志附在 PR 上"]
  end
  subgraph S3["检查与合并"]
    direction LR
    C1["task-gate<br/>作者、状态、文件范围"] -->|通过| C2["静态与声明检查<br/>static、decl-check"] --> C3["E2E 证据检查<br/>e2e-evidence"] --> C4["维护者审阅合并<br/>截图、清单差异"]
    C1 -->|不通过| D1["关闭 PR<br/>评论列出原因"]
  end
  S1 --> S2 --> S3

  classDef auto fill:#eeeeee,stroke:#888888,color:#000000
  classDef keep fill:#e3effc,stroke:#1f6feb,stroke-width:2px,color:#000000
  class A4,B1,C1,C2,C3,D1 auto
  class A3,C4 keep
```

维护者把关拆分和合并两头（蓝框），中间的认领、门禁和各项检查由 GitHub Actions 自动执行（灰底），其余步骤由贡献者或拆分 agent 完成。任何一项检查不通过，PR 都无法合并。

### 组成

| 组件 | 职责 |
| --- | --- |
| 适配仓库（公开） | 存放任务定义、上游锁定、补丁、适配文件、E2E 场景 |
| GitHub Issues | 每个任务一个 issue。指派人即认领人，标签表示状态 |
| GitHub Actions | 处理认领命令、执行 task-gate 与各项检查、定时释放过期认领、解锁下游任务、生成看板数据 |
| Ruleset 与 CODEOWNERS | 主干的必需检查、维护者审批、只允许 squash 合并 |
| IsaacCS 适配开发包 | 随 IsaacCS 发版：SDK、离线声明检查器、场景运行器 Mod、比较器。IsaacCS 仓库公开，开发包作为它的 GitHub Release 发布；适配仓库用 `isaaccs.version` 固定版本，CI 和贡献者按版本直接下载，不需要凭据 |
| IsaacCS 管理器 | 在玩家本机对原 Mod 打接线补丁，启动时检查补丁是否仍在，提供还原原版 |
| 网站 | 静态站点，读取 Actions 生成的 `data.json` 展示进度；认领按钮跳转到对应 issue |

### 任务即代码

拆分 agent 把任务写成 `tasks/<mod>/<task>.yml`，以 PR 形式提交。维护者审过拆分并合并后，workflow 按任务文件创建或更新 issue，并在 issue 正文记录任务 id。拆分本身因此可审阅、有版本记录。

### 仓库目录

```
isaaccs.version                         固定依赖的 IsaacCS 适配开发包版本
tasks/<mod>/<task>.yml                  任务定义（拆分 agent 产出，维护者审批）
analysis/<mod>.yml                      分析事实表与接线点清单
upstream/<mod>.lock                     原 Mod 的创意工坊 ID、目录名、注册名与版本
patches/<mod>/NNN-<name>.patch          接线补丁序列，由管理器在玩家本机打上
adapters/<mod>/main.lua                 兼容 Mod 骨架：引入 SDK、用 WhenModLoaded 取得原 Mod、按固定顺序加载功能文件
adapters/<mod>/features/<feature>.lua   一个功能任务对应一个文件
adapters/<mod>/scenarios/<feature>.lua  该任务的 E2E 场景
tests/<mod>/<feature>_spec.lua          拆分时生成的规格测试，实现者只读
tools/                                  上游工具（fetch、work、export、deploy、status）、校验、打包脚本
.github/workflows/                      认领、门禁、检查
.claude/skills/split-mod/               拆分 skill：流程、拆分规则、mod-api 快照
.upstream/                              本地缓存，steamcmd 下载的原 Mod（gitignore）
.phase3/                                本地事实提取结果，来自原 Mod 源码（gitignore）
work/                                   本地工作目录，原版加全部补丁（gitignore）
```

- 外层声明按调用顺序编号，所以功能文件的 include 顺序由骨架固定，任务不能自行调整。
- 握手要求两端声明逐字一致，版本号在发版时统一修改，单个 PR 不改。
- `tasks/`、`.github/`、`tools/` 和骨架属于维护者文件，由 CODEOWNERS 管理，不进入任何任务的范围。

### 打包与分发

所有适配都以兼容 Mod 的形式分发，发布包只含我们自己写的代码，不含原 Mod 的任何文件。需要接线的 Mod，由 IsaacCS 管理器在玩家本机对玩家自己订阅的原版就地打补丁。

| 部分 | 内容 | 到达玩家的方式 |
| --- | --- | --- |
| 兼容 Mod | 声明、意图、钩子实现 | 与联机模组一起放在发布包里 |
| 接线补丁 | 原 Mod 的改动差异，以及 `metadata.xml` 的版本后缀 | 管理器在玩家本机对原版就地打上 |

**取得原 Mod 的 mod 对象**：兼容 Mod 要在原 Mod 的 mod 对象上声明，但原 Mod 通常把这个对象存在 local 变量里，两者的加载先后也不确定。为此 IsaacCS 新增 `IsaacCS.WhenModLoaded(注册名, fn)`（api 2，见 IsaacCS 的 `docs/mod-api.md` 4.3 节）。联机层早于任何 Mod 加载，包装 `RegisterMod`，按注册名（原 Mod 调用 `RegisterMod` 时传入的名字）记下每个 Mod 的对象；等全部 Mod 的 `main.lua` 执行完、加载期结束之前，再调用 `fn`。需要接线和不需要接线的 Mod 都用这个接口，原 Mod 一侧不需要任何登记代码。

按注册名而不按目录名识别，是因为目录名随安装方式变化，例如测试副本里的原 Mod 带 `_test` 后缀（见“上游工具”一节的 `deploy`），而注册名写在原 Mod 的代码里。两个已启用的 Mod 用了同一个注册名时，联机层不调用 `fn`，两者都按未声明处理，不会把声明挂错对象。

```lua
-- adapters/examplemod/main.lua：兼容 Mod 骨架（维护者文件）
local IsaacCS = include("isaaccs_sdk")
local compat = RegisterMod("IsaacCS 适配：examplemod", 1)
IsaacCS.Declare(compat, "1.0.0")                -- 兼容 Mod 自身也有 main.lua，必须声明

local features = {                              -- 固定顺序，决定声明序号
  include("features.shop_ui"),
}

-- 注册名取自 upstream/examplemod.lock，即原 Mod 里 RegisterMod("Example Mod", 1) 的名字
IsaacCS.WhenModLoaded("Example Mod", function(mod)
  local H = mod.IsaacCSHooks                    -- 001 号补丁挂上的钩子表
  if H == nil then return end                   -- 补丁没打上：不声明，握手时按未声明提示
  IsaacCS.Declare(mod, "1.0.0")                 -- 为原 Mod 声明
  for _, f in ipairs(features) do f(mod, H) end
end)
```

- **没打补丁时**：`mod.IsaacCSHooks` 不存在，兼容 Mod 不为原 Mod 声明。原 Mod 按未声明处理，握手拒绝，并在大厅显示它的名字。
- **补丁版本不一致时**：补丁把原 Mod `metadata.xml` 的版本改成 `1.2.0+isaaccs.1` 这样的形式。握手比较版本字符串，会指出差异。
- **不需要接线的 Mod**：骨架去掉读取钩子表的两行，功能文件收到的 `H` 为 `nil`，也不需要任何补丁。
- **不联机时**：没装联机层时，SDK 的单机实现不调用 `fn`，钩子保持默认实现，也就是原行为。装了联机层但没有开启会话时，`fn` 照常调用，`SendIntent` 立即执行 handler，行为同样不变。

**管理器的职责**

- 打补丁前核对玩家的原版与 `upstream/<mod>.lock` 记录的版本一致。不一致时提示“该 Mod 已更新，适配尚未跟进”，该 Mod 暂时不能联机，单机不受影响。
- 打补丁前备份将被修改的文件，提供“还原原版”。
- 每次启动检查补丁是否仍在。Steam 更新原版会覆盖已打补丁的文件，此时重新打；打不上按第一条处理。
- 补丁就地修改原版，Mod 目录名不变，原版的存档和设置保留。
- 原作者把接线合入原版后，该 Mod 不再需要补丁，只分发兼容 Mod。

## 任务生命周期与认领

任务按 blocked → ready → claimed → in-review → done 流转，状态用 issue 标签表示。同一任务同时只有一个指派人，认领命令按 issue 串行处理，没有合并的任务最终都会回到可认领状态。

```mermaid
flowchart LR
  blocked(["blocked<br/>等待依赖"]) -->|"依赖全部完成"| ready(["ready<br/>可认领"])
  ready -->|"/claim"| claimed(["claimed<br/>唯一指派人"])
  claimed -->|"PR 通过 task-gate"| review(["in-review<br/>审阅中"])
  review -->|"维护者合并"| done(["done<br/>已合并"])
  claimed -.->|"/unclaim、/release、超时 7 天"| ready
  review -.->|"PR 关闭未合并"| claimed

  classDef keep fill:#e3effc,stroke:#1f6feb,stroke-width:2px,color:#000000
  class claimed keep
```

任务 issue 创建时，依赖都已完成的直接进入 ready。task-gate 不通过的 PR 会被关闭，任务保持 claimed。

### 命令

命令写在任务 issue 的评论里，由 Actions 处理并回复结果。

| 命令 | 谁可以用 | 效果 |
| --- | --- | --- |
| `/claim` | 任何人 | 满足条件时设为指派人，标签改为 `status:claimed`，回复截止日期。条件：状态为 ready、没有指派人、依赖任务已完成、认领人手上的任务少于 2 个。首次贡献者同样适用，不限任务大小 |
| `/unclaim` | 认领人 | 释放任务，回到 ready |
| `/release @user` | 维护者 | 强制释放 |
| `/request-scope <path>` | 认领人 | 申请扩大文件范围。维护者批准后由 workflow 更新任务文件 |
| `/request-hook <说明>` | 认领人 | 申请新的接线点，进入该 Mod 的接线待办 |

### 规则

- **并发**：认领 workflow 使用 `concurrency: claim-<issue 号>`，同一 issue 的命令排队执行。处理时先读取当前指派人再写入，两人同时认领只有先到的成功。
- **过期**：每天定时检查。认领 5 天没有提交时提醒，7 天自动释放。关联的 PR 打开后暂停计时。
- **依赖解锁**：任务合并后，依赖已全部完成的下游任务从 blocked 改为 ready。
- **Mod 级锁**：同一个 Mod 同时最多只有一个已认领任务的范围包含 `patches/<mod>/`。接线补丁因此按顺序产生，补丁序列不会互相冲突。
- **agent 认领**：agent 使用操作者的账号认领，issue 和 PR 加 `agent` 标签。PR 模板要求声明是否使用了 agent。
- **不派发的任务**：标为 `needs-upstream` 的任务不创建可认领的 issue，只在看板上展示。

## PR 门禁 task-gate

公开仓库无法阻止任何人打开 PR。task-gate 让不合规的 PR 被自动关闭，并且永远无法合并，效果等同于"只有认领人能为自己的任务提交"。

### 校验规则

1. PR 恰好关联一个任务：分支名为 `task/<id>-*`，正文含 `Closes #<issue>`，两者指向同一个任务。
2. PR 作者就是该任务 issue 的指派人。
3. 任务状态为 claimed 或 in-review。
4. 改动的文件全部在任务的 `scope` 之内。
5. 不改动维护者文件：`tasks/`、`.github/`、`tools/`、各 Mod 的骨架。

不通过时，机器人评论列出原因并关闭 PR。通过时，任务标签改为 `status:in-review`。PR 每次推送新提交都重新校验，防止认领后改动超出范围。

### 实现方式

- 用 `pull_request_target` 触发，这样才有权限关闭 PR 和修改标签。
- 只调用 GitHub API 读取 PR 的作者、分支、正文和文件列表，**不 checkout、不执行 PR 中的任何代码**。
- 维护者账号在 ruleset 的绕过名单里，维护者文件的修改走普通 PR，不需要关联任务。

### 主干 ruleset

| 规则 | 设置 |
| --- | --- |
| 必需检查 | `task-gate`、`static`、`decl-check`、`patch-apply`、`e2e-evidence`。`patch-apply` 对没改补丁的 PR 直接通过 |
| 审批 | 至少 1 名 CODEOWNERS 批准，新推送后需重新批准 |
| 合并方式 | 只允许 squash |
| 直接推送与强制推送 | 禁止，维护者可绕过 |

## 上游源码与补丁

适配需要修改原 Mod 时，补丁只做"接线"：单机下行为不变的重构，加上调用点。具体逻辑全部放在适配文件里。这样补丁可以机械地审阅，功能任务仍然只改自己的文件。

### 运行时接口的处理方式

| 接口 | 什么时候需要 | 是否需要改源码 |
| --- | --- | --- |
| `MarkDirty` | Host 上 `mark` 容器的写入处 | 多数不需要。改用 `rate = "low"`，或由适配层注册 Host 的 `MC_POST_UPDATE`，用长度、版本字段等低成本信号检测变化后调用。容器很大又没有低成本信号时才接线 |
| `IsClient()` | 客机执行的绘制回调里夹带了玩法副作用 | 副作用函数通过表查找调用（`mod.Fn`）时可以运行时包装；local 函数或内联代码需要接线 |
| `GetLocalPlayer()` / `IsLocalPlayer()` | HUD 用 `Isaac.GetPlayer(0)` 画当前玩家 | 需要，逐处替换 |
| `Keys` 与 `IsKeyPressed` / `IsKeyTriggered` | Host 玩法回调读取原始键盘输入，如 `Input.IsButtonPressed(key, 0)` | 需要。用 `Input.IsActionPressed(action, player.ControllerIndex)` 的写法由联机层自动路由，不用改 |
| `SendIntent` | 客机 UI 直接修改游戏状态，如购买、选择 | 需要，改动最大。原操作逻辑要抽成函数，handler 才能在 Host 上用发起者的身体执行 |
| `GetParticipant` 等查询、`CLIENT_*` 回调 | 适配层自己的 get/set 与显示初始化 | 不需要。显示初始化函数是 local 时，需要接线暴露 |

### 运行时包装的限制

- `mod:AddCallback(id, mod.OnRender)` 在注册时保存函数引用，之后替换 `mod.OnRender` 对该回调无效。只有通过表查找调用的位置才会走到包装后的函数。
- 包装失效是静默的，补丁打不上则会直接报错。使用包装时，在加载期断言目标存在，例如 `assert(type(mod.Buy) == "function")`。

### 接线示例

原 Mod 在绘制回调里实现商店。联机时客机上的 `GetPlayer(0)` 是房主的身体，`AddCoins` 会在客机产生不同步的副作用。

```lua
mod:AddCallback(ModCallbacks.MC_POST_RENDER, function()
  if menuOpen and Input.IsButtonTriggered(Keyboard.KEY_ENTER, 0) then
    local p, item = Isaac.GetPlayer(0), shop[cursor]
    if p:GetNumCoins() >= item.price then p:AddCoins(-item.price); p:AddCollectible(item.id) end
  end
  drawShop()
end)
```

接线补丁只做重构，单机下行为不变：

```lua
local H = {}                                     -- 001 号补丁：创建钩子表
mod.IsaacCSHooks = H                             -- 兼容 Mod 和原 Mod 的其他文件都经由 mod 取用钩子表
function H.buy(p, slot)                          -- 原逻辑原样抽出，加上返回值
  local item = shop[slot]
  if item and p:GetNumCoins() >= item.price then
    p:AddCoins(-item.price); p:AddCollectible(item.id); return true
  end
  return false
end
function H.requestBuy(slot) H.buy(Isaac.GetPlayer(0), slot) end   -- 默认实现等于原行为

mod:AddCallback(ModCallbacks.MC_POST_RENDER, function()
  if menuOpen and Input.IsButtonTriggered(Keyboard.KEY_ENTER, 0) then
    H.requestBuy(cursor)                         -- 接线点
  end
  drawShop()
end)
```

功能任务的文件导出一个绑定函数，由兼容 Mod 骨架在 `WhenModLoaded` 的回调里调用：

```lua
-- adapters/examplemod/features/shop_ui.lua
return function(mod, H)
  IsaacCS.Intent(mod, "buy", {
    args = { struct = { slot = "int" } },
    handler = function(player, a) return H.buy(player, a.slot) end,  -- 在 Host 上用发起者的身体执行
  })
  H.requestBuy = function(slot) IsaacCS.SendIntent(mod, "buy", { slot = slot }) end
end
```

`menuOpen`、`cursor` 是 UI 自己的状态，按 mod-api 8.3 节留在本地，不声明。单机时 `SendIntent` 立即执行，同一份代码在单机、Host、客机三种模式下都能运行。

### 接线补丁的审阅要点

- 抽函数后，返回值和提前 `return` 的语义保持不变。Isaac 回调的返回值有含义，例如 `MC_PRE_*` 返回 `true` 表示取消。
- 调用时机不变。
- local 变量的作用域和闭包捕获不变。
- 每个钩子的默认实现等于原行为。

### 补丁的格式与管理

- `upstream/<mod>.lock` 记录原 Mod 的创意工坊 ID、目录名（玩家机器上 `mods/` 下的文件夹名，由 `metadata.xml` 的 `<directory>` 加 `_` 加创意工坊 ID 组成，如 `arknights_terra_a_journey_3631023221`）、注册名（`register_name`，原 Mod 调用 `RegisterMod` 时传入的名字，即 `WhenModLoaded` 用的标识）、`metadata.xml` 版本号和创意工坊更新时间，始终跟随创意工坊的最新版。改动以 `patches/<mod>/NNN-<name>.patch` 的序列保存，仓库里只有改动的几行和上下文。
- 001 号补丁固定做两件事：在 `main.lua` 的 `RegisterMod` 之后创建钩子表并挂到 `mod.IsaacCSHooks`；给 `metadata.xml` 的版本加上 `+isaaccs.N` 后缀。之后的补丁才是各处接线。
- 打补丁、导出补丁由上游工具完成，见下一节。
- `patch-apply` 检查在 self-hosted runner 上校验补丁能在锁定版本上按顺序打上。原 Mod 更新后补丁打不上，此时开一个“同步上游”任务。
- 接线任务受 Mod 级锁约束，同一 Mod 的补丁按顺序产生，不会互相冲突。

### 上游工具

仓库里不放原 Mod 源码。贡献者用 `tools/` 下的上游工具，经 steamcmd 从创意工坊把原 Mod 下载到本地被 gitignore 的目录。

创意工坊只提供最新版，玩家机器上的原版也一定是最新版，所以锁定文件始终跟随最新版。工具不下载指定版本，只核对下载到的版本与锁定一致；原作者更新后，该 Mod 的任务先变为“同步上游”。

**下载方式**

```
steamcmd +force_install_dir <项目>/.upstream/steam +login <用户名> +workshop_download_item 250900 <创意工坊 ID> validate +quit
```

- 以撒的创意工坊内容一般需要拥有游戏的账号才能下载。用户名来自环境变量 `ISAACCS_STEAM_USER`，或被 gitignore 的本地配置文件。
- 工具不经手密码。首次登录时在前台启动 steamcmd，由 steamcmd 在终端里提示输入密码和 Steam 令牌；之后 steamcmd 使用缓存的登录状态，只需用户名。
- `+force_install_dir` 写在 `+login` 之前，文件下载到项目内的独立目录，与贡献者自己的 Steam 客户端分开。
- steamcmd 登录不会把同一账号正在运行的 Steam 客户端挤下线（已实测），贡献者可以直接用自己的账号。

**命令**

| 命令 | 作用 |
| --- | --- |
| `fetch <mod>` | 读取锁定文件，用 steamcmd 下载，核对 `metadata.xml` 版本号、创意工坊更新时间，以及原 Mod 仍以锁定的注册名调用 `RegisterMod`。一致时复制到 `.upstream/<mod>/`；不一致时报告“上游已更新” |
| `fetch <mod> --update-lock` | 同步上游任务专用：下载最新版并改写锁定文件 |
| `work <mod>` | 生成 `work/<mod>/`：原版加全部已有补丁。目录本身是本地 git 仓库，原版一个提交、每个补丁一个提交 |
| `export <mod>` | 把 `work/<mod>/` 里新提交的改动导出为下一个补丁 `patches/<mod>/NNN-*.patch` |
| `deploy <mod>` | 每次测试前运行，覆盖安装到测试用的游戏副本（isaac-dual 使用的两份）：先删掉副本里原 Mod 和兼容 Mod 的旧目录，再放入锁定版本的原 Mod、按顺序打上全部补丁、复制兼容 Mod。原 Mod 的复制品改名为锁定目录名加 `_test` 后缀，见下文 |
| `status` | 列出创意工坊版本已与锁定不一致的 Mod。更新时间来自 Steam 的公开接口，不需要密钥 |

- 功能任务只用 `fetch`、`work`、`deploy`；接线任务另外用 `export`。
- 测试副本里的 Mod 文件只在测试时由 `deploy` 写入，不依赖 Steam 的创意工坊同步。原 Mod、补丁、兼容 Mod 三者总是一起同步，不单独更新其中一项，避免副本里留下上一次测试的补丁或旧代码。

**测试副本的 `_test` 后缀**

`deploy` 只给复制到测试副本的原 Mod 加后缀，`.upstream/` 里的原版和玩家机器上的文件都不改：

- 文件夹名改为锁定目录名加 `_test`，如 `arknights_terra_a_journey_3631023221_test`。创意工坊同步只写不带后缀的目录，碰不到打好补丁的这一份。
- `metadata.xml` 的 `<name>` 加 `_test`，在游戏的 Mod 列表里能分辨。`<directory>` 和 `<id>` 不改，它们是创意工坊识别这个 Mod 用的。
- 先按顺序打完补丁再改名。001 号补丁会改 `metadata.xml`，先改名可能让补丁的上下文对不上。
- 兼容 Mod 不加后缀，也不用改。它按注册名找原 Mod，与目录名无关；它随联机模组发布，不在创意工坊上，没有被同步覆盖的问题。
- 测试副本里如果已有不带后缀的同一个 Mod（例如测试账号订阅了它，被创意工坊同步进来），`deploy` 在其中放入 `disable.it` 禁用它。否则两份同时启用，内容重复，而且注册名相同，`WhenModLoaded` 会按重名处理而不调用 `fn`。
- 握手清单按目录名和 `<name>` 列出 Mod，测试日志里的清单因此带 `_test`。`e2e-evidence` 把它与 PR 代码生成的清单比对之前先去掉后缀。
- `.upstream/` 和 `work/` 写进 `.gitignore`，仓库里始终没有原 Mod 源码。

### 授权

- 创意工坊上没有声明许可证的 Mod 默认保留版权，订阅协议不允许把代码转发到 GitHub。因此仓库里不放原 Mod 源码。
- 发布包不含原 Mod 的任何文件。仓库保存的、管理器下发的都只是补丁，即改动的几行和少量上下文。
- 优先把接线补丁提交给原作者。带无操作默认实现的钩子不改变原有行为，作者更容易接受；合并后这个 Mod 的补丁即可删除。

## 任务拆分

拆分分两个阶段：先用工具列出回调、由 agent 读源码整理成分析表，再按固定规则拆成任务。结果经校验脚本检查、维护者审批后才发布。

分类表、回调分级、接线点判定表和拆分规则只存一份，在 `.claude/skills/split-mod/references/rules.md`，拆分 agent 和维护者都以它为准。本节只说明每一步做什么、为什么这样定。

### 第 0 步：分类

Mod 分为纯内容、可直接适配、需要接线、需上游配合四类。分类决定分发方式：

- 可直接适配：客机绘制需要的状态都能从公开位置访问，只生成功能任务，只分发兼容 Mod。
- 需要接线：要由管理器在玩家本机给原 Mod 打补丁，所以先有接线任务，功能任务依赖它。只要有一个接线点，整个 Mod 就归为这一类。
- 需上游配合：所需改动超出接线范围，或作者明确反对分发补丁，标为 `needs-upstream`，不派发。这一类由维护者决定。

### 第 1 步：分析事实表

先由 `tools/phase3/extract.py <mod>` 列出回调，再由 agent 读源码整理其余事实。提取工具读取 `.upstream/<mod>/`，沿用阶段 2 的 tree-sitter-lua 和 `tools/phase2/lua_rules.py` 中的回调注册解析，结果写入 `.phase3/<mod>/facts.json`，它来自原 Mod 源码，不提交。工具只提取两类事实：

- `main.lua` 经字面量 include 加载了哪些文件。
- 每个回调注册（`AddCallback`、`AddPriorityCallback`，以及 REPENTOGON ImGui 的回调）的回调 ID 和处理函数位置，按客机是否执行分级。分级表复用 IsaacCS `mod_api.cpp` 的放行清单，`tools/phase3/callbacks.py --isaaccs <IsaacCS 工作树>` 可核对两者一致。ImGui 回调由 REPENTOGON 直接调用，不经过联机层放行，在客机也执行。回调 ID 在运行时才算出的标为 `unknown`。

回调分级是 IsaacCS 特有的规定，源码里看不出来，漏掉一个客机回调就会分错整个 Mod，所以写成脚本。其余事实由 agent 从客机执行的回调出发，沿调用链读源码整理：

- 客机可达的函数，以及它们读取的 `mod.xxx`、`GetData()`、Mod 全局表和文件级 local 的键。
- 这些键在哪些玩法回调中被写入。
- mod-api 第 8 节列出的风险写法，以及 `rules.md` 判定表里的接线点。
- `RegisterMod` 的注册名，写入锁定文件的 `register_name`。名字不是字符串字面量（如 `RegisterMod(MOD_NAME, 1)`）时由人确认实际的值。
- 原 Mod 代码里出现自己目录名的地方，如用目录名拼路径、执行 `luamod <目录名>`。这类代码在带 `_test` 后缀的测试副本里会出错而玩家那边正常，要在分析表里标出。

这些判断依赖对 Isaac 和 REPENTOGON API 实际作用的理解。静态规则只能靠函数名单，跟不上 REPENTOGON 新增的大量接口，还会让人以为已经查过。阶段 3 早期的提取工具做过这部分，两个创意工坊 Mod 的分析表与提取结果出入很大，最终都以 agent 读源码的判断为准，所以不再静态分析。agent 只读调用链上的代码，不通读整个 Mod，Mod 较大时让子 agent 按回调分头读。据此整理功能清单和接线点清单，提交为 `analysis/<mod>.yml`。

接线点的判定表见 `rules.md`。它针对 mod-api 规定客机不能做、或联机层无法自动处理的写法：客机可达代码里的玩法副作用和状态写入、取固定玩家，Host 回调里的原始键盘输入，适配层访问不到的 local 状态，玩法回调里推进的自建 Sprite。接线只把这些地方改成钩子，逻辑仍放在适配文件里。玩法回调修改配置表无法靠接线解决，只记为已知限制。

每个接线点写明钩子名、参数和默认实现，如 `H.requestBuy(slot)`，默认实现等于原行为。钩子是接线任务与功能任务之间的接口：接线任务按它修改原 Mod，功能任务按它绑定，规格测试按它打桩，所以在拆分时就要定下来。

### 第 2 步：拆分规则

规则见 `rules.md`，这里只说明理由：

- **顺序**：骨架由维护者或其 agent 在拆分 PR 里完成，不派发；接线任务在前，功能任务依赖它。功能任务按钩子绑定，钩子要先存在。
- **按功能纵向拆**：一个任务对应客机上可见的一样东西，包含它读取的全部声明和需要的意图，这样每个任务都能单独在实机上验收。按声明类型横向拆会让一个可见功能分散在几个任务里，谁都验收不了。
- **上限与下限**：上限限制每个任务的声明数、意图数、改动行数和工时，让一个人能在一两天内完成并审阅完；下限让小 Mod 不被拆碎，避免依赖和审阅的开销超过工作本身。现在的数值是估计的初始值，阶段 4 按实际任务数据调整，见第 4 步。
- **独占文件、依赖显式、可独立验收**：认领后的任务不会互相冲突，门禁能按 `scope` 检查 PR，维护者能按验收条件判断是否完成。

### 任务文件

```yaml
id: examplemod-shop-ui
mod: examplemod
kind: feature                 # wiring | feature | sync-upstream
scope:
  - adapters/examplemod/features/shop_ui.lua
  - adapters/examplemod/scenarios/shop_ui.lua
depends_on: [examplemod-wiring-1]
declarations:                 # 分析阶段给出的预期，执行人可调整但要说明理由
  - { kind: State, name: shop, scope: global, reads: "shop (经接线暴露)" }
  - { kind: Intent, name: buy, hook: requestBuy }
failure_modes:                # 拆分时先列出的失败方式，对应 tests/ 下的规格测试
  - 客机购买后金币未变化
  - 物品已被买走时客机仍能下单
acceptance:
  trigger: ["giveitem c<ID>", "stage 2"]
  expect: 客机打开商店能看到与 Host 一致的商品，购买后双方金币和道具一致
size: M
```

### 第 3 步：校验与审批

维护者分两次把关。agent 写完 `analysis/<mod>.yml` 后先停下，由维护者确认分类、功能清单和接线点；分类错了，后面的任务都要重拆。确认后 agent 再写任务文件和规格测试，通过校验后提交任务 PR，维护者审批合并，再由 workflow 创建 issue。各类文件的读法和审阅清单见[拆分审阅指南](split-review.md)。

校验脚本在 `tools/tasks.py` 的基础上扩展，拒绝以下输出：

| 检查 | 实现 |
| --- | --- |
| 不符合 schema，如缺少验收条件或失败方式、声明超过 6 条 | `tools/tasks.py` 已有 |
| `scope` 重叠、依赖成环、意图超过 2 个 | `tools/tasks.py` 已有 |
| 规格测试缺失，或 `spec.case` 与 `failure_modes` 不一一对应 | `static` 已有 |
| 接线点没有归属任务，或归属任务的 `kind` 不是 `wiring` | 阶段 3 新增 |
| `render_reads` 中有键不归任何任务：按 `decl-check` 的覆盖规则既没有对应声明，也不在任何任务的 `local_only` 里 | 阶段 3 新增 |
| 需要声明的状态不超过约 5 条的 Mod 拆出了多个功能任务 | 阶段 3 新增，只警告 |

改动行数和人工时长在拆分时无法机械检查，由维护者审阅时判断。

### agent 的配置

拆分 agent 不单独开发。维护者在本地用 Claude Code 加载仓库里的 `split-mod` skill，运行 `/split-mod <mod>`。

- **只在本地运行**：拆分要读原 Mod 源码，源码只能由维护者经 steamcmd 下载到 `.upstream/`，GitHub 托管 runner 拿不到，所以拆分不放进 GitHub Actions。
- **复用现成能力**：读源码、运行工具、按校验报错自行修正、开分支提交 PR，都由 Claude Code 完成。Mod 较大时可以让子 agent 按功能分头读源码。
- **工具与 skill 分工**：回调分级和校验写成脚本，结果可重复；客机可达代码、读取的状态、风险写法、分类、按功能分组、判定接线点、写失败方式和规格测试由 agent 判断。agent 在检查点列出客机可达函数和读取的键，每条带源码位置，维护者据此抽查。

skill 放在 `.claude/skills/split-mod/`，与其他文件一样经 PR 审阅：

| 文件 | 内容 |
| --- | --- |
| `SKILL.md` | 流程：`fetch`、`extract`、分类、写分析表、等维护者确认、写任务文件和规格测试、校验、提交 PR |
| `references/rules.md` | 分类表、接线点判定表、拆分规则 |
| `references/mod-api.md` | IsaacCS `docs/mod-api.md` 的固定快照，记录基线提交和规范化换行后的 SHA-256，做法同阶段 2 的 SDK 快照 |
| `references/spec-guide.md` | 规格测试的写法，`spec.game` 能模拟的范围 |

- 规则只存一份。skill 落地后，第 0–2 步的表格与规则以 `references/rules.md` 为准，本文档只保留理由并引用它，避免两处不一致。
- 示例不复制进 skill。`SKILL.md` 直接指向阶段 1 留在 `analysis/`、`tasks/`、`tests/` 下的产物。
- 逻辑放在 Python 工具和普通 Markdown 里，`SKILL.md` 只编排流程，换用其他 agent 时仍可照用。
- 同一个 PR 还包括骨架 `adapters/<mod>/main.lua`、`metadata.xml` 和 `upstream/<mod>.lock`，它们同属维护者文件。
- 注册名不是字面量、是否标为 `needs-upstream` 这类判断，由 agent 列出依据，交给维护者决定。

agent 只能输出符合 schema 的文件，校验失败时自行修正后重交。

### 第 4 步：校准

- 示例对效果影响最大。现在有四个：阶段 1 的两个原创样例，以及阶段 3 拆分的两个创意工坊 Mod（rangevis、restart-until-special-room）。`SKILL.md` 直接指向它们。
- 进入阶段 4 之前，用 `/split-mod` 交互拆分一个新的、比前两个创意工坊 Mod 更大的 Mod，经维护者在检查点和 PR 里审阅通过，作为 skill 的验收。
- 留一法评估（可选）：`tools/phase3/evaluate.py <mod>` 把工作区复制到仓库外的临时目录，删掉目标 Mod 在 `analysis/`、`tasks/`、`tests/`、`adapters/`、`patches/`、`examples/solutions/` 下的答案和 Markdown 里提到它的行，另一个示例照常保留；再用 `claude -p` 运行 `/split-mod <mod> --headless`，跳过人工检查点，校验产物并与手工拆分逐项比较，结果写入 `.phase3/eval/`。它用于修改 skill 后比较前后的产物，不是阶段关口，也不必每次改动都跑：两个原创样例太小，考得好不能说明真实 Mod 也拆得好，每跑一个 Mod 也要几美元的用量。`--headless` 只为它而设，日常拆分仍交互运行。
- 上下限在阶段 3 不校准：阶段 1 的两个样例主文件只有 7 行和 12 行，阶段 3 的两个创意工坊 Mod 也都只用到下限。阶段 4 起按实际任务持续统计：任务被放弃或退回的比例、PR 改动行数和实际工时的分布、`/request-scope` 和 `/request-hook` 的次数，超出预期时调整上限和下限。

## 质量保障与测试

合并前必须通过 L0–L4 全部检查。单元测试只作为快速的前置层，不能替代实机 E2E。

### 检查分层

| 层 | 运行位置 | 检查内容 | 要求 |
| --- | --- | --- | --- |
| L0 认领 `task-gate` | GitHub | 作者、任务状态、文件范围 | 硬性 |
| L1 静态 `static` | GitHub 托管 runner | Lua 语法；用 lua-language-server 加 SDK 自带的 LuaCATS 注解检查类型；禁止 `debug.*`；规格测试通过 | 硬性 |
| L2 声明 `decl-check` | GitHub 托管 runner | 用独立 Lua 5.4 和 Isaac 全局对象、`WhenModLoaded`、原 Mod 对象及钩子桩分别加载 Host 和客机的兼容 Mod；生成规范化声明清单，将它与主干的差异贴到 PR；检查全局预算（每端清单不超过 60 KiB，扩展键不超过 64 个）；检查绘制读取覆盖 | 硬性 |
| L2 补丁 `patch-apply` | self-hosted runner，维护者打标签后触发 | 用 steamcmd 下载锁定版本的原 Mod，检查补丁能否按顺序打上 | 改了补丁的 PR 硬性 |
| L3 风险写法 | 规则脚本加 AI 审查 | 按 mod-api 8.2 节逐条检查：绘制回调写已声明的键、`set` 有副作用、给已声明的键补默认值、对已声明的 list 调 `table.sort` 等。能写成 AST 规则的写成规则，其余由 Claude Code GitHub Action 对照任务定义审查 | 规则命中为硬性，AI 意见供参考 |
| L4 实机 E2E `e2e-evidence` | 贡献者本地或维护者的 self-hosted runner | 场景脚本加诊断日志，见下文 | 硬性 |
| L5 人工与集成 | 维护者、定时任务 | 合并前看截图和声明清单差异；每晚启用全部适配包跑握手和基础场景，检查清单大小、ID 冲突、适配包之间的相互影响 | 硬性 |

阶段 2 的检查器随适配仓库交付，使用固定的 API 2 SDK 快照。离线预算按已知的 Mod 元数据与声明记录计算。引擎分配的内容 ID 和完整握手预算在实机集成中核验。L3 在阶段 2 运行可通过 AST 识别的规则，覆盖适配代码和仓库原创样例打补丁后的代码。动态索引、跨模块调用和创意工坊源码仍依赖人工审阅及实机验收。阶段 4 发布适配开发包后切换 SDK 来源。

### 单元测试不能替代实机 E2E

适配最容易出的问题大多位于打桩之外：

| 风险 | 打桩的单元测试 | 实机 E2E |
| --- | --- | --- |
| 漏声明：客机绘制代码读了未声明的字段 | 测不到，测试与代码有同样的盲区 | 跑原 Mod 真实的绘制代码，读了什么就暴露什么 |
| Isaac API 的实际行为：两端 `GetPtrHash` 不同、Host 的 `1` 到客机变成 `1.0`、userdata 语义 | 桩只是你的假设 | 真实行为 |
| 客机上哪些回调触发及其顺序 | 由 DLL 的 `RunCallbackInternal` 过滤决定，无法复现 | 真实顺序 |
| 生命周期：换房、换层、实体重建、完整基线重复调用 `set`、参与者离开 | 只覆盖模拟出来的部分 | 场景走真实流程 |
| 显示：Sprite 在玩法回调中推进，客机画面停住 | 测不到 | 截图或录屏可见 |

单元测试适合验证：`set` 同值多次调用无副作用；`get` 在 `nil`、空表、有空洞的 list 等状态下返回值符合声明类型；纯函数辅助逻辑。agent 改代码时可以反复运行，不必每次开游戏。

### 规格测试

沿用 IsaacCS 的约定"先列出失败方式，再写代码"：拆分 agent 在拆分时写出每个任务的 `failure_modes` 和对应的 `tests/<mod>/<feature>_spec.lua`。测试文件不在任务的 `scope` 内，实现者只能读、不能改，测试代表的是任务要求而不是实现者的理解。

`spec.fixture` 和 `spec.patched` 只在锁定文件的来源为仓库内原创样例时可用。创意工坊 Mod 的源码不进仓库，CI 也不下载，它的规格测试不能加载原 Mod，只能按分析表定下的钩子接口为钩子表 `H` 和原 Mod 的 mod 对象打桩，测试功能文件的声明、`get`/`set` 和意图 handler。接线补丁的正确性由 `patch-apply` 和实机 E2E 验证。

### 绘制读取覆盖检查

分析阶段列出绘制和 HUD 回调可达代码读取的所有键。CI 要求其中每个键要么已声明，要么在任务文件里标为 `local_only` 并写明理由。动态拼接的键名仍会漏过，所以这项检查只减少 E2E 失败次数，不替代 E2E。

### 实机 E2E 的执行

场景运行器和比较器放在 IsaacCS 本体里，随适配开发包发布，只实现一次、所有任务共用。

1. **场景运行器 Mod**：读取 `scenarios/<feature>.lua`，在 Host 上用 `Isaac.ExecuteCommand` 执行指令，在快照点让两端导出所有已声明键的值，按 World 帧号对齐。
2. **比较器**：检查客机值与 Host 值一致（私有状态按接收者区分）；解析诊断模式日志，要求 `get` 与 `set` 抛错、客机改写已声明键的计数为零，被忽略的字段逐条说明。
3. **画面**：无法自动判断，贡献者提供客机截图或短视频，由维护者确认。

```lua
-- adapters/examplemod/scenarios/shop_ui.lua
return {
  { cmd = "giveitem c650" },
  { wait = 60 },
  { snapshot = "after-pickup" },   -- 两端各自导出已声明键的值
  { cmd = "stage 2" },
  { wait = 120 },
  { snapshot = "next-floor" },
}
```

**执行方式**

- PR 标记为 ready 时跑一次，不是每次推送都跑。审阅后改了声明或绘制代码时再跑一次。
- 贡献者在本地用 isaac-dual 在一台机器上开两个客户端运行场景，把日志附到 PR。日志带有本次加载的声明清单，`e2e-evidence` 检查将它与 PR 代码生成的清单比对，并解析比较器结果。
- 维护者用 self-hosted runner 抽查，只在审过代码、打上 `run-e2e` 标签后触发。接线任务、首次贡献者的 PR 必须抽查。
- 只改文档、任务文件、测试的 PR 豁免；改了声明、绘制代码或补丁的 PR 必须跑。
- 接线任务另加一项：不装联机层的单机下跑同一场景，确认行为与原 Mod 一致。

## 安全

仓库公开后，任何会执行 PR 代码的流程都不能拿到写权限或 secrets，也不能自动在维护者的机器上运行。

| 流程 | 触发方式 | 约束 |
| --- | --- | --- |
| `task-gate`、认领命令 | `pull_request_target`、`issue_comment` | 有写权限，因此不 checkout、不执行 PR 代码，只调用 API |
| `static`、`decl-check`、规格测试 | `pull_request` | 会执行 PR 中的 Lua 代码。来自 fork 的 PR 只有只读 token、没有 secrets，在 GitHub 托管 runner 上一次性运行 |
| 声明差异评论 | `workflow_run` | 默认分支上的脚本只读取声明产物文本，通过 GitHub API 核对当前 PR、来源仓库和提交后更新评论 |
| `patch-apply`（需要用 steamcmd 下载原 Mod） | 维护者审阅后打标签，在 self-hosted runner 上运行 | 使用 runner 上缓存的 steamcmd 登录；Actions 里不存 Steam 凭据 |
| self-hosted runner 上的实机 E2E | 维护者审阅后打 `run-e2e` 标签 | 放在虚拟机里运行，每次运行后还原；绝不对 fork PR 自动运行 |

- GitHub 托管 runner 上的 CI 不下载原 Mod。fork PR 拿不到 secrets，Steam 账号又带两步验证，不适合在 workflow 里自动登录。
- self-hosted runner 使用一个单独的、拥有游戏的 Steam 账号，不用维护者的主账号。steamcmd 的登录缓存放在虚拟机还原范围之外，或在登录完成后再做快照。
- 贡献者附上的本地 E2E 日志可以伪造，只作为证据之一。高风险 PR 由维护者复跑。
- Isaac 以 `--luadebug` 启动时 Lua 能访问 `os` 和 `io`。self-hosted runner 上的游戏不开这个参数。

## 已定事项与待定事项

### 已定

| 事项 | 决定 |
| --- | --- |
| 适配仓库可见性 | 公开 |
| IsaacCS 仓库可见性 | 公开；适配开发包作为 IsaacCS 的 GitHub Release 发布 |
| agent 认领身份 | 操作者的账号加 `agent` 标签 |
| 认领上限与过期 | 每人同时最多 2 个任务；认领 5 天没有提交时提醒，7 天自动释放 |
| 首次贡献者 | 与其他人相同，可认领 2 个任务，不限任务大小；PR 必须由维护者抽查实机 E2E |
| 场景运行器与比较器 | 放在 IsaacCS 本体，随适配开发包发布 |
| 修改原 Mod 的原则 | 补丁只做接线，逻辑放在适配文件 |
| 适配的分发方式 | 兼容 Mod 加本机补丁，发布包不含原 Mod 的文件 |
| 原 Mod 源码 | 仓库里不放；贡献者用上游工具经 steamcmd 下载到本地 |
| 补丁检查 | `patch-apply` 在 self-hosted runner 上运行，GitHub 托管 runner 不下载原 Mod |
| steamcmd 与 Steam 客户端 | 同一账号登录 steamcmd 不会把 Steam 客户端挤下线（已实测） |
| 测试副本的 Mod 文件 | 每次测试时由 `deploy` 覆盖安装，原 Mod、补丁、兼容 Mod 一起同步，不依赖 Steam 的创意工坊同步 |
| 兼容 Mod 取得原 Mod 的对象 | IsaacCS 新增 `IsaacCS.WhenModLoaded(注册名, fn)`（api 2），以 `RegisterMod` 的注册名识别原 Mod，重名时不调用；不用全局表会合，原 Mod 一侧不加登记代码 |
| 测试副本里的原 Mod | `deploy` 给复制品的文件夹名和 `metadata.xml` 的 `<name>` 加 `_test` 后缀，避免被创意工坊同步覆盖 |
| 测试放行标准 | 合并前必须通过实机 E2E，单元测试不能替代 |
| 拆分 agent 的形态 | 维护者在本地用 Claude Code 加载仓库内的 `split-mod` skill，不自建 agent，不在 GitHub Actions 中运行 |
| 拆分时的静态分析 | 只用脚本列出回调并按客机是否执行分级；客机可达代码、读取的状态和风险写法由 agent 读源码判断 |
| 创意工坊接线任务的规格用例 | 不能离线测试的失败方式用 `spec.manual(名称, "patch-apply" 或 "e2e")` 标出，由补丁检查和实机 E2E 验证；只限创意工坊 Mod 的接线任务，仓库原创样例仍写真正的用例 |
| 拆分上限与下限 | 阶段 3 沿用初始值，阶段 4 按实际任务数据调整 |

### 待定

- [ ] 首批适配的 Mod 名单。

## 实施路线

按四个阶段推进：先跑通认领与门禁的最小流程，再依次补上静态检查、拆分 agent、实机 E2E 自动化与网站。

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 560}}}%%
flowchart TB
  P1["<b>阶段 1 · 最小流程（下一步）</b><br/>任务 schema、任务文件生成 issue、/claim 等命令、task-gate、ruleset、过期释放、上游工具<br/>IsaacCS 侧实现 WhenModLoaded（api 2，按注册名识别）<br/>手工拆分 2 个 Mod 试运行；实机 E2E 与补丁检查暂由维护者手动执行"]
  P2["<b>阶段 2 · 静态检查</b><br/>static：语法、LuaCATS 类型、规格测试；decl-check：离线声明检查与清单差异评论<br/>L3 风险写法规则、规格测试框架、绘制读取覆盖检查"]
  P3["<b>阶段 3 · 拆分 agent</b><br/>回调提取 extract.py、split-mod skill（本地 Claude Code 运行）、校验扩展<br/>新拆两个创意工坊 Mod 作为示例，再用 skill 交互拆分一个更大的 Mod 验收"]
  P4["<b>阶段 4 · 实机 E2E 自动化与网站</b><br/>IsaacCS 侧：场景运行器、比较器、适配开发包发布<br/>适配仓库侧：e2e-evidence 与 patch-apply 检查、self-hosted runner、看板网站<br/>按实际任务数据调整拆分上下限"]
  P1 -->|"关口：两个 Mod 的任务完整走通从认领到合并"| P2
  P2 -->|"关口：试运行的 PR 全部通过 static 与 decl-check"| P3
  P3 -->|"关口：用 /split-mod 交互拆分的新 Mod 经维护者在检查点和 PR 审阅通过"| P4

  classDef keep fill:#e3effc,stroke:#1f6feb,stroke-width:2px,color:#000000
  class P1 keep
```

前三个阶段的实机 E2E 和补丁检查由维护者手动执行；"合并前必须通过实机 E2E"的要求从阶段 1 起就生效。需要接线的适配第一次发布给玩家之前，管理器必须先支持本机打补丁、检查与还原。
