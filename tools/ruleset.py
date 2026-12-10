"""Print or install the active repository rules."""

import argparse
import json
import os
import re
import subprocess

from github_api import GitHub


NAME = "IsaacCS phase 1"
POLICY = "IsaacCS phase 1 workflow events"


def ruleset():
    return {
        "name": NAME, "target": "branch", "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}],
        "rules": [
            {"type": "deletion"}, {"type": "non_fast_forward"},
            {"type": "pull_request", "parameters": {
                "allowed_merge_methods": ["squash"], "dismiss_stale_reviews_on_push": True,
                "require_code_owner_review": True, "require_last_push_approval": False,
                "required_approving_review_count": 1, "required_review_thread_resolution": False}},
            {"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [{"context": name, "integration_id": 15368}
                                           for name in ("task-gate", "task-schema", "static", "decl-check")]}}
        ]
    }


def github_token(login=None):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    # Use the configured credential helper in-process. Never print the credential.
    query = "protocol=https\nhost=github.com\n"
    if login:
        query += f"username={login}\n"
    credential = subprocess.run(["git", "credential", "fill"], input=query + "\n",
                                text=True, capture_output=True, check=True,
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"})
    return next(line.split("=", 1)[1] for line in credential.stdout.splitlines() if line.startswith("password="))


def install_event_policy(api):
    config = {
        "name": POLICY, "enforcement": "active",
        "conditions": {"workflow_path": {"include": [".github/workflows/phase-1.yml"], "exclude": []}},
        "rules": [{"type": "restrict_action_events", "parameters": {"allowed_events": [
            "push", "pull_request_target", "issue_comment", "schedule", "workflow_dispatch"]}}]
    }
    policies = api.request("GET", "/actions/policies?per_page=100")["policies"]
    current = next((item for item in policies if item["name"] == POLICY and item["source_type"] == "Repository"), None)
    if current:
        return api.request("PUT", f"/actions/policies/{current['id']}", config)
    return api.request("POST", "/actions/policies", config)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", nargs="?", help="GitHub owner/repo. Omit to print the ruleset JSON.")
    parser.add_argument("--user", help="Select a Git Credential Manager account")
    args = parser.parse_args()
    config = ruleset()
    if args.repo is None:
        print(json.dumps(config, indent=2))
        return
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo):
        parser.error("repo must be owner/repo")
    api = GitHub(args.repo, github_token(args.user), version="2026-03-10")
    current = next((item for item in api.pages("/rulesets?includes_parents=false") if item["name"] == NAME), None)
    api.request("PATCH", "", {"allow_squash_merge": True, "allow_merge_commit": False, "allow_rebase_merge": False})
    workflow = api.request("GET", "/actions/permissions/workflow")
    api.request("PUT", "/actions/permissions/workflow", {"default_workflow_permissions": workflow["default_workflow_permissions"],
                                                       "can_approve_pull_request_reviews": True})
    result = api.request("PUT", f"/rulesets/{current['id']}", config) if current else api.request("POST", "/rulesets", config)
    print(f"{result['name']}: {result['enforcement']} (ruleset {result['id']})")
    policy = install_event_policy(api)
    print(f"{policy['name']}: {policy['enforcement']} (policy {policy['id']})")


if __name__ == "__main__":
    main()
