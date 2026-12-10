"""Run phase 2 checks with standalone Lua 5.4 and Lua Language Server."""

import argparse
from collections import defaultdict
import difflib
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError

import yaml

from phase2.lua_rules import Source
from tasks import ROOT, UniqueKeys, covered_keys, read_tasks
from upstream import metadata, patches, read_lock


TOOLS = ROOT / "tools/phase2"
SDK = TOOLS / "sdk/isaaccs_sdk.lua"
# API 2 working copy based on cba382c5e11d09a1900740f56ede707ec64fea0f.
DEFAULT_SDK_SHA256 = "16c3f9f9aed0f2bd65b983199b1544557e6df93bae80f599d11d6ac51c539ba0"
STATE_KINDS = {"State", "EntityData", "EntityState"}
MANIFEST_BUDGET = 60 * 1024
KEY_BUDGET = 64


def lua_value(value):
    if isinstance(value, str):
        return '"' + "".join(f"\\{byte:03d}" for byte in value.encode("utf-8")) + '"'
    if isinstance(value, dict):
        return "{" + ",".join(f"[{lua_value(key)}]={lua_value(item)}" for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "{" + ",".join(map(lua_value, value)) + "}"
    if isinstance(value, bool):
        return "true" if value else "false"
    raise TypeError(f"Unsupported Lua input: {value!r}")


def write_input(path, value):
    path.write_text("return " + lua_value(value) + "\n", encoding="ascii")


def run_lua(lua, program, config, temporary, *, sdk=SDK):
    path = temporary / "input.lua"
    write_input(path, config)
    command = [lua, "-E", str(TOOLS / program)]
    if program != "syntax.lua":
        command.extend([str(TOOLS), str(sdk)])
    result = subprocess.run([*command, str(path)], capture_output=True, timeout=30, cwd=ROOT)
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", errors="replace").strip() or f"{program} failed")
    return result.stdout


def sources(root, directories):
    return sorted(path for directory in directories for path in (root / directory).rglob("*.lua"))


def tasks_in(root):
    return read_tasks({path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
                       for path in (root / "tasks").rglob("*.yml")})


def spec_path(task):
    mod = task["mod"]
    features = [Path(path).stem for path in task["scope"] if path.startswith(f"adapters/{mod}/features/")]
    name = features[0] if len(features) == 1 else task["id"].removeprefix(mod + "-").replace("-", "_")
    return ROOT / "tests" / mod / f"{name}_spec.lua"


def patched_fixture(mod, destination):
    original = ROOT / "examples/mods" / mod
    patched = destination / mod
    shutil.copytree(original, patched)
    for patch in patches(mod):
        applied = subprocess.run(["git", "-c", "core.autocrlf=false", "apply", str(patch)],
                                 cwd=patched, capture_output=True, timeout=15)
        if applied.returncode:
            raise ValueError(f"{patch.name}: {applied.stderr.decode(errors='replace').strip()}")
    return original, patched


def run_specs(lua, temporary):
    fixtures, fixture_errors = {}, {}
    required = {}
    for task in tasks_in(ROOT).values():
        path = spec_path(task)
        if path in required:
            raise ValueError(f"{path}: specification shared by {required[path]['id']} and {task['id']}")
        required[path] = task
    orphaned = set((ROOT / "tests").rglob("*_spec.lua")) - required.keys()
    if orphaned:
        raise ValueError("Specifications without tasks: " + ", ".join(str(path.relative_to(ROOT)) for path in sorted(orphaned)))
    errors = []
    for path, task in required.items():
        label = path.relative_to(ROOT).as_posix()
        if not path.is_file():
            errors.append(f"{task['id']}: missing specification {label}")
            continue
        mod = task["mod"]
        options = {"path": str(path), "label": label, "cases": task["failure_modes"],
                   "adapter": str(ROOT / "adapters" / mod), "manual": False, "pending": pending(task)}
        try:
            if mod in fixture_errors:
                raise ValueError(fixture_errors[mod])
            workshop = read_lock(mod).get("source") != "fixture"
            options["manual"] = workshop and task["kind"] == "wiring"
            if mod not in fixtures and not workshop:
                try:
                    fixtures[mod] = patched_fixture(mod, temporary / "fixtures")
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    fixture_errors[mod] = str(error)
                    raise
            if mod in fixtures:
                original, patched = fixtures[mod]
                options.update(fixture=str(original), patched=str(patched))
            print(run_lua(lua, "spec.lua", options, temporary).decode("utf-8").strip())
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            errors.append(f"{label}: {error}")
    if errors:
        raise ValueError("\n".join(errors))


def static(args, temporary):
    paths = sources(ROOT, ("adapters", "examples", "tests", "tools"))
    run_lua(args.lua, "syntax.lua", [path.relative_to(ROOT).as_posix() for path in paths], temporary)
    errors = sorted({error for path in paths if not path.is_relative_to(TOOLS)
                     for error in Source(path.relative_to(ROOT), path.read_bytes()).static_errors()})
    if errors:
        raise ValueError("\n".join(errors))
    logs = temporary / "luals"
    result = subprocess.run([args.luals, f"--check={ROOT}", "--checklevel=Warning",
                             f"--logpath={logs}", f"--metapath={logs / 'meta'}"], cwd=ROOT, timeout=120)
    if result.returncode:
        raise ValueError("LuaCATS type checking failed")
    run_specs(args.lua, temporary)
    print(f"Checked syntax for {len(paths)} Lua files.")


def read_fields(stream):
    while prefix := stream.read(1):
        while (char := stream.read(1)) not in {b":", b""}:
            prefix += char
        size = int(prefix)
        value = stream.read(size)
        if char != b":" or len(value) != size:
            raise ValueError("invalid offline declaration output")
        yield value.decode("utf-8")


def facts_at(root, mod):
    path = root / "analysis" / f"{mod}.yml"
    facts = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeys)
    if not isinstance(facts, dict) or not isinstance(facts.get("render_reads"), list):
        raise ValueError(f"{path}: render_reads must be a list (use [] when empty)")
    for key in ("render_reads", "offline_hooks"):
        values = facts.get(key, [])
        if (not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values)
                or len(set(values)) != len(values)):
            raise ValueError(f"{path}: {key} must contain unique, non-empty strings")
    return facts


def mod_metadata(root, mod, lock, series):
    compat = metadata(root / "adapters" / mod)
    fixture = root / "examples/mods" / mod
    name = metadata(fixture).findtext("name") if lock.get("source") == "fixture" else lock.get("name", lock["register_name"])
    version = lock["version"]
    if series:
        versions = re.findall(r"(?m)^\+\s*<version>([^<]+)</version>\s*$", series[0].read_text(encoding="utf-8"))
        if versions:
            version = versions[-1]
    return [(lock["directory"], name, version),
            (compat.findtext("directory"), compat.findtext("name"), compat.findtext("version"))]


def parse_manifests(output):
    rows = iter(read_fields(io.BytesIO(output)))
    mods = []
    for _ in range(2):
        header = next(rows), next(rows), int(next(rows))
        records = [tuple(next(rows) for _ in range(5)) for _ in range(int(next(rows)))]
        mods.append((header, records))
    return mods


def build_manifest(root, lua, temporary, sdk):
    manifest, fields, keys, records = {}, {}, set(), defaultdict(dict)
    targets, compat_names = set(), set()
    for main in sorted((root / "adapters").glob("*/main.lua")):
        mod = main.parent.name
        lock, facts, series = read_lock(mod, root), facts_at(root, mod), patches(mod, root)
        if lock["register_name"] in targets:
            raise ValueError(f"{mod}: duplicate upstream register_name {lock['register_name']!r}")
        targets.add(lock["register_name"])
        options = {"folder": str(main.parent), "target": lock["register_name"], "patched": bool(series),
                   "hooks": facts.get("offline_hooks", [])}
        try:
            host = parse_manifests(run_lua(lua, "manifest.lua", {**options, "side": "host"}, temporary, sdk=sdk))
            client = parse_manifests(run_lua(lua, "manifest.lua", {**options, "side": "client"}, temporary, sdk=sdk))
        except (ValueError, subprocess.TimeoutExpired) as error:
            raise ValueError(f"{mod}: {error}") from error
        if any(left[0] != right[0] or [row[:4] for row in left[1]] != [row[:4] for row in right[1]]
               for left, right in zip(host, client, strict=True)):
            raise ValueError(f"{mod}: Host and client declarations differ")
        compat_names.add(client[1][0][0])
        for index, ((directory, name, metadata_version), (header, entries)) in enumerate(
                zip(mod_metadata(root, mod, lock, series), client, strict=True)):
            if not (directory and name and metadata_version) or directory in manifest:
                raise ValueError(f"{mod}: incomplete or duplicate manifest directory {directory!r}")
            register_name, version, api = header
            descriptions = []
            for ordinal, (kind, key, description, buttons, default_write) in enumerate(entries, start=1):
                descriptions.append(description)
                fields[f"6 Mod 声明 {directory} #{ordinal}"] = description
                if index == 0:
                    records[mod][kind, key] = default_write == "1"
                if buttons:
                    keys.update(map(int, buttons.split(",")))
            fields.update({f"1 Mod {directory}": name, f"2 Mod 版本 {directory}": metadata_version,
                           f"3 Mod main.lua {directory}": "1"})
            if version:  # an upstream mod whose features are all placeholders stays undeclared
                fields.update({f"4 Mod 自报版本 {directory}": version, f"5 Mod SDK 版本 {directory}": str(api)})
            manifest[directory] = {"name": name, "metadata_version": metadata_version, "register_name": register_name,
                                   "version": version or None, "api": api if version else None,
                                   "declarations": descriptions}
    if conflict := targets & compat_names:
        raise ValueError("Compatibility RegisterMod names conflict with upstream: " + ", ".join(sorted(conflict)))
    size = sum(len(key.encode("utf-8")) + len(value.encode("utf-8")) + 20 for key, value in fields.items())
    if size > MANIFEST_BUDGET:
        raise ValueError(f"Offline handshake manifest uses {size} bytes (maximum {MANIFEST_BUDGET})")
    if len(keys) > KEY_BUDGET:
        raise ValueError(f"Declared {len(keys)} distinct extension keys (maximum {KEY_BUDGET})")
    return {"mods": manifest, "extension_keys": sorted(keys), "manifest_budget_bytes": size}, records


def placeholder(path):
    """A feature file the split left for its task: nothing but comments and `return false`."""
    text = re.sub(r"--\[(=*)\[.*?\]\1\]|--[^\n]*", "", path.read_text(encoding="utf-8"), flags=re.S)
    return re.fullmatch(r"\s*return\s+false\s*;?\s*", text) is not None


def pending(task):
    """A task the split created but nobody has implemented: its feature files are all still placeholders, or
    (wiring) none of its patches exist yet. Its planned declarations count for coverage and its specification
    may fail."""
    if task["kind"] == "wiring":
        return not any((ROOT / path).exists() for path in task["scope"])
    files = [ROOT / path for path in task["scope"] if re.fullmatch(r"adapters/[^/]+/features/[^/]+\.lua", path)]
    return task["kind"] == "feature" and bool(files) and all(path.is_file() and placeholder(path) for path in files)


def cover_render_reads(records):
    tasks = defaultdict(list)
    for task in tasks_in(ROOT).values():
        tasks[task["mod"]].append(task)
    synced = {}
    errors = []
    for main in sorted((ROOT / "adapters").glob("*/main.lua")):
        mod = main.parent.name
        facts = facts_at(ROOT, mod)
        detected = records.get(mod, {})
        state = {f"mod.{name}" for (kind, name), default in detected.items() if kind == "State" and default}
        state.update(f"data.{name}" for kind, name in detected if kind == "EntityData")
        planned, local = covered_keys(task for task in tasks[mod] if pending(task))
        for task in tasks[mod]:
            local.update(task.get("local_only", {}))
            for declaration in task["declarations"]:
                kind, name = declaration["kind"], declaration["name"]
                if kind in STATE_KINDS and (kind, name) in detected and "reads" in declaration:
                    state.add(declaration["reads"])
        synced[mod] = state
        for key in sorted(set(facts["render_reads"]) - (state | planned | local)):
            errors.append(f"analysis/{mod}.yml: {key} needs a runtime state declaration or a task's local_only reason")
        for key in sorted(set(facts["render_reads"]) & (state | planned) & local):
            errors.append(f"analysis/{mod}.yml: {key} is both declared and marked local_only")
    return synced, errors


def risk_errors(synced, temporary):
    for mod, keys in synced.items():
        for path in sources(ROOT, (f"adapters/{mod}",)):
            yield from Source(path.relative_to(ROOT), path.read_bytes()).risk_errors(keys)
        if read_lock(mod).get("source") == "fixture":
            _, patched = patched_fixture(mod, temporary / "fixtures")
            for path in sorted(patched.rglob("*.lua")):
                label = Path("examples/mods") / mod / path.relative_to(patched)
                source = Source(label, path.read_bytes())
                yield from source.static_errors()
                yield from source.risk_errors(keys)


def manifest_json(manifest):
    return json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def declarations(args, temporary):
    current, records = build_manifest(ROOT, args.lua, temporary, SDK)
    synced, errors = cover_render_reads(records)
    errors.extend(risk_errors(synced, temporary))
    if errors:
        raise ValueError("\n".join(sorted(set(errors))))
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    (output / "manifest.json").write_text(manifest_json(current), encoding="utf-8")
    if args.base:
        base = temporary / "base"
        base.mkdir()
        if not re.fullmatch(r"[0-9a-f]{40}", args.base):
            raise ValueError("--base requires the full commit SHA")
        archive = subprocess.check_output(["git", "archive", args.base], cwd=ROOT, timeout=30)
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(base, filter="data")
        baseline_sdk = base / SDK.relative_to(ROOT)
        before, _ = build_manifest(base, args.lua, temporary, baseline_sdk if baseline_sdk.is_file() else SDK)
        diff = "".join(difflib.unified_diff(manifest_json(before).splitlines(keepends=True),
                                            manifest_json(current).splitlines(keepends=True),
                                            fromfile="base/manifest.json", tofile="pr/manifest.json"))
        (output / "manifest.diff").write_text(diff, encoding="utf-8")
        if args.pr:
            if not args.head or not re.fullmatch(r"[0-9a-f]{40}", args.head):
                raise ValueError("--pr requires --head with the full commit SHA")
            report = {"pr": args.pr, "head": args.head, "base": args.base, "diff": diff[:24000],
                      "truncated": len(diff) > 24000}
            (output / "report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
        print(diff or "No declaration manifest changes.")
    print(f"Declaration manifest: {current['manifest_budget_bytes']} / {MANIFEST_BUDGET} bytes, "
          f"{len(current['extension_keys'])} / {KEY_BUDGET} distinct extension keys.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("static", "decl-check"))
    parser.add_argument("--lua", default="lua5.4")
    parser.add_argument("--luals", default="lua-language-server")
    parser.add_argument("--base")
    parser.add_argument("--head")
    parser.add_argument("--pr", type=int)
    parser.add_argument("--output", default=".phase2")
    args = parser.parse_args()
    try:
        if hashlib.sha256(SDK.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != DEFAULT_SDK_SHA256:
            raise ValueError(f"{SDK.relative_to(ROOT)} differs from its pinned SHA-256")
        with TemporaryDirectory(prefix="isaaccs-phase2-") as directory:
            (static if args.check == "static" else declarations)(args, Path(directory))
    except (OSError, ValueError, KeyError, StopIteration, ParseError, yaml.YAMLError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{args.check}: {error}\n")


if __name__ == "__main__":
    main()
