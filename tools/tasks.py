"""Read task definitions and enforce repository-wide scope and dependency rules."""

import argparse
import json
import re
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
TASK_PATH = re.compile(r"tasks/[a-z0-9-]+/[a-z0-9-]+\.yml\Z")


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    sources = {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8")
               for path in (ROOT / "tasks").rglob("*.yml")}
    print(f"Validated {len(read_tasks(sources))} tasks.")
