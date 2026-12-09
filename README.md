# IsaacCS Mod 适配协作平台

仓库使用任务 YAML、GitHub Issues 和 PR 派发与审阅 IsaacCS Mod 适配工作。设计见 [设计文档](docs/design.md)。

## 认领和提交

1. 在 `status:ready` 的任务 issue 评论 `/claim`。使用 agent 时评论 `/claim agent`。
2. 创建 `task/<任务 id>-<说明>` 分支，只改 issue 所列文件。PR 正文单独一行填写 `Closes #<issue 编号>`，并填写 `Agent: yes` 或 `Agent: no`。
3. 附上验收记录。阶段 1 由维护者检查补丁和双端实机表现，再批准并 squash 合并。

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

## 仓库初始化

将 workflow 与 `.github/CODEOWNERS` 推到默认分支，确认 CODEOWNERS 具有写权限，启用 Issues 与 GitHub Actions。默认分支推送后 `/actions` 中的 `Phase 1` 会发布任务，也可手动运行它进行同步。

```powershell
python tools/ruleset.py Ingenious-FanBlade/isaacCS_modAdaption --user Ingenious-FanBlade
```

安装脚本使用 `GH_TOKEN` 或已配置的 Git 凭据。它启用 squash 合并、启用 Actions 创建范围更新 PR，并安装 `IsaacCS phase 1` ruleset，要求 `task-gate`、`task-schema` 以及 CODEOWNER 审批。脚本还为 `phase-1.yml` 安装事件策略，允许门禁使用 `pull_request_target`。门禁只通过 API 读取 PR 信息。机器人创建范围更新 PR 后，维护者需要在 PR 里允许只读检查运行，再审核合并。阶段 2–4 的检查随对应工作流上线后加入 ruleset。
