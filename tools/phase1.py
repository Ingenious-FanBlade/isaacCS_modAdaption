"""GitHub issue lifecycle and task gate. Run only from the trusted workflow revision."""

import base64
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import yaml

from github_api import APIError, GitHub
from tasks import read_tasks


BOT = "github-actions[bot]"
STATES = ("blocked", "ready", "claimed", "in-review", "done")
ACTIVE = ("claimed", "in-review")
LABELS = {"task": "5319e7", "agent": "7057ff", "request:scope": "fbca04", "request:hook": "fbca04",
          **{f"status:{state}": color for state, color in zip(STATES, (
              "b60205", "0e8a16", "1d76db", "fbca04", "0e8a16"), strict=True)}}
MARKER = re.compile(r"^<!-- isaaccs-task: (\{[^\n]+\}) -->", re.M)
BRANCH = re.compile(r"task/([a-z0-9-]+)-([a-zA-Z0-9][a-zA-Z0-9_.-]*)\Z")
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+"
                     r"(?:[\w.-]+/[\w.-]+)?#([0-9]+)\b", re.I)
TASK_LINK = re.compile(r"^Closes +#([1-9][0-9]*)[ \t]*$", re.M)
APPROVAL_BRANCH = re.compile(r"phase1/scope-([0-9]+)\Z")


def utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def label_names(issue):
    return {label["name"] for label in issue["labels"]}


def state(issue):
    states = label_names(issue) & {f"status:{value}" for value in STATES}
    return next(iter(states)).removeprefix("status:") if len(states) == 1 else None


def marker(issue):
    if "pull_request" in issue or issue["user"]["login"] != BOT:
        return None
    match = MARKER.search(issue.get("body") or "")
    return json.loads(match[1]) if match else None


def owner(issue):
    assignees = issue["assignees"]
    return assignees[0]["login"].casefold() if len(assignees) == 1 else None


def body(task, meta):
    lines = ["<!-- isaaccs-task: " + json.dumps(meta, separators=(",", ":")) + " -->",
             "", f"任务定义 `{task['path']}`", "", "### 文件范围", ""]
    lines.extend(f"- `{path}`" for path in task["scope"])
    dependencies = ", ".join(f"`{value}`" for value in task["depends_on"]) or "无"
    lines.extend(["", f"依赖 {dependencies}", "", "### 验收", ""])
    lines.extend(f"- `{trigger}`" for trigger in task["acceptance"]["trigger"])
    lines.extend(["", task["acceptance"]["expect"], "", "### 失败方式", ""])
    lines.extend(f"- {mode}" for mode in task["failure_modes"])
    lines.extend(["", "评论 `/claim` 认领。使用 agent 时请评论 `/claim agent`。"])
    return "\n".join(lines)


class Phase1:
    def __init__(self, api, branch, now=None):
        self.api = api
        self.branch = branch
        self.now = now or datetime.now(timezone.utc)
        self.revision = api.request("GET", f"/git/ref/heads/{quote(branch, safe='')}")["object"]["sha"]
        tree = api.request("GET", f"/git/trees/{self.revision}?recursive=1")
        if tree["truncated"]:
            raise ValueError("Git tree is truncated")
        sources = {item["path"]: api.file(item["path"], self.revision)[0] for item in tree["tree"]
                   if item["type"] == "blob" and item["path"].startswith("tasks/")
                   and item["path"].endswith(".yml")}
        self.tasks = read_tasks(sources)
        self.issues = {}
        for issue in api.pages("/issues?state=all&labels=task"):
            meta = marker(issue)
            if meta is None:
                continue
            if meta["id"] in self.issues:
                raise ValueError(f"Duplicate managed issue for {meta['id']}")
            self.issues[meta["id"]] = issue

    def ready(self, task):
        return all(dep in self.issues and state(self.issues[dep]) == "done" for dep in task["depends_on"])

    def update(self, task, issue, new_state, *, meta=None, assignees=None, agent=None, closed=False):
        labels = label_names(issue) if issue else set()
        labels -= {f"status:{value}" for value in STATES}
        labels.update({"task", f"status:{new_state}"})
        if agent is True:
            labels.add("agent")
        if agent is False:
            labels.discard("agent")
        if assignees is None:
            assignees = [user["login"] for user in issue["assignees"]] if issue else []
        data = {"title": f"[{task['mod']}] {task['id']}",
                "body": body(task, meta if meta is not None else {"id": task["id"]}),
                "labels": sorted(labels), "assignees": assignees}
        if issue:
            data["state"] = "closed" if closed else "open"
            if all(data[key] == issue[key] for key in ("title", "body", "state")) and (
                    labels == label_names(issue) and assignees == [user["login"] for user in issue["assignees"]]):
                return issue
            result = self.api.request("PATCH", f"/issues/{issue['number']}", data)
        else:
            result = self.api.request("POST", "/issues", data)
        self.issues[task["id"]] = result
        return result

    def comment(self, number, message):
        self.api.request("POST", f"/issues/{number}/comments", {"body": message})

    def maintainer(self, login):
        try:
            result = self.api.request("GET", f"/collaborators/{quote(login, safe='')}/permission")
        except APIError as error:
            if error.status != 404:
                raise
            return False
        return result["permission"] in {"admin", "maintain"} or result["role_name"] in {"admin", "maintain"}

    def sync(self):
        existing = {label["name"] for label in self.api.pages("/labels")}
        for name, color in LABELS.items():
            if name not in existing:
                self.api.request("POST", "/labels", {"name": name, "color": color})
        for task_id, issue in list(self.issues.items()):
            task = self.tasks.get(task_id)
            if task and task.get("status") != "needs-upstream":
                continue
            if state(issue) in ACTIVE:
                raise ValueError(f"Release active task {task_id} before retiring it")
            if issue["state"] != "closed":
                self.api.request("PATCH", f"/issues/{issue['number']}", {"state": "closed"})
        for task_id, task in self.tasks.items():
            if task.get("status") == "needs-upstream":
                continue
            issue = self.issues.get(task_id)
            current = state(issue) if issue else None
            if current in (*ACTIVE, "done"):
                self.update(task, issue, current, meta=marker(issue), closed=current == "done")
            else:
                self.update(task, issue, "ready" if self.ready(task) else "blocked")

    def unlock(self):
        for task_id, task in self.tasks.items():
            issue = self.issues.get(task_id)
            if issue and state(issue) == "blocked" and task.get("status") != "needs-upstream" and self.ready(task):
                self.update(task, issue, "ready")

    def release(self, task, issue):
        review = marker(issue).get("pr")
        if review:
            pr = self.api.request("GET", f"/pulls/{review}")
            if pr.get("merged"):
                self.finish(task, issue)
                return "PR 已合并，任务已完成。"
            if pr["state"] == "open":
                self.status(pr, "failure", "Task assignment released")
                self.api.request("PATCH", f"/pulls/{review}", {"state": "closed"})
        self.update(task, issue, "ready" if self.ready(task) else "blocked", assignees=[], agent=False)
        return "任务已释放。"

    def claim(self, task, issue, user, agent, created_at):
        if state(issue) != "ready" or issue["assignees"] or not self.ready(task):
            return "任务当前不可认领或已有认领人。"
        claimed = [(self.tasks.get(task_id), other) for task_id, other in self.issues.items()
                   if state(other) in ACTIVE]
        if sum(owner(other) == user.casefold() for _, other in claimed) >= 2:
            return "你已认领两个任务。"
        if any(path.startswith("patches/") for path in task["scope"]) and any(
                active and active["mod"] == task["mod"] and
                any(path.startswith("patches/") for path in active["scope"]) for active, _ in claimed):
            return "该 Mod 已有一个进行中的补丁任务。"
        meta = {"id": task["id"], "claimed_at": created_at}
        change = self.update(task, issue, "claimed", meta=meta, assignees=[user], agent=agent)
        if owner(change) != user.casefold():
            self.update(task, change, "ready", assignees=[], agent=False)
            return "GitHub 未写入指派人，任务仍可认领。请维护者检查仓库的指派权限。"
        deadline = (utc(created_at) + timedelta(days=7)).strftime("%Y-%m-%d %H:%M UTC")
        return f"已认领，打开合规 PR 前的截止时间为 {deadline}。"

    def approve_scope(self, task, issue, request_id):
        request = self.api.request("GET", f"/issues/comments/{request_id}")
        match = re.fullmatch(r"/request-scope\s+(\S+)", request["body"].strip())
        if (request["issue_url"] != issue["url"] or not match or state(issue) not in ACTIVE
                or request["user"]["login"].casefold() != owner(issue)
                or utc(request["created_at"]) < utc(marker(issue)["claimed_at"])):
            return "该评论不是当前认领人的范围申请。"
        path = match[1]
        if path in task["scope"]:
            return "该文件已在任务范围内。"
        sources = {item["path"]: self.api.file(item["path"], self.revision)[0] for item in self.tasks.values()}
        file = task["path"]
        updated = yaml.safe_load(sources[file])
        updated["scope"].append(path)
        sources[file] = yaml.safe_dump(updated, sort_keys=False, allow_unicode=True)
        try:
            read_tasks(sources)
        except ValueError as error:
            return f"申请范围无效：{error}"
        branch = f"phase1/scope-{request_id}"
        encoded = quote(branch, safe="")
        for pr in self.api.pages(f"/pulls?state=open&head={self.api.repo.split('/')[0]}:{encoded}"):
            self.gate({"number": pr["number"]})
            return f"范围更新 PR 已打开：{pr['html_url']}"
        try:
            self.api.request("GET", f"/git/ref/heads/{encoded}")
        except APIError as error:
            if error.status != 404:
                raise
            self.api.request("POST", "/git/refs", {"ref": f"refs/heads/{branch}", "sha": self.revision})
        previous, sha = self.api.file(file, branch)
        if previous != sources[file]:
            self.api.request("PUT", f"/contents/{quote(file)}", {
                "message": f"Expand scope of {task['id']}", "sha": sha, "branch": branch,
                "content": base64.b64encode(sources[file].encode()).decode()})
        comparison = self.api.request("GET", f"/compare/{self.revision}...{encoded}")
        if [item["filename"] for item in comparison["files"]] != [file]:
            return "范围更新分支有其他改动，请维护者检查该分支。"
        pr = self.api.request("POST", "/pulls", {"head": branch, "base": self.branch,
                              "title": f"Expand scope of {task['id']}",
                              "body": f"Approved scope request for issue #{issue['number']}."})
        # PRs created with GITHUB_TOKEN can require approval before Actions starts.
        self.gate({"number": pr["number"]})
        return f"范围更新 PR 已打开，合并后生效：{pr['html_url']}"

    def command(self, event):
        comment = event["comment"]
        lines = comment["body"].strip().split(maxsplit=1)
        if not lines or event["issue"].get("pull_request"):
            return
        command, arg = lines[0], lines[1] if len(lines) > 1 else ""
        number = event["issue"]["number"]
        issue = next((item for item in self.issues.values() if item["number"] == number), None)
        if not issue or issue["state"] != "open":
            return
        task = self.tasks.get(marker(issue)["id"])
        if not task or task.get("status") == "needs-upstream":
            return
        login = comment["user"]["login"]
        if command == "/claim" and arg in ("", "agent"):
            result = self.claim(task, issue, login, arg == "agent", comment["created_at"])
        elif command == "/unclaim" and not arg:
            result = (self.release(task, issue) if state(issue) == "claimed" and owner(issue) == login.casefold()
                      else "只有认领人能释放尚未进入审阅的任务。")
        elif command == "/release" and re.fullmatch(r"@[a-zA-Z0-9-]+", arg):
            result = (self.release(task, issue) if self.maintainer(login) and owner(issue) == arg[1:].casefold()
                      else "只有维护者能释放指定用户当前认领的任务。")
        elif command in {"/request-scope", "/request-hook"} and arg:
            if owner(issue) != login.casefold() or state(issue) not in ACTIVE:
                result = "只有当前认领人能提交申请。"
            else:
                label = "request:" + command.removeprefix("/request-")
                if command == "/request-scope" and not re.fullmatch(r"\S+", arg):
                    result = "请提供一个仓库相对路径。"
                else:
                    self.api.request("POST", f"/issues/{number}/labels", {"labels": [label]})
                    result = (f"范围申请已记录。维护者可用 `/approve-scope {comment['id']}` 审批。"
                              if command == "/request-scope" else "已加入此 Mod 的接线待办。")
        elif command == "/approve-scope" and re.fullmatch(r"[0-9]+", arg):
            result = (self.approve_scope(task, issue, arg) if self.maintainer(login)
                      else "只有维护者能批准范围申请。")
        else:
            return
        self.comment(number, result)

    def status(self, pr, value, description):
        self.api.request("POST", f"/statuses/{pr['head']['sha']}", {
            "state": value, "context": "task-gate", "description": description,
            "target_url": pr["html_url"]})

    def finish(self, task, issue):
        self.update(task, issue, "done", meta=marker(issue), closed=True)
        self.unlock()

    def close_review(self, pr):
        for task_id, issue in self.issues.items():
            meta = marker(issue)
            if state(issue) == "in-review" and meta.get("pr") == pr["number"]:
                task = self.tasks[task_id]
                if pr.get("merged"):
                    self.finish(task, issue)
                else:
                    meta.pop("pr")
                    started = utc(meta.pop("review_since", meta["claimed_at"]))
                    ended = utc(pr["closed_at"]) if pr.get("closed_at") else self.now
                    meta["paused_seconds"] = meta.get("paused_seconds", 0) + max(0, int((ended - started).total_seconds()))
                    self.update(task, issue, "claimed", meta=meta)
                return

    def gate(self, event):
        number = event["number"]
        pr = self.api.request("GET", f"/pulls/{number}")
        if pr["base"]["ref"] != self.branch:
            return
        if pr["state"] == "closed":
            self.close_review(pr)
            return
        self.status(pr, "pending", "Validating task assignment and file scope")
        errors = []
        task, issue = None, None
        ref = pr["head"]["ref"]
        login = pr["user"]["login"]
        text = pr.get("body") or ""
        if ref.startswith("task/"):
            links = TASK_LINK.findall(text)
            if len(links) == 1 and CLOSING.findall(text) == links:
                issue = next((item for item in self.issues.values() if str(item["number"]) == links[0]), None)
            if issue:
                task_id = marker(issue)["id"]
                task = self.tasks.get(task_id)
                prefix = f"task/{task_id}-"
                matching_ids = [key for key in self.tasks if ref.startswith(f"task/{key}-")]
                if not matching_ids or max(matching_ids, key=len) != task_id or not BRANCH.fullmatch(ref):
                    errors.append(f"Use branch `{prefix}<description>`.")
            if not task or task.get("status") == "needs-upstream":
                errors.append("Add exactly one `Closes #<issue>` line for a published task.")
            else:
                if owner(issue) != login.casefold():
                    errors.append("PR author must be the task's sole assignee.")
                if (state(issue) not in ACTIVE or issue["state"] != "open" or not self.ready(task)
                        or marker(issue).get("pr") not in (None, number)):
                    errors.append("Task must be active with dependencies done and no other PR under review.")
                changes = list(self.api.pages(f"/pulls/{number}/files"))
                if len(changes) != pr["changed_files"]:
                    errors.append("GitHub did not return the entire PR file list.")
                for item in changes:
                    for path in (item["filename"], item.get("previous_filename")):
                        if path and path not in task["scope"]:
                            errors.append(f"Out of scope: `{path}`")
                if sum(item["changes"] for item in changes) > 300:
                    errors.append("Task PR exceeds 300 changed lines. Ask a maintainer to resplit the task.")
        else:
            approval = APPROVAL_BRANCH.fullmatch(ref) if login == BOT else None
            bot_scope = (approval and pr["head"]["repo"] and
                         pr["head"]["repo"]["full_name"].casefold() == self.api.repo.casefold())
            if bot_scope:
                request = self.api.request("GET", f"/issues/comments/{approval[1]}")
                task_definition = next((self.tasks.get(marker(item)["id"]) for item in self.issues.values()
                                        if item["url"] == request["issue_url"]), None)
                files = list(self.api.pages(f"/pulls/{number}/files"))
                if (not task_definition or len(files) != 1 or pr["changed_files"] != 1 or
                        files[0]["filename"] != task_definition["path"] or files[0]["status"] != "modified"):
                    errors.append("The scope approval PR must modify only the linked task definition.")
            if not bot_scope and not self.maintainer(login):
                errors.append("Use `task/<id>-<description>` and link the issue you claimed.")
            if CLOSING.search(text):
                errors.append("Maintenance PRs do not close task issues. Use a reference without a closing keyword.")
        latest = self.api.request("GET", f"/pulls/{number}")
        if latest["state"] != "open" or any(pr[key] != latest[key] for key in ("body", "head", "base")):
            return  # A later event will evaluate the new version.
        if errors:
            self.status(pr, "failure", "Task gate rejected this PR")
            self.comment(number, "task-gate rejected this PR.\n\n" + "\n".join(f"- {error}" for error in errors[:30]))
            self.api.request("PATCH", f"/pulls/{number}", {"state": "closed"})
            self.close_review(pr)
            raise ValueError("Task gate rejected this PR")
        if task:
            meta = marker(issue)
            meta["pr"] = number
            meta.setdefault("review_since", self.now.isoformat())
            self.update(task, issue, "in-review", meta=meta)
            if "agent" in label_names(issue) or re.search(r"^Agent: yes[ \t]*$", text, re.I | re.M):
                self.api.request("POST", f"/issues/{number}/labels", {"labels": ["agent"]})
        self.status(pr, "success", "Task gate passed")

    def expire(self):
        for task_id, issue in list(self.issues.items()):
            task = self.tasks.get(task_id)
            if not task or state(issue) not in ACTIVE:
                continue
            meta = marker(issue)
            if state(issue) == "in-review":
                pr = self.api.request("GET", f"/pulls/{meta['pr']}")
                if pr["state"] == "open":
                    continue
                self.close_review(pr)
                issue = self.issues[task_id]
                if state(issue) == "done":
                    continue
                meta = marker(issue)
            age = self.now - utc(meta["claimed_at"]) - timedelta(seconds=meta.get("paused_seconds", 0))
            if age >= timedelta(days=7):
                self.release(task, issue)
                self.comment(issue["number"], "已满 7 天且没有打开的合规 PR，任务自动释放。")
            elif age >= timedelta(days=5) and not meta.get("reminded"):
                self.comment(issue["number"], f"@{owner(issue)} 认领已满 5 天，请在截止前打开 PR。")
                meta["reminded"] = True
                self.update(task, issue, "claimed", meta=meta)


def main():
    name = os.environ["GITHUB_EVENT_NAME"]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    branch = event["repository"]["default_branch"]
    if name == "push" and event["ref"] != f"refs/heads/{branch}":
        return
    api = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"])
    phase = Phase1(api, branch)
    if name == "pull_request_target":
        phase.gate(event)
    elif name == "issue_comment":
        phase.command(event)
    else:
        phase.sync()
        if name in {"schedule", "workflow_dispatch"}:
            phase.expire()


if __name__ == "__main__":
    main()
