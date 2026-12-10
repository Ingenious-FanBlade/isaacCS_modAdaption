# IsaacCS Mod 适配协作平台

仓库使用任务 YAML、GitHub Issues 和 PR 派发与审阅 IsaacCS Mod 适配工作。设计见 [设计文档](docs/design.md)。

## 认领和提交

1. 在 `status:ready` 的任务 issue 评论 `/claim`。使用 agent 时评论 `/claim agent`。
2. 创建 `task/<任务 id>-<说明>` 分支，只改 issue 所列文件。PR 正文单独一行填写 `Closes #<issue 编号>`，并填写 `Agent: yes` 或 `Agent: no`。
3. 附上验收记录。通过 `static` 与 `decl-check` 后，由维护者检查补丁和双端实机表现，再批准并 squash 合并。

认领人可用 `/unclaim`、`/request-scope <路径>`、`/request-hook <说明>`。维护者可用 `/release @用户名` 和 `/approve-scope <申请评论 id>`。批准范围时机器人创建维护 PR，合并后新范围生效。每人最多认领两个任务。没有打开合规 PR 时，认领满 5 天提醒，满 7 天释放。打开的合规 PR 暂停计时。

## 阶段 1 示例

| 示例 | 任务 | 手工验收 |
| --- | --- | --- |
| Room Tally | 一个直接适配任务 | 换房、换层后，等待同步，两端 `Rooms` 数值一致 |
| Player Card | 接线任务，随后是本地 HUD 任务 | 补丁可顺序应用，单机结果一致。联机时两端用不同角色，各自显示本地角色名 |

两个原创 Mod 位于 `examples/mods/`。`examples/solutions/` 保存试运行时提交的参考改动。初始适配文件是占位，接线补丁放在示例目录，便于真实走完认领、审阅和依赖解锁。

| 任务 | 将参考文件复制到任务范围 |
| --- | --- |
| `room-tally-counter` | `examples/solutions/room-tally/room_count.lua` → `adapters/room-tally/features/room_count.lua` |
| `player-card-wiring` | `examples/solutions/player-card/*.patch` → `patches/player-card/`，两个补丁一起提交 |
| `player-card-local-card` | `examples/solutions/player-card/local_card.lua` → `adapters/player-card/features/local_card.lua` |

`player-card-wiring` 的单机验收先禁用兼容 Mod。随后将改好的 Player Card 和 Room Tally 分别部署到 Host 与客机，启用原 Mod 的 `_test` 版和各自兼容 Mod，用同一 IsaacCS 构建运行联机。提交截图或短视频、Host/客机日志及验收步骤。

## 本地工具

需要 Python 3.12+ 和 Git。创意工坊 Mod 还需要 `steamcmd` 与拥有游戏的账号。示例 Mod 从本仓库复制，可离线使用。

```powershell
python -m pip install -r tools/requirements.txt
python tools/tasks.py
python tools/upstream.py fetch room-tally
python tools/upstream.py work room-tally
python tools/upstream.py deploy room-tally --mods-dir 'F:\host\mods' --mods-dir 'F:\client\mods' --sdk 'F:\IsaacCS\mod\sdk\isaaccs_sdk.lua'
python tools/upstream.py status
```

`fetch` 按 `upstream/<mod>.lock` 核对源码。Workshop 锁定文件用 JSON 保存 `workshop_id`、`directory`、`register_name`、`version`、`time_updated`。将 `ISAACCS_STEAM_USER` 设为 Steam 用户名。需要时设置 `ISAACCS_STEAMCMD` 为可执行文件路径。SteamCMD 首次登录会自行提示输入密码和 Steam 令牌。`fetch <mod> --update-lock` 供同步上游使用，注册名是表达式时可用 `--register-name` 记录人工确认的值。

`work <mod>` 准备原版及每个补丁的 Git 提交。提交新改动后运行 `export <mod> --name <名称>` 导出下一号补丁。`deploy` 重新准备锁定源码、打补丁，再将 `_test` 副本和兼容 Mod 安装到两个测试目录。已有的无后缀原版会通过 `disable.it` 禁用。每次测试重新部署。SDK 由 IsaacCS 本体提供，阶段 1 使用其 `mod/sdk/isaaccs_sdk.lua`，`WhenModLoaded` 需要 API 2。

可在本地忽略的 `isaaccs.local.json` 中保存 `steam_user`、`steamcmd`、`test_mods_dirs` 和 `sdk`。

## 阶段 2 检查

安装 Lua 5.4 和 Lua Language Server 3.19.2，确保命令可从 PATH 找到。Windows 可用 `--lua` 与 `--luals` 指定可执行文件。以下命令只需适配仓库，不会访问创意工坊。

```powershell
python -m pip install -r tools/phase2/requirements.txt
python tools/check_phase2.py static
python tools/check_phase2.py decl-check --base (git rev-parse origin/master)
```

- `static` 检查 Lua 语法、`debug` 库、LuaCATS 类型和规格测试。离线游戏类型定义位于 `tools/phase2/types/`。
- `decl-check` 在 Host 和客机模式分别加载适配，比较规范化声明，检查 60 KiB 的离线清单预算、64 个扩展键的合计预算、绘制读取覆盖和 mod-api 8.2 的高风险写法。清单与差异写入 `.phase2/`，GitHub Actions 也会保存完整产物，并在 PR 里更新一条中文差异评论。使用 `--output` 可改输出目录。
- SDK 使用 `tools/phase2/sdk/isaaccs_sdk.lua` 的固定 API 2 快照。它来自 IsaacCS 本机工作树，基线提交为 `cba382c5e11d09a1900740f56ede707ec64fea0f`，快照以规范化换行后的 SHA-256 固定。阶段 4 发布开发包后再切换下载来源。

绘制事实记在 `analysis/<mod>.yml` 的 `render_reads`。默认写回的 `State` 以 `mod.<name>` 覆盖读取，`EntityData` 以 `data.<name>` 覆盖读取。自定义写回可在对应任务的 `declarations[].reads` 填写事实表里的键，检查器会核实相同种类和名称的声明实际存在。本地状态在任务的 `local_only` 中按“键 → 理由”记录。接线适配可在分析表的 `offline_hooks` 中列出加载期需要的钩子名。

每个任务的规格文件返回一个接收 `spec` 的函数。为 `failure_modes` 中每条描述注册一个同名的 `spec.case`，可使用 `spec.equal` 和 `spec.game`。单功能任务使用 `tests/<mod>/<feature>_spec.lua`，其它任务用去掉 Mod 前缀、将连字符换成下划线的任务 id。仓库内原创样例可通过 `spec.fixture` 和 `spec.patched` 分别访问原始副本和应用补丁后的副本。真实 Mod 的联机行为、引擎分配的内容 ID 及创意工坊补丁仍由维护者通过实机验证。

## 阶段 3 拆分

拆分新 Mod 由维护者在本地用 Claude Code 运行 `/split-mod <mod> [--workshop-id <id>]`，流程和规则见 `.claude/skills/split-mod/`。agent 写完分析表后会停下等维护者确认，之后再写任务文件、规格测试和骨架，校验通过后开 PR。各类文件怎么读、审阅时问什么，见[拆分审阅指南](docs/split-review.md)。

```powershell
python tools/phase3/extract.py rangevis
python tools/test_phase3.py
```

- `extract.py` 读取 `fetch` 准备好的 `.upstream/<mod>/`，把回调清单写入 `.phase3/<mod>/facts.json`：`main.lua` 加载了哪些文件，每个回调注册的位置、处理函数和在客机上的分级。客机可达代码、读取的状态和风险写法由 agent 读源码判断。`.phase3/` 来自原 Mod 源码，不提交。
- 回调分级照抄 IsaacCS `mod_api.cpp` 的放行清单。IsaacCS 更新后用 `python tools/phase3/callbacks.py --isaaccs <IsaacCS 工作树>` 核对。
- `tasks.py` 同时检查分析表：接线点归属接线任务，`render_reads` 都被声明或 `local_only` 覆盖，小 Mod 拆出多个功能任务时警告。
- `test_phase3.py` 需要 Lua 5.4，Windows 可用 `--lua` 指定。
- 可选：修改 skill 后可用 `python tools/phase3/evaluate.py room-tally`（或 `player-card`）做留一法评估。它在临时副本里藏起该示例的手工拆分，用 `claude -p` 无人值守地重拆一次，再校验并与答案比较，结果写入 `.phase3/eval/`。每次运行会消耗几美元的 Claude 用量。

## 仓库初始化

将 workflow 与 `.github/CODEOWNERS` 推到默认分支，确认 CODEOWNERS 具有写权限，启用 Issues 与 GitHub Actions。默认分支推送后 `/actions` 中的 `Phase 1` 会发布任务，也可手动运行它进行同步。

```powershell
python tools/ruleset.py Ingenious-FanBlade/isaacCS_modAdaption --user Ingenious-FanBlade
```

将阶段 2 的工作流合并到默认分支并确认检查已运行后，再执行安装脚本更新 ruleset。脚本使用 `GH_TOKEN` 或已配置的 Git 凭据，启用 squash 合并和 Actions 创建范围更新 PR，并原地更新 `IsaacCS phase 1` ruleset，要求 `task-gate`、`task-schema`、`static`、`decl-check` 以及 CODEOWNER 审批。脚本还为 `phase-1.yml` 安装事件策略，允许门禁使用 `pull_request_target`。门禁只通过 API 读取 PR 信息。机器人创建范围更新 PR 后，维护者需要在 PR 里允许只读检查运行，再审核合并。
