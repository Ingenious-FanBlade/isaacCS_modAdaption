"""Fetch, prepare, export, and deploy locked Isaac mods."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
SEGMENT = re.compile(r"[\w-]+\Z")
PATCH = re.compile(r"([0-9]{3})-[a-z0-9-]+\.patch\Z")
STEAM_APP = "250900"
LUA_TOKEN = re.compile(r"--\[(?P<comment>=*)\[.*?\](?P=comment)\]|--[^\r\n]*|"
                       r"\[(?P<long>=*)\[(.*?)\](?P=long)\]|"
                       r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|[A-Za-z_]\w*|\S", re.S)


def lock_path(mod, root=ROOT):
    if not SLUG.fullmatch(mod):
        raise ValueError(f"invalid mod slug: {mod}")
    return root / "upstream" / f"{mod}.lock"


def read_lock(mod, root=ROOT):
    lock = json.loads(lock_path(mod, root).read_text(encoding="utf-8"))
    if not SEGMENT.fullmatch(lock["directory"]) or not lock["register_name"] or not lock["version"]:
        raise ValueError(f"{mod}: invalid locked directory, register name or version")
    if lock.get("source") == "fixture":
        if lock["directory"] != mod:
            raise ValueError(f"{mod}: fixture directory must equal the slug")
    elif (lock.get("source", "workshop") != "workshop" or not re.fullmatch(r"[1-9][0-9]*", lock["workshop_id"])
          or not isinstance(lock["time_updated"], int) or lock["time_updated"] <= 0):
        raise ValueError(f"{mod}: invalid workshop lock")
    return lock


def config():
    path = ROOT / "isaaccs.local.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def metadata(directory):
    path = directory / "metadata.xml"
    tree = ET.parse(path)
    if tree.getroot().tag != "metadata":
        raise ValueError(f"Invalid metadata root in {path}")
    return tree


def register_names(directory):
    source = (directory / "main.lua").read_text(encoding="utf-8-sig")
    tokens = [token[0] for token in LUA_TOKEN.finditer(source) if not token[0].startswith("--")]
    names = set()
    for index in range(len(tokens) - 3):
        if tokens[index:index + 2] != ["RegisterMod", "("] or tokens[index + 3] != ",":
            continue
        token = tokens[index + 2]
        if token.startswith(('"', "'")):
            # Most names are literal text. Confirm escaped names manually to avoid guessing Lua escapes.
            if "\\" not in token:
                names.add(token[1:-1])
        elif match := re.fullmatch(r"\[(=*)\[(.*?)\]\1\]", token, re.S):
            names.add(re.sub(r"^(\r\n|\r|\n)", "", match[2]).replace("\r\n", "\n").replace("\r", "\n"))
    return names


def workshop_times(ids):
    result = {}
    for start in range(0, len(ids), 50):
        batch = ids[start:start + 50]
        fields = {"itemcount": len(batch), **{f"publishedfileids[{i}]": value for i, value in enumerate(batch)}}
        with urlopen("https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/",
                     data=urlencode(fields).encode(), timeout=30) as response:
            for item in json.load(response)["response"]["publishedfiledetails"]:
                if item["result"] == 1 and str(item["consumer_app_id"]) == STEAM_APP:
                    result[item["publishedfileid"]] = item["time_updated"]
        missing = set(batch) - result.keys()
        if missing:
            raise ValueError(f"Steam did not report Isaac workshop versions for {', '.join(sorted(missing))}")
    return result


def verify_source(source, lock, mod):
    xml = metadata(source)
    workshop = lock.get("source") != "fixture"
    suffix = "_" + lock["workshop_id"] if workshop else ""
    if xml.findtext("version") != lock["version"] or (xml.findtext("directory") or "") + suffix != lock["directory"]:
        raise ValueError(f"{mod}: 上游已更新，metadata.xml 与锁定文件不一致")
    if workshop and xml.findtext("id") != lock["workshop_id"]:
        raise ValueError(f"{mod}: workshop ID mismatch")
    names = register_names(source)
    if lock["register_name"] not in names and not (not names and lock.get("register_name_confirmed")):
        raise ValueError(f"{mod}: 上游已更新或注册名需人工确认，发现 {sorted(names)}")


def check_tree(source):
    if source.is_symlink() or source.is_junction():
        raise ValueError(f"Unexpected link: {source}")
    for entry in source.iterdir():
        if entry.is_symlink() or entry.is_junction() or entry.name.casefold() == ".git":
            raise ValueError(f"Unexpected link or Git metadata: {entry}")
        if entry.is_dir():
            check_tree(entry)


def copy_source(source, destination):
    check_tree(source)
    shutil.copytree(source, destination)


@contextmanager
def stage_directory(parent):
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".isaaccs-", dir=parent) as temporary:
        yield Path(temporary)


def replace_directories(staging, pairs):
    """Install fully staged directories together and restore the previous set on failure."""
    for _, target in pairs:
        if target.parent.resolve() != staging.parent.resolve() or target.is_symlink() or target.is_junction():
            raise ValueError(f"Unsafe replacement target: {target}")
        if target.exists() and not target.is_dir():
            raise ValueError(f"Not a directory: {target}")
    backups, installed = [], []
    try:
        for index, (source, target) in enumerate(pairs):
            if target.exists():
                backup = staging / f"backup-{index}"
                target.rename(backup)
                backups.append((backup, target))
            source.rename(target)
            installed.append((target, source))
    except OSError:
        for target, source in reversed(installed):
            target.rename(source)
        for backup, target in reversed(backups):
            backup.rename(target)
        raise


def steam_account():
    local = config()
    user = os.environ.get("ISAACCS_STEAM_USER") or local.get("steam_user")
    steamcmd = os.environ.get("ISAACCS_STEAMCMD") or local.get("steamcmd", "steamcmd")
    if not user or user.startswith(("+", "-")) or any(char.isspace() for char in user):
        raise ValueError("Set ISAACCS_STEAM_USER to a Steam username")
    return steamcmd, user


def steamcmd_run(before, after, cwd):
    """Let SteamCMD prompt in a terminal. Elsewhere, require its cached login instead of waiting for input."""
    steamcmd, user = steam_account()
    interactive = sys.stdin.isatty()
    try:
        subprocess.run([steamcmd, *before, "+login", user, *after, "+quit"], cwd=cwd, check=True,
                       stdin=None if interactive else subprocess.DEVNULL, timeout=None if interactive else 1800)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        hint = "" if interactive else "；没有登录缓存时先在终端运行 python tools/upstream.py login"
        raise ValueError(f"SteamCMD 失败{hint}") from error


def login():
    if not sys.stdin.isatty():
        raise ValueError("login 需要在终端中运行，以便 SteamCMD 提示输入密码和 Steam 令牌")
    install = ROOT / ".upstream" / "steam"
    install.mkdir(parents=True, exist_ok=True)
    steamcmd_run([], [], install)
    print("SteamCMD 已缓存登录状态。")


def fetch(mod, update_lock=False, confirmed_name=None, workshop_id=None):
    if workshop_id is not None:
        # A new workshop mod has no lock yet. Download it once and record what Steam serves.
        if not update_lock or lock_path(mod).exists() or not re.fullmatch(r"[1-9][0-9]*", workshop_id):
            raise ValueError("--workshop-id creates a missing lock together with --update-lock")
        lock = {"workshop_id": workshop_id}
    else:
        lock = read_lock(mod)
    cache = ROOT / ".upstream"
    state_path = cache / "locks" / f"{mod}.json"
    if lock.get("source") == "fixture":
        if update_lock:
            raise ValueError("Change fixture metadata and lock in source control")
        source = ROOT / "examples/mods" / mod
    else:
        wid = lock["workshop_id"]
        timestamp = workshop_times([wid])[wid]
        if not update_lock and timestamp != lock["time_updated"]:
            raise ValueError(f"{mod}: 上游已更新 ({lock['time_updated']} → {timestamp})")
        install = cache / "steam"
        install.mkdir(parents=True, exist_ok=True)
        steamcmd_run(["+force_install_dir", str(install)],
                     ["+workshop_download_item", STEAM_APP, wid, "validate"], install)
        source = install / "steamapps" / "workshop" / "content" / STEAM_APP / wid
        if not (source / "metadata.xml").is_file():
            raise ValueError(f"{mod}: SteamCMD 没有下载到 {wid}，检查登录状态和创意工坊 ID")
        if workshop_times([wid])[wid] != timestamp:
            raise ValueError(f"{mod}: workshop item changed during download, retry")
        if update_lock:
            xml = metadata(source)
            names = register_names(source)
            name = confirmed_name or (next(iter(names)) if len(names) == 1 else None)
            if not name:
                raise ValueError("Use --register-name after confirming the actual RegisterMod name")
            lock = {**lock, "directory": f"{xml.findtext('directory')}_{wid}", "name": xml.findtext("name"),
                    "version": xml.findtext("version"), "register_name": name, "time_updated": timestamp}
            if not SEGMENT.fullmatch(lock["directory"]) or not lock["version"]:
                raise ValueError("Downloaded metadata has an invalid directory or version")
            lock.pop("register_name_confirmed", None)
            if confirmed_name and not names:
                lock["register_name_confirmed"] = True
    verify_source(source, lock, mod)
    with stage_directory(cache) as staging:
        copy_source(source, staging / "original")
        replace_directories(staging, [(staging / "original", cache / mod)])
    state_path.parent.mkdir(exist_ok=True)
    state_path.write_text(json.dumps(lock, ensure_ascii=False) + "\n", encoding="utf-8")
    if update_lock:
        lock_path(mod).write_text(json.dumps(lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Fetched {mod}: {lock['version']}")


def original(mod, lock):
    path = ROOT / ".upstream" / mod
    stamp = ROOT / ".upstream/locks" / f"{mod}.json"
    if not stamp.exists() or json.loads(stamp.read_text(encoding="utf-8")) != lock:
        raise ValueError(f"Run fetch {mod} against the current lock first")
    verify_source(path, lock, mod)
    return path


def patches(mod, root=ROOT):
    paths = sorted((root / "patches" / mod).glob("*.patch"))
    for index, patch in enumerate(paths, start=1):
        name = PATCH.fullmatch(patch.name)
        if not name or int(name[1]) != index:
            raise ValueError(f"Patch series must have contiguous numbers starting at 001: {patch}")
    return paths


def git(directory, *args, capture=False):
    result = subprocess.run(["git", "-C", str(directory), "-c", "core.autocrlf=false", "-c", "core.safecrlf=false",
                             "-c", "user.name=IsaacCS Work", "-c", "user.email=isaaccs-work@localhost", *args],
                            check=True, stdout=subprocess.PIPE if capture else None)
    return result.stdout if capture else None


def prepare(mod, lock, directory, git_storage=None):
    copy_source(original(mod, lock), directory)
    git(directory, "init", "--quiet", *([f"--separate-git-dir={git_storage}"] if git_storage else []))
    git(directory, "add", "-f", "--all")
    git(directory, "commit", "--quiet", "-m", f"Original {lock['version']}")
    for patch in patches(mod):
        git(directory, "apply", "--index", str(patch))
        git(directory, "commit", "--quiet", "-m", patch.stem)
    return git(directory, "rev-parse", "HEAD", capture=True).decode().strip()


def work(mod):
    lock = read_lock(mod)
    parent = ROOT / "work"
    target = parent / mod
    if target.exists():
        basefile = target / ".git/isaaccs-base"
        if not basefile.is_file() or git(target, "status", "--porcelain", capture=True):
            raise ValueError(f"{target} has uncommitted changes or is not managed")
        base = basefile.read_text(encoding="ascii").strip()
        if git(target, "rev-parse", "HEAD", capture=True).decode().strip() != base:
            raise ValueError(f"{target} has unpublished commits. Export or save them before rebuilding work")
    with stage_directory(parent) as staging:
        source = staging / mod
        base = prepare(mod, lock, source)
        (source / ".git/isaaccs-base").write_text(base + "\n", encoding="ascii")
        replace_directories(staging, [(source, target)])
    print(target)


def export(mod, name):
    lock = read_lock(mod)
    directory = ROOT / "work" / mod
    if not SLUG.fullmatch(name) or git(directory, "status", "--porcelain", capture=True):
        raise ValueError("Choose a lowercase patch name and commit changes before exporting")
    basefile = directory / ".git/isaaccs-base"
    base = basefile.read_text(encoding="ascii").strip()
    git(directory, "merge-base", "--is-ancestor", base, "HEAD")
    change = git(directory, "diff", "--binary", "--no-ext-diff", base, "HEAD", "--", capture=True)
    if not change or b"\nGIT binary patch\n" in change:
        raise ValueError("Export requires committed text changes")
    series = patches(mod)
    if len(series) >= 999:
        raise ValueError("Patch sequence has exhausted its three-digit numbering")
    destination = ROOT / "patches" / mod / f"{len(series) + 1:03d}-{name}.patch"
    with stage_directory(ROOT / "work") as staging:
        tree = staging / "clean"
        patched = prepare(mod, lock, tree)
        work_tree = git(directory, "rev-parse", f"{base}^{{tree}}", capture=True)
        expected = git(tree, "rev-parse", f"{patched}^{{tree}}", capture=True)
        if work_tree != expected:
            raise ValueError("Work baseline differs from the current lock and patch series")
        candidate = staging / destination.name
        candidate.write_bytes(change)
        git(tree, "apply", "--index", str(candidate))
        if git(tree, "write-tree", capture=True) != git(directory, "rev-parse", "HEAD^{tree}", capture=True):
            raise ValueError("Exported patch did not reproduce the work tree")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as file:
            file.write(change)
    basefile.write_bytes(git(directory, "rev-parse", "HEAD", capture=True))
    print(destination)


def deploy(mod, roots, sdk=None):
    lock = read_lock(mod)
    if len(roots) != 2 or len({root.resolve() for root in roots}) != 2:
        raise ValueError("Specify two distinct test mods directories")
    if any(root.name.casefold() != "mods" or not root.is_dir() for root in roots):
        raise ValueError("Each test destination must be an existing mods directory")
    compat_name = f"isaaccs-{mod}"
    if lock["directory"].casefold() == compat_name.casefold():
        raise ValueError("The original and compatibility mod directories would collide")
    adapter = ROOT / "adapters" / mod
    for root in roots:
        with stage_directory(root) as staging:
            upstream = staging / "original"
            prepare(mod, lock, upstream, staging / "git-store")
            (upstream / ".git").unlink()
            tree = metadata(upstream)
            name = tree.find("name")
            if name is None or not name.text:
                raise ValueError("metadata.xml is missing the display name")
            name.text += "_test"
            tree.write(upstream / "metadata.xml", encoding="utf-8", xml_declaration=True)
            (upstream / "disable.it").unlink(missing_ok=True)
            compat = staging / "compat"
            copy_source(adapter, compat)
            if sdk:
                shutil.copy2(sdk, compat / "isaaccs_sdk.lua")
            installed = root / lock["directory"]
            if installed.is_symlink() or installed.is_junction():
                raise ValueError(f"Unexpected link: {installed}")
            disable = installed / "disable.it"
            if disable.is_symlink():
                raise ValueError(f"Unexpected link: {disable}")
            replace_directories(staging, [(upstream, root / f"{lock['directory']}_test"),
                                          (compat, root / compat_name)])
            if installed.is_dir():
                disable.touch(exist_ok=True)
        print(f"Deployed {mod} to {root}")


def status():
    locks = [(item.stem, read_lock(item.stem)) for item in sorted((ROOT / "upstream").glob("*.lock"))]
    workshop = [(mod, lock) for mod, lock in locks if lock.get("source") != "fixture"]
    timestamps = workshop_times(sorted({lock["workshop_id"] for _, lock in workshop}))
    mismatches = 0
    for mod, lock in workshop:
        current = timestamps[lock["workshop_id"]]
        if current != lock["time_updated"]:
            print(f"{mod}: 上游已更新 ({lock['time_updated']} → {current})")
            mismatches += 1
    if not mismatches:
        print(f"{len(workshop)} 个创意工坊锁定版本均无更新。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("fetch", "work", "export", "deploy"):
        sub = commands.add_parser(command)
        sub.add_argument("mod")
        if command == "fetch":
            sub.add_argument("--update-lock", action="store_true")
            sub.add_argument("--register-name")
            sub.add_argument("--workshop-id")
        if command == "export":
            sub.add_argument("--name", default="wiring")
        if command == "deploy":
            sub.add_argument("--mods-dir", type=Path, action="append")
            sub.add_argument("--sdk", type=Path)
    commands.add_parser("status")
    commands.add_parser("login")
    args = parser.parse_args()
    try:
        if args.command == "fetch":
            if (args.register_name or args.workshop_id) and not args.update_lock:
                parser.error("--register-name and --workshop-id require --update-lock")
            fetch(args.mod, args.update_lock, args.register_name, args.workshop_id)
        elif args.command == "login":
            login()
        elif args.command == "work":
            work(args.mod)
        elif args.command == "export":
            export(args.mod, args.name)
        elif args.command == "deploy":
            local = config()
            roots = args.mods_dir or [Path(value) for value in local.get("test_mods_dirs", [])]
            sdk = args.sdk or (Path(local["sdk"]) if local.get("sdk") else None)
            deploy(args.mod, roots, sdk)
        else:
            status()
    except (OSError, ValueError, KeyError, ET.ParseError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
