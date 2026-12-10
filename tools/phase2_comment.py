"""Post a declaration diff as text from a completed, read-only Phase 2 run."""

import io
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import build_opener, HTTPRedirectHandler, Request, urlopen
import zipfile

from github_api import GitHub


MAX_REPORT = 128 * 1024
BOT_ID = 41898282
MARKER = re.compile(r"\A<!-- isaaccs-declaration-diff ([0-9]+) ([0-9]+) -->\n")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download_report(api, artifact_id):
    url = f"{api.url}/repos/{api.repo}/actions/artifacts/{int(artifact_id)}/zip"
    headers = {"Authorization": f"Bearer {api.token}", "Accept": "application/vnd.github+json"}
    try:
        with build_opener(NoRedirect).open(Request(url, headers=headers), timeout=15) as response:
            archive = response.read(MAX_REPORT + 1)
    except HTTPError as error:
        location = error.headers.get("Location", "")
        if error.code not in {302, 303, 307} or urlparse(location).scheme != "https":
            raise
        with urlopen(location, timeout=15) as response:
            archive = response.read(MAX_REPORT + 1)
    if len(archive) > MAX_REPORT:
        raise ValueError("Declaration report archive is too large")
    # Never extract or execute files received from the pull request workflow.
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        if zipped.namelist() != ["report.json"] or zipped.getinfo("report.json").file_size > MAX_REPORT:
            raise ValueError("Unexpected declaration report artifact")
        with zipped.open("report.json") as file:
            return json.loads(file.read(MAX_REPORT + 1))


def match_pr(report, pr, run, repository):
    return (pr["state"] == "open" and pr["head"]["sha"] == report["head"] == run["head_sha"]
            and pr["head"]["ref"] == run["head_branch"]
            and (pr["head"]["repo"] or {}).get("id") == (run["head_repository"] or {}).get("id")
            and pr["base"]["repo"]["id"] == repository["id"]
            and pr["base"]["ref"] == repository["default_branch"])


def render_comment(report, run):
    title = f"<!-- isaaccs-declaration-diff {run['id']} {run['run_attempt']} -->\n"
    title += f"### IsaacCS 声明清单\n\n主干 `{report['base'][:12]}` · PR `{report['head'][:12]}`\n\n"
    if not report["diff"]:
        return title + "声明清单无变化。"
    # Indented Markdown code cannot escape into links, images or mentions.
    diff = "\n".join("    " + line for line in report["diff"][:24000].splitlines())
    if report["truncated"]:
        diff += "\n\n完整差异见此轮 `decl-check` 的 `declaration-manifest` 产物。"
    return title + diff


def publish(api, report, run, repository):
    if (not isinstance(report, dict) or type(report.get("pr")) is not int or report["pr"] <= 0
            or not all(isinstance(report.get(key), str) and re.fullmatch(r"[a-f0-9]{40}", report[key])
                       for key in ("head", "base"))
            or not isinstance(report.get("diff"), str) or type(report.get("truncated")) is not bool):
        raise ValueError("Invalid declaration report fields")
    number = report["pr"]
    pull = api.request("GET", f"/pulls/{number}")
    if not match_pr(report, pull, run, repository):
        print("The report does not match an open pull request at this revision.")
        return
    comment_path = f"/issues/{number}/comments"
    for comment in api.pages(comment_path):
        if (comment.get("user") or {}).get("id") != BOT_ID:
            continue
        existing = MARKER.match(comment["body"])
        if existing is None:
            continue
        if tuple(map(int, existing.groups())) <= (run["id"], run["run_attempt"]):
            api.request("PATCH", f"/issues/comments/{comment['id']}", {"body": render_comment(report, run)})
        return
    api.request("POST", comment_path, {"body": render_comment(report, run)})


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    run, repository = event["workflow_run"], event["repository"]
    if (run["event"] != "pull_request" or run["path"].split("@", 1)[0] != ".github/workflows/phase-2.yml"
            or run["repository"]["id"] != repository["id"] or not run.get("head_repository")):
        return
    api = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"])
    # Run attempts share a run ID but the artifact names are scoped to one attempt.
    payload = api.request("GET", f"/actions/runs/{run['id']}/artifacts?name=declaration-pr-report-{run['run_attempt']}")
    artifacts = [item for item in payload["artifacts"] if not item["expired"] and item["size_in_bytes"] <= MAX_REPORT]
    if len(artifacts) == 1:
        publish(api, download_report(api, artifacts[0]["id"]), run, repository)
    else:
        print("No declaration report for this run attempt.")


if __name__ == "__main__":
    main()
