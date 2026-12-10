"""Read task definitions and enforce repository-wide scope and dependency rules."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
TASK_PATH = re.compile(r"tasks/[a-z0-9-]+/[a-z0-9-]+\.yml\Z")
STATE_KINDS = {"State", "EntityData", "EntityState"}
# Split rule: a mod needing at most this many state declarations is one feature task (references/rules.md).
SMALL_MOD_STATES = 5
# IsaacCS docs/mod-api.md, working tree on cba382c5e11d09a1900740f56ede707ec64fea0f, LF line endings.
MOD_API = ROOT / ".claude/skills/split-mod/references/mod-api.md"
MOD_API_SHA256 = "4dcd8d34a90f63130419abcda5a37da7079b1a208c3724a51c2eb77fc2f919e2"


class UniqueKeys(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep)
        if len(mapping) != len(node.value):
            raise ValueError("duplicate YAML key")
        return mapping


def scope_allowed(task, path):
    mod = re.escape(task["mod"])
    if task["kind"] == "feature":
        return bool(re.fullmatch(rf"adapters/{mod}/(?:features|scenarios)/[a-zA-Z0-9_-]+\.lua", path))
    if task["kind"] == "sync-upstream" and path == f"upstream/{task['mod']}.lock":
        return True
    return bool(re.fullmatch(rf"patches/{mod}/[0-9]{{3}}-[a-z0-9-]+\.patch", path))


def read_tasks(sources):
    schema = json.loads((ROOT / "schemas/task.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    tasks, owners = {}, {}
    for path, source in sorted(sources.items()):
        if not TASK_PATH.fullmatch(path):
            raise ValueError(f"{path}: expected tasks/<mod>/<id>.yml")
        task = yaml.load(source, Loader=UniqueKeys)
        error = next(validator.iter_errors(task), None)
        if error:
            raise ValueError(f"{path}: {error.json_path}: {error.message}")
        task_id = task["id"]
        if path != f"tasks/{task['mod']}/{task_id}.yml" or not task_id.startswith(task["mod"] + "-"):
            raise ValueError(f"{path}: id and mod must match the path")
        if task_id in tasks:
            raise ValueError(f"duplicate task id: {task_id}")
        for scoped in task["scope"]:
            if not scope_allowed(task, scoped):
                raise ValueError(f"{task_id}: invalid scope for {task['kind']}: {scoped}")
            if scoped.casefold() in owners:
                raise ValueError(f"{task_id}: {scoped} overlaps {owners[scoped.casefold()]}")
            owners[scoped.casefold()] = task_id
        if sum(entry["kind"] == "Intent" for entry in task["declarations"]) > 2:
            raise ValueError(f"{task_id}: at most two intents")
        task["path"] = path
        tasks[task_id] = task

    visiting, visited = set(), set()

    def visit(task_id):
        if task_id in visiting:
            raise ValueError(f"dependency cycle at {task_id}")
        if task_id in visited:
            return
        if task_id not in tasks:
            raise ValueError(f"unknown dependency: {task_id}")
        visiting.add(task_id)
        for dependency in tasks[task_id]["depends_on"]:
            visit(dependency)
        visiting.remove(task_id)
        visited.add(task_id)

    for task_id in tasks:
        visit(task_id)
    return tasks


def covered_keys(tasks):
    """Render-read keys a mod's tasks cover, by decl-check's rules: declared state or a local_only reason."""
    declared, local = set(), set()
    for task in tasks:
        local.update(task.get("local_only", {}))
        for entry in task["declarations"]:
            if entry["kind"] == "State":
                declared.add(f"mod.{entry['name']}")
            if entry["kind"] == "EntityData":
                declared.add(f"data.{entry['name']}")
            if entry["kind"] in STATE_KINDS and "reads" in entry:
                declared.add(entry["reads"])
    return declared, local


def check_analyses(tasks, analyses):
    """Return (errors, warnings) for the analysis tables against the task files (phase 3 split checks)."""
    schema = json.loads((ROOT / "schemas/analysis.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors, warnings = [], []
    by_mod = {}
    for task in tasks.values():
        by_mod.setdefault(task["mod"], []).append(task)
    for mod in sorted(by_mod.keys() - analyses.keys()):
        errors.append(f"{mod}: tasks without analysis/{mod}.yml")
    for mod, analysis in sorted(analyses.items()):
        path = f"analysis/{mod}.yml"
        error = next(validator.iter_errors(analysis), None)
        if error:
            errors.append(f"{path}: {error.json_path}: {error.message}")
            continue
        own = by_mod.get(mod, [])
        kind = analysis["classification"]
        if not own and kind != "content":
            errors.append(f"{path}: no tasks for a {kind} mod")
        if kind == "content" and own:
            errors.append(f"{path}: a content-only mod has no tasks")
        if kind == "needs-upstream" and any(task.get("status") != "needs-upstream" for task in own):
            errors.append(f"{path}: every task of a needs-upstream mod needs status needs-upstream")
        wiring_tasks = {task["id"] for task in own if task["kind"] == "wiring"}
        if kind == "direct" and (analysis["wiring"] or wiring_tasks):
            errors.append(f"{path}: a direct mod has no wiring points or wiring tasks")
        if kind == "wiring" and not analysis["wiring"]:
            errors.append(f"{path}: a wiring mod lists its wiring points")
        owners = set()
        for point in analysis["wiring"]:
            task = tasks.get(point["task"])
            if task is None or task["mod"] != mod:
                errors.append(f"{path}: wiring point {point['point']!r} belongs to unknown task {point['task']}")
            elif task["kind"] != "wiring":
                errors.append(f"{path}: wiring point {point['point']!r} belongs to {task['kind']} task {task['id']}")
            else:
                owners.add(task["id"])
        for task_id in sorted(wiring_tasks - owners):
            errors.append(f"{path}: wiring task {task_id} owns no wiring point")
        for feature in analysis.get("features", []):
            if feature["task"] not in {task["id"] for task in own}:
                errors.append(f"{path}: feature {feature['name']!r} belongs to unknown task {feature['task']}")
        declared, local = covered_keys(own)
        for key in analysis["render_reads"]:
            if key not in declared | local:
                errors.append(f"{path}: render read {key} needs a state declaration or a task's local_only reason")
            elif key in declared and key in local:
                errors.append(f"{path}: render read {key} is both declared and marked local_only")
        states = sum(entry["kind"] in STATE_KINDS for task in own for entry in task["declarations"])
        features = sum(task["kind"] == "feature" for task in own)
        if states <= SMALL_MOD_STATES and features > 1:
            warnings.append(f"{mod}: {features} feature tasks for {states} state declarations; "
                            f"a mod with at most {SMALL_MOD_STATES} is usually one task")
    return errors, warnings


def check_skill():
    if not MOD_API.is_file():
        return [f"{MOD_API.relative_to(ROOT).as_posix()} is missing"]
    digest = hashlib.sha256(MOD_API.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return [] if digest == MOD_API_SHA256 else [f"{MOD_API.relative_to(ROOT).as_posix()} differs from its pinned SHA-256"]


def read_analyses(root=ROOT):
    analyses = {}
    for path in sorted((root / "analysis").glob("*.yml")):
        analysis = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeys)
        analyses[path.stem] = analysis if analysis is not None else {}
    return analyses


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    sources = {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8")
               for path in (ROOT / "tasks").rglob("*.yml")}
    try:
        tasks = read_tasks(sources)
        errors, warnings = check_analyses(tasks, read_analyses())
    except (OSError, ValueError, yaml.YAMLError) as error:
        sys.exit(f"tasks: {error}")
    errors.extend(check_skill())
    for warning in warnings:
        print(f"warning: {warning}")
    if errors:
        sys.exit("\n".join(errors))
    print(f"Validated {len(tasks)} tasks and {len(read_analyses())} analysis tables.")
