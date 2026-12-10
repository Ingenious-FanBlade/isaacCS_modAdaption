# 规格测试的写法

规格测试由拆分 agent 写，代表任务要求，实现者只读。`python tools/check_phase2.py static` 用独立 Lua 5.4 运行它们，GitHub 上的 `static` 检查也一样。

## 文件与用例

- 路径：任务的 `scope` 里只有一个 `features/<feature>.lua` 时为 `tests/<mod>/<feature>_spec.lua`；其它任务（接线任务等）为 `tests/<mod>/<id 去掉 Mod 前缀、连字符换成下划线>_spec.lua`，如 `player-card-wiring` → `tests/player-card/wiring_spec.lua`。
- 文件返回一个接收 `spec` 的函数。
- 任务的每条 `failure_modes` 恰好对应一次 `spec.case(文字, fn)` 或 `spec.manual(文字, 方式)`，文字逐字一致。少了、多了、重复都会让 `static` 失败。
- 用例描述的是失败方式，断言写的是“没有发生这种失败”。例如失败方式“客机计数停在初值”，断言是同步后客机显示 Host 的计数。
- 用例针对接口写，不针对实现细节写：只经由骨架、钩子表和 IsaacCS 接口观察结果，实现者换一种写法仍应通过。

## 待实现的任务

拆分 PR 合并后，功能文件还是占位（只有注释和 `return false`），接线任务的补丁文件还不存在，这样的任务处于待实现状态。`static` 照常运行它的规格测试，要求用例与 `failure_modes` 一一对应，但用例失败不算错误，输出 `pending task, N of M cases fail until it is implemented`。任务实现后（占位被替换、补丁出现），用例必须全部通过。

所以规格测试按实现后的要求写，不要为了让占位状态通过而放宽断言。在占位状态下就能通过的用例只起防回归的作用（如“单机时兼容 Mod 没有改动钩子”），大部分用例应当在占位状态下失败；`static` 的输出里失败条数过少，说明规格没有约束住任务。`decl-check` 同样把待实现功能任务的 `declarations` 计入绘制读取覆盖。

## `spec` 接口

| 接口 | 说明 |
| --- | --- |
| `spec.case(name, fn)` | 运行一个用例，`fn` 抛错即失败 |
| `spec.equal(actual, wanted)` | 用 `==` 比较，不等时抛错 |
| `spec.game(options)` | 新建一个离线游戏环境，见下节。每个用例新建自己的环境，互不影响 |
| `spec.fixture` / `spec.patched` | 仅限锁定文件 `source: fixture` 的仓库原创样例：原版目录和打完全部补丁后的副本 |
| `spec.manual(name, how)` | 仅限创意工坊 Mod 的 `wiring` 任务：这条失败方式不能离线测试，由 `"patch-apply"` 或 `"e2e"` 验证 |

## `spec.game` 能模拟的范围

`tools/phase2/game.lua` 是一个很小的离线环境，只有下面这些：

| 名字 | 行为 |
| --- | --- |
| `game.env` | 加载代码用的全局表。有 `assert`、`pairs`、`math`、`string`、`table`、`utf8` 等基础库，没有 `print`、`io`、`os`、`debug` |
| `RegisterMod(name, 1)` | 返回 `{ Name = name }`，记到 `game.mods[name]` |
| `mod:AddCallback(id, fn, filter)` | 登记回调；`game:fire(id, ...)` 按登记顺序调用，参数与 `filter` 相等或 `filter` 为 `nil` 时调用 |
| `ModCallbacks.X` | 恒等于字符串 `"X"`，所以 `game:fire("MC_POST_RENDER")` |
| `Keyboard.KEY_*` | GLFW 键码 |
| `EntityType` | 原版前几种实体类型（`ENTITY_PLAYER` 到 `ENTITY_PROJECTILE`）和 `ENTITY_EFFECT`，值与游戏一致 |
| `Isaac.GetPlayer(i)` | 返回 `game.players[i + 1]`，由 `spec.game({ player = ... })` 设置第一个 |
| `Isaac.RenderText(text, ...)` | 把文字追加到 `game.text` |
| `Isaac.GetString(_, name)` | 返回 `game.translations[name]` |
| `EntityConfig.GetPlayer(type)` | 返回 `game.playerConfig[type]` |
| `Game():GetNumPlayers()` | `#game.players` |
| `include(name)` / `require(name)` | `isaaccs_sdk` 加载固定的 API 2 SDK 快照；其它名字从 `adapters/<mod>/` 加载，`include("main")` 运行骨架 |
| `game:load(path)` | 在 `game.env` 中执行任意文件，如 `spec.fixture .. "/main.lua"` |

不在表里的东西（实体、房间、`GetData`、`Sprite`、`Font`、`Input`、`SFXManager`、`Vector`、`Color` 等）都不存在。用例需要时在 `game.env` 里自己打桩，只桩出被测代码用到的部分。

## 三种写法

### 仓库原创样例（`source: fixture`）

可以加载原 Mod：`game:load(spec.fixture .. "/main.lua")` 或 `spec.patched`。示例见 `tests/room-tally/room_count_spec.lua`（Host 与客机两个环境，用桩出的 `State` 模拟一次同步）和 `tests/player-card/`。

### 创意工坊 Mod 的功能任务

源码不在仓库里，CI 也不下载，所以不能加载原 Mod。按分析表定下的钩子接口打桩，钩子的桩写成补丁里的默认实现。完整示例见 `tests/rangevis/aim_overlay_spec.lua`（State 的 `get`/`set` 往返、EntityData、客机与 Host 下钩子的不同绑定）和 `tests/restart-until-special-room/host_only_spec.lua`（只绑定钩子）。骨架大致如下：

```lua
return function(spec)
  -- 一个用例一个环境：桩出原 Mod 对象、钩子表和 IsaacCS，再运行骨架
  local function load(side)
    local game = spec.game()
    local original = game.env.RegisterMod("<注册名>", 1)
    local hooks = {}                              -- 按 analysis/<mod>.yml 的 wiring[].hook 桩出默认实现
    function hooks.getPlayer() return nil end
    original.IsaacCSHooks = hooks                 -- 直接适配的 Mod 不需要这两步
    local declared = {}
    game.env.IsaacCS = {
      api = 2, _isaaccs = { native = true },
      Declare = function() end,
      WhenModLoaded = function(name, bind)
        spec.equal(name, original.Name)
        bind(original)
      end,
      State = function(mod, name, opts) declared[name] = opts end,
      IsClient = function() return side == "client" end,
      GetLocalPlayer = function() return nil end,
    }
    game.env.include("main")
    return game, original, hooks, declared
  end

  spec.case("<失败方式>", function()
    local _, original, _, declared = load("host")
    original.score = 3                            -- Host 上原 Mod 写的状态
    local value = declared.score.get and declared.score.get() or original.score
    spec.equal(value, 3)
  end)
end
```

能测的：功能文件声明了哪些键、类型和 `rate`；`set` 把值原地写回原 Mod 闭包捕获的活表（用复制的值模拟传输，见 rangevis 示例的 `copy`）；`get` 在 `nil`、空表、有空洞的 list 下返回符合声明类型的值；`set` 同值多次调用没有副作用；意图 handler 用发起者的身体执行；功能文件把钩子换成了正确的实现。测不到的（客机上哪些回调触发、真实的 Isaac API 行为、画面）由实机 E2E 验收，不要用桩假装测到了。

### 创意工坊 Mod 的接线任务

补丁要打在原 Mod 上才能验证，CI 拿不到源码，所以每条失败方式都用 `spec.manual`：

```lua
return function(spec)
  spec.manual("补丁不能应用到锁定的源码", "patch-apply")
  spec.manual("打完补丁后单机行为与原版不同", "e2e")
end
```

`static` 的输出会列出这些条目由谁验证，维护者审阅时据此安排 `patch-apply` 和实机 E2E。仓库原创样例的接线任务仍然要写真正的用例，见 `tests/player-card/wiring_spec.lua`。
