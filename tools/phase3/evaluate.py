"""Leave-one-out evaluation of the split-mod skill on an example mod.

Copies the current working tree (tracked and untracked, not ignored) to a temporary directory outside the
repository, removes the target mod's answers from analysis/, tasks/, tests/, adapters/, patches/ and
examples/solutions/, drops Markdown lines that name the target, and runs the skill headless with a fixed
prompt. The agent's output is validated in the copy and compared with the answer. Results go to
.phase3/eval/<mod>-<time>/.
"""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml  # noqa: E402

from tasks import ROOT, UniqueKeys  # noqa: E402
from upstream import metadata, read_lock  # noqa: E402


ANSWERS = ("analysis/{mod}.yml", "tasks/{mod}", "tests/{mod}", "adapters/{mod}", "patches/{mod}",
           "examples/solutions/{mod}")
OUTPUTS = ("analysis/{mod}.yml", "tasks/{mod}", "tests/{mod}", "adapters/{mod}", "upstream/{mod}.lock")
PROMPT = """/split-mod {mod} --headless

评估环境：这是留一法评估用的独立副本，只在当前目录内工作，不要读取当前目录以外的任何仓库或目录。
python（已装好依赖）、lua5.4 和 lua-language-server 都在 PATH 上，直接运行 python tools/... 即可，不需要 --lua、--luals。
只能使用文件工具和以 python、git status、git diff、ls 开头的命令，其他命令会被拒绝。
最后输出一段报告：分类和依据、做出的假设、每个任务的预计改动行数和时长、校验结果。"""
# The agent runs without bypassing permissions: anything outside this list is denied, not prompted.
# On Windows the agent may run commands through PowerShell instead of Bash, so allow the same prefixes in both.
ALLOWED_TOOLS = ["Read", "Glob", "Grep", "Edit", "Write", "Skill", "TodoWrite"] + [
    f"{shell}({prefix}:*)" for shell in ("Bash", "PowerShell") for prefix in ("python", "git status", "git diff", "ls")]


def files(root):
    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root,
                            check=True, capture_output=True).stdout.decode("utf-8").split("\0")
    return sorted(path for path in listed if path and (root / path).is_file())


def hidden(path, mod):
    return any(path == pattern.format(mod=mod) or path.startswith(pattern.format(mod=mod) + "/")
               for pattern in ANSWERS)


def markers(mod):
    """Strings that identify the target in prose: slug, names and task ids."""
    found = {mod}
    lock = read_lock(mod)
    found.add(lock["register_name"])
    source = ROOT / "examples/mods" / mod
    if source.is_dir():
        found.add(metadata(source).findtext("name"))
    for path in (ROOT / "tasks" / mod).glob("*.yml"):
        found.add(path.stem)
    for path in (ROOT / "adapters" / mod / "features").glob("*.lua"):
        found.add(path.stem)
    return sorted(value for value in found if value)


def prepare(workspace, mod):
    names = markers(mod)
    scrubbed = []
    for path in files(ROOT):
        if hidden(path, mod) or path.startswith(".phase3/"):
            continue
        destination = workspace / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        if path.endswith(".md"):
            lines = (ROOT / path).read_text(encoding="utf-8").splitlines(keepends=True)
            kept = [line for line in lines if not any(name in line for name in names)]
            if len(kept) != len(lines):
                scrubbed.append(f"{path}: {len(lines) - len(kept)} lines")
            destination.write_text("".join(kept), encoding="utf-8", newline="")
        else:
            shutil.copy2(ROOT / path, destination)
    git = ["git", "-c", "user.name=IsaacCS Eval", "-c", "user.email=eval@localhost", "-c", "core.autocrlf=false"]
    subprocess.run([*git, "init", "--quiet"], cwd=workspace, check=True)
    subprocess.run([*git, "add", "--all"], cwd=workspace, check=True)
    subprocess.run([*git, "commit", "--quiet", "-m", "Leave-one-out baseline"], cwd=workspace, check=True)
    return names, scrubbed


def agent_env(args, tools):
    """The caller's environment minus the parent session's markers, with the check tools first on PATH."""
    # A nested Claude Code refuses to start inside another session's environment.
    env = {key: value for key, value in os.environ.items()
           if not (key == "CLAUDECODE" or key.startswith(("CLAUDE_CODE_", "CLAUDE_PID", "CLAUDE_EFFORT")))}
    tools.mkdir(exist_ok=True)
    suffix = ".exe" if os.name == "nt" else ""
    shutil.copy2(args.lua, tools / f"lua5.4{suffix}")
    path = [str(Path(args.python).parent), str(tools), str(Path(args.luals).parent)]
    env["PATH"] = os.pathsep.join([*path, env.get("PATH", "")])
    return env


def run_agent(args, workspace, output):
    prompt = PROMPT.format(mod=args.mod)
    # The prompt goes through stdin: a multi-line argument would not survive the claude.cmd wrapper on Windows.
    command = [args.claude, "-p", "--output-format", "stream-json", "--verbose", "--no-session-persistence",
               "--permission-mode", "dontAsk", "--allowedTools", ",".join(ALLOWED_TOOLS)]
    if args.model:
        command += ["--model", args.model]
    if args.max_budget_usd:
        command += ["--max-budget-usd", str(args.max_budget_usd)]
    started = time.monotonic()
    with (output / "transcript.jsonl").open("wb") as transcript:
        result = subprocess.run(command, cwd=workspace, stdout=transcript, stderr=subprocess.PIPE,
                                input=prompt.encode("utf-8"), env=agent_env(args, workspace.parent / (
                                    workspace.name + "-tools")), timeout=args.timeout * 60)
    (output / "agent-stderr.txt").write_bytes(result.stderr)
    summary = {"exit_code": result.returncode, "wall_seconds": round(time.monotonic() - started)}
    for line in (output / "transcript.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "result":
            summary.update({key: event.get(key) for key in ("subtype", "num_turns", "total_cost_usd", "duration_ms")})
            (output / "agent-report.md").write_text(event.get("result") or "", encoding="utf-8")
    return summary


def normalized(path):
    path = path.replace("\\\\", "/").replace("\\", "/").lower()
    drive = re.match(r"/([a-z])/", path)
    return f"{drive[1]}:/{path[3:]}" if drive else path


def leaks(output, allowed):
    """Paths into the source repository that the agent touched, other than the tool directories we passed."""
    text = (output / "transcript.jsonl").read_text(encoding="utf-8", errors="replace")
    name = re.escape(ROOT.name)
    allowed = [normalized(str(item)) for item in allowed]
    hits = set()
    for match in re.finditer(r"(?:[A-Za-z]:|/[A-Za-z])[\\/][^\s\"'`]*?" + name + r"[^\s\"'`]*", text, re.I):
        value = normalized(match.group(0))
        if not any(value.startswith(item) for item in allowed):
            hits.add(value)
    return sorted(hits)


def validate(args, workspace):
    checks = {"tasks": [args.python, "tools/tasks.py"],
              "static": [args.python, "tools/check_phase2.py", "static", "--lua", args.lua, "--luals", args.luals],
              "decl-check": [args.python, "tools/check_phase2.py", "decl-check", "--lua", args.lua]}
    results = {}
    for name, command in checks.items():
        result = subprocess.run(command, cwd=workspace, capture_output=True, timeout=600)
        results[name] = {"ok": result.returncode == 0,
                         "output": (result.stdout + result.stderr).decode("utf-8", errors="replace")[-4000:]}
    return results


def load_split(root, mod):
    def read(path):
        return yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeys) if path.is_file() else None
    analysis = read(root / "analysis" / f"{mod}.yml") or {}
    tasks = [read(path) for path in sorted((root / "tasks" / mod).glob("*.yml"))]
    return analysis, [task for task in tasks if isinstance(task, dict)]


def compare(answer, produced):
    (a_analysis, a_tasks), (p_analysis, p_tasks) = answer, produced

    def keys(analysis, name):
        return set(analysis.get(name) or [])

    def hooks(analysis):
        return {point.get("hook", point.get("implementation", "")).split("(")[0]
                for point in analysis.get("wiring") or []}

    def declarations(tasks):
        return {(entry["kind"], entry["name"]) for task in tasks for entry in task.get("declarations", [])}

    def local(tasks):
        return {key for task in tasks for key in task.get("local_only", {})}

    def kinds(tasks):
        return sorted(task.get("kind") for task in tasks)

    def dependencies(tasks):
        # Ids are a naming choice; compare which kind of task waits on which.
        kind = {task.get("id"): task.get("kind") for task in tasks}
        return sorted([task.get("kind"), sorted(kind.get(item, "?") for item in task.get("depends_on", []))]
                      for task in tasks)

    rows = [
        ("分类", a_analysis.get("classification"), p_analysis.get("classification")),
        ("任务种类", kinds(a_tasks), kinds(p_tasks)),
        ("render_reads", sorted(keys(a_analysis, "render_reads")), sorted(keys(p_analysis, "render_reads"))),
        ("接线点数", len(a_analysis.get("wiring") or []), len(p_analysis.get("wiring") or [])),
        ("钩子", sorted(hooks(a_analysis)), sorted(hooks(p_analysis))),
        ("offline_hooks", sorted(keys(a_analysis, "offline_hooks")), sorted(keys(p_analysis, "offline_hooks"))),
        ("声明", sorted(map(list, declarations(a_tasks))), sorted(map(list, declarations(p_tasks)))),
        ("local_only", sorted(local(a_tasks)), sorted(local(p_tasks))),
        ("失败方式条数", sum(len(t["failure_modes"]) for t in a_tasks),
         sum(len(t.get("failure_modes", [])) for t in p_tasks)),
        ("依赖（按任务种类）", dependencies(a_tasks), dependencies(p_tasks)),
        ("任务 id", sorted(t["id"] for t in a_tasks), sorted(t.get("id") for t in p_tasks)),
    ]
    return [{"item": item, "answer": a, "produced": p, "match": a == p} for item, a, p in rows]


def report(output, mod, summary, scrubbed, leaked, checks, rows, changed):
    lines = [f"# 留一法评估：{mod}", "", f"时间：{output.name}", ""]
    lines += ["## agent", "", "| 项 | 值 |", "| --- | --- |"]
    lines += [f"| {key} | {value} |" for key, value in summary.items()]
    lines += ["", "## 隔离", "", f"隐去的 Markdown 行：{'; '.join(scrubbed) or '无'}",
              f"transcript 中出现的源仓库路径（工具路径除外）：{', '.join(leaked) or '无'}", ""]
    lines += ["## 校验", "", "| 检查 | 结果 |", "| --- | --- |"]
    lines += [f"| {name} | {'通过' if result['ok'] else '失败'} |" for name, result in checks.items()]
    lines += ["", "## 与手工拆分比较", "", "| 项 | 手工 | agent | 一致 |", "| --- | --- | --- | --- |"]
    for row in rows:
        lines.append(f"| {row['item']} | `{json.dumps(row['answer'], ensure_ascii=False)}` | "
                     f"`{json.dumps(row['produced'], ensure_ascii=False)}` | {'是' if row['match'] else '否'} |")
    lines += ["", "## agent 改动的文件", "", *[f"- `{path}`" for path in changed], ""]
    for name, result in checks.items():
        if not result["ok"]:
            lines += [f"### {name} 输出", "", "```", result["output"].strip(), "```", ""]
    (output / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mod")
    parser.add_argument("--claude", default=shutil.which("claude") or "claude")
    parser.add_argument("--model")
    parser.add_argument("--max-budget-usd", type=float)
    parser.add_argument("--timeout", type=int, default=90, help="minutes")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--lua", default="lua5.4")
    parser.add_argument("--luals", default="lua-language-server")
    parser.add_argument("--keep", action="store_true", help="keep the temporary copy")
    args = parser.parse_args()
    if read_lock(args.mod).get("source") != "fixture" or not (ROOT / "tasks" / args.mod).is_dir():
        parser.error("leave-one-out needs an example mod with a fixture lock and a manual split")
    args.python, args.lua, args.luals = (str(Path(shutil.which(value) or value).resolve())
                                         for value in (args.python, args.lua, args.luals))
    output = ROOT / ".phase3/eval" / f"{args.mod}-{datetime.now():%Y%m%d-%H%M%S}"
    output.mkdir(parents=True)
    workspace = Path(tempfile.mkdtemp(prefix=f"isaaccs-eval-{args.mod}-"))
    try:
        names, scrubbed = prepare(workspace, args.mod)
        (output / "prompt.txt").write_text(PROMPT.format(mod=args.mod), encoding="utf-8")
        summary = run_agent(args, workspace, output)
        changed = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=workspace,
                                 capture_output=True, check=True).stdout.decode("utf-8").splitlines()
        for pattern in OUTPUTS:
            source = workspace / pattern.format(mod=args.mod)
            target = output / "produced" / pattern.format(mod=args.mod)
            if source.is_dir():
                shutil.copytree(source, target)
            elif source.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        checks = validate(args, workspace)
        rows = compare(load_split(ROOT, args.mod), load_split(workspace, args.mod))
        leaked = leaks(output, [Path(args.python).parent.parent, Path(args.lua).parent, Path(args.luals).parent.parent])
        (output / "result.json").write_text(json.dumps(
            {"mod": args.mod, "agent": summary, "markers": names, "scrubbed": scrubbed, "leaks": leaked,
             "checks": {name: result["ok"] for name, result in checks.items()}, "comparison": rows,
             "changed": changed}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report(output, args.mod, summary, scrubbed, leaked, checks, rows, changed)
    finally:
        shutil.rmtree(workspace.parent / (workspace.name + "-tools"), ignore_errors=True)
        if args.keep:
            print(f"workspace: {workspace}")
        else:
            shutil.rmtree(workspace, ignore_errors=True)
    print(output / "report.md")


if __name__ == "__main__":
    main()
