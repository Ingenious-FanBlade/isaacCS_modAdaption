---
name: split-mod
description: 把一个 Isaac Mod 拆成 IsaacCS 适配任务：下载锁定源码、提取事实、写分析表并等维护者确认、写任务文件、规格测试和骨架、校验后提交 PR。用法 /split-mod <mod> [--workshop-id <id>] [--headless]。在本仓库拆分新 Mod、重拆已有 Mod 或评估拆分质量时使用。
---

# 拆分 Mod

参数：`<mod>` 是 Mod 的 slug（小写字母、数字、连字符），新 Mod 另给创意工坊 ID。`--headless` 只用于可选的留一法评估（`tools/phase3/evaluate.py`）：跳过人工检查点，不建分支、不提交、不开 PR。

规则都在 `references/rules.md`，规格测试的写法在 `references/spec-guide.md`，联机接口以 `references/mod-api.md`（IsaacCS `docs/mod-api.md` 的固定快照）为准。阶段 1 留下的两个示例和阶段 3 校准时拆分的两个创意工坊 Mod：

| 示例 | 分类 | 看哪些文件 |
| --- | --- | --- |
| `room-tally` | 直接适配 | `analysis/room-tally.yml`、`tasks/room-tally/`、`tests/room-tally/`、`adapters/room-tally/` |
| `player-card` | 接线 | `analysis/player-card.yml`、`tasks/player-card/`、`tests/player-card/`、`adapters/player-card/` |
| `restart-until-special-room` | 接线（创意工坊，绘制回调里夹带玩法逻辑） | `analysis/`、`tasks/`、`tests/`、`adapters/` 下同名文件 |
| `rangevis` | 接线（创意工坊，暴露 local 状态、EntityData、两种显示模式） | 同上 |

工具用仓库的 Python 环境运行（`tools/requirements.txt` 和 `tools/phase2/requirements.txt`）。`static` 还需要 Lua 5.4 和 Lua Language Server，路径不在 PATH 上时用 `--lua`、`--luals` 指定。

## 流程

### 1. 取得源码

- 已有锁定文件：`python tools/upstream.py fetch <mod>`。
- 新的创意工坊 Mod：`python tools/upstream.py fetch <mod> --update-lock --workshop-id <id>`，生成 `upstream/<mod>.lock`。
- SteamCMD 没有登录缓存时会报错。不要尝试输入密码，请维护者在终端运行 `python tools/upstream.py login` 后重试。
- 注册名不是字符串字面量时，`fetch` 要求 `--register-name`。在源码里找到 `RegisterMod` 第一个参数的取值，把依据交给维护者确认后再补。

源码在 `.upstream/<mod>/`。它不进仓库，也不要把其中任何片段写进仓库文件或 PR 描述。

### 2. 列出回调

运行 `python tools/phase3/extract.py <mod>`，结果在 `.phase3/<mod>/facts.json`。脚本只做回调分级这一件事：哪些回调在客机执行是 IsaacCS 的规定，源码里看不出来，漏掉一个就会分错整个 Mod。

| 字段 | 内容 |
| --- | --- |
| `files` | Lua 文件及是否从 `main.lua` 经字面量 include 加载。`loaded: false` 的文件不会运行；`loaded: null` 表示有动态 include，所有文件都要看 |
| `callbacks` | 每个注册：位置 `site`、回调名、分级 `tier`、处理函数位置 `handlers`、过滤参数 `filter` |

`tier` 的含义见 `references/rules.md` 的“回调分级”：`display`、`hud`、`menu`、`audio`、`imgui` 在客机执行，`host` 只在 Host 执行，`unknown` 是运行时才算出的回调 ID，要回源码确定。`handlers` 为空时 `handler_expression` 是处理函数的原表达式，要自己在源码里找到它。

### 3. 读源码，写分析表

其余事实由你从 `.upstream/<mod>/` 的源码整理，判定标准在 `references/rules.md`：

1. 从客机执行的回调的处理函数出发，顺着调用链读，列出客机可达的函数，每个带 `文件:行号`。不通读整个 Mod；Mod 较大时让子 agent 按回调分头读。
2. 记下客机可达代码读取的 Mod 状态（`mod.*`、`GetData()`、Mod 自己的全局表、文件级 local），再到 Host 回调里找它们的写入位置。没有任何回调写入的常量和加载期配置不算。
3. 按判定表找接线点：客机可达代码里的玩法副作用、写状态、取固定玩家；Host 回调里的原始键盘输入、推进自建 Sprite、修改配置表。判断看 API 的实际作用，包括 REPENTOGON 新增的接口，不要只认常见函数名。
4. 在源码里搜索锁定文件的 `directory`、`metadata.xml` 的 `<directory>` 和 `luamod`，记下出现的位置和用途。

容易看漏的地方：

- 同一个函数在 `if` 分支里按模式定义两次（如 rangevis 的 `mod:drawLine`），要按实际注册的那一支判断。
- 经表传递或动态拼接的处理函数和键名。
- ImGui 的回调和元素回调在客机也执行。
- `if REPENTOGON then … else … end` 的回退分支在联机时不会执行。

然后按 `references/rules.md` 分类、整理功能清单、判定接线点并定下钩子，写 `analysis/<mod>.yml`（格式见 `schemas/analysis.schema.json`）。

### 4. 检查点：等维护者确认

分类错了，后面的任务都要重拆，所以先停下。向维护者列出：

- 分类和依据，引用源码位置（`文件:行号`）；
- 客机可达的函数清单，以及它们读取的状态和 Host 上的写入位置，供维护者抽查；
- 功能清单，每个功能拟拆成哪个任务；
- 接线点、钩子签名和默认实现；
- 每个绘制读取的键（写进 `render_reads`）拟声明还是 `local_only`，理由；
- 已知限制、目录名引用，以及需要维护者决定的事（注册名、是否 `needs-upstream`）。

得到确认或修改意见后再继续。`--headless` 时跳过这一步，把做出的假设写进最后的报告。

### 5. 写任务、规格测试和骨架

- `tasks/<mod>/<id>.yml`：按 `references/rules.md` 的拆分规则，格式见 `schemas/task.schema.json`。
- `tests/<mod>/<name>_spec.lua`：每条 `failure_modes` 一个用例，按 `references/spec-guide.md` 写。
- 骨架：`adapters/<mod>/main.lua`、`adapters/<mod>/metadata.xml`、每个功能任务一个 `adapters/<mod>/features/<feature>.lua` 占位文件，模板见 `references/rules.md`。

### 6. 校验

依次运行，按报错修正后重跑，直到全部通过：

```
python tools/tasks.py
python tools/check_phase2.py static
python tools/check_phase2.py decl-check
```

拆分后的任务都处于待实现状态：`static` 对它们的规格测试输出 `pending task, N of M cases fail ...`，用例失败不算错误，但用例要与 `failure_modes` 一一对应；`decl-check` 把待实现功能任务的 `declarations` 计入覆盖，原 Mod 在功能实现前保持未声明。检查 `static` 输出的失败条数：大部分用例应当在占位状态下失败，见 `references/spec-guide.md`。

`tasks.py` 的警告要么修正，要么在报告里说明理由。改动行数和人工时长无法机械检查，在报告里给出估计。

### 7. 提交

- 交互运行时：建分支 `split/<mod>`，提交 `analysis/`、`tasks/`、`tests/`、`adapters/<mod>/` 和 `upstream/<mod>.lock`，开 PR。PR 是维护者 PR，不写 `Closes`。描述里写分类依据、检查点的确认结果、校验输出、每个任务的预计行数和时长、待维护者决定的事。
- `--headless` 时：不建分支、不提交，最后输出一段报告，内容同上。

## 不要做的事

- 不改 `tools/`、`.github/`、`schemas/`、`docs/` 和本 skill；发现工具问题时写进报告。
- 不提交 `.upstream/`、`.phase3/`、`work/`，也不把原 Mod 的代码复制进仓库。补丁由接线任务产出，不在拆分 PR 里。
- 不替维护者决定注册名、`needs-upstream` 这类事，列出依据交给维护者。
