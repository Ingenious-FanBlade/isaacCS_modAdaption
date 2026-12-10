"""List the callbacks a fetched mod registers, for the split-mod skill.

Reads .upstream/<mod>/ (prepared by `upstream.py fetch`) and writes .phase3/<mod>/facts.json: the Lua files
main.lua loads and every callback registration with the tier IsaacCS gives it on a client. That tier is
IsaacCS knowledge the source does not show, and a missed client callback changes the whole split, so this part
is mechanical. Everything else (what client code reads, gameplay side effects, wiring points) is the agent's
judgment from the source. The facts come from the original mod, so they stay local and are never committed.
"""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys
from xml.etree.ElementTree import ParseError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase2.lua_rules import FUNCTIONS, Source, assignments, call, callback_name, field, literal, text, walk  # noqa: E402
from phase3.callbacks import CLIENT_TIERS, classify  # noqa: E402
from upstream import ROOT, original, read_lock  # noqa: E402


INDEX = {"dot_index_expression", "bracket_index_expression", "method_index_expression"}
TIERS = (*CLIENT_TIERS, "host", "unknown")


def site(label, node):
    return f"{label}:{node.start_point.row + 1}"


def snippet(node, size=100):
    value = " ".join(text(node).split())
    return value if len(value) <= size else value[:size - 1] + "…"


def contains_register(node):
    return node is not None and any(item.type == "function_call" and text(call(item)[0]) == "RegisterMod"
                                    for item in walk(node))


def is_local_function(node):
    return node.type == "function_declaration" and any(child.type == "local" for child in node.children)


def imgui(callee):
    """The ImGui function a callee names, or None. REPENTOGON calls ImGui callbacks itself, on every machine."""
    if callee is not None and callee.type == "dot_index_expression":
        table = callee.child_by_field_name("table")
        if table is not None and table.type == "identifier" and text(table) == "ImGui":
            return field(callee)
    return None


class Binding:
    __slots__ = ("kind", "node", "value", "visible", "scope", "reassigned")

    def __init__(self, kind, node, value, visible, scope):
        self.kind, self.node, self.value, self.visible, self.scope = kind, node, value, visible, scope
        self.reassigned = False


class FactSource(Source):
    """A parsed file with lexical scopes, so a name resolves to its local binding or to a global."""

    def __init__(self, path, source):
        super().__init__(path, source)
        self.bindings = defaultdict(list)
        self.returned = None
        for node in walk(self.root):
            kind = node.type
            if kind == "variable_declaration" and node.named_children:
                inner = node.named_children[0]
                pairs = (assignments(inner) if inner.type == "assignment_statement" else
                         ((name, None) for name in inner.children_by_field_name("name")))
                for dest, value in pairs:
                    self.bind("local", dest, value, node.end_byte, node.parent)
            elif is_local_function(node):
                name = node.child_by_field_name("name")
                self.bind("function", name, node, name.start_byte, node.parent)
            if kind in FUNCTIONS:
                parameters = node.child_by_field_name("parameters")
                if parameters is not None:
                    for name in parameters.children_by_field_name("name"):
                        self.bind("param", name, None, parameters.start_byte, node)
            elif kind in {"for_generic_clause", "for_numeric_clause"}:
                # The generic clause would report the first loop variable through its "name" field as well.
                names = ([node.child_by_field_name("name")] if kind == "for_numeric_clause" else [
                    name for child in node.named_children if child.type == "variable_list"
                    for name in child.children_by_field_name("name")])
                for name in names:
                    self.bind("loop", name, None, node.end_byte, node.parent)
            elif kind == "return_statement" and node.parent == self.root and node.named_children:
                values = node.named_children[0]
                self.returned = values.named_children[0] if values.named_children else None
        # A reassigned local is a variable, not an alias of its initial value.
        for node in walk(self.root):
            if node.type == "assignment_statement" and node.parent.type != "variable_declaration":
                for dest, _ in assignments(node):
                    binding = self.lookup(dest) if dest.type == "identifier" else None
                    if binding is not None:
                        binding.reassigned = True

    def bind(self, kind, node, value, visible, scope):
        if node is not None and node.type == "identifier":
            self.bindings[text(node)].append(Binding(kind, node, value, visible, scope))

    def lookup(self, node):
        best = None
        for binding in self.bindings.get(text(node), ()):
            if (binding.scope.start_byte <= node.start_byte < binding.scope.end_byte
                    and binding.visible <= node.start_byte and (best is None or binding.visible > best.visible)):
                best = binding
        return best

    def local_value(self, node):
        """Phase 2's path_of and resolve_functions follow local aliases through this method."""
        binding = self.lookup(node) if node is not None and node.type == "identifier" else None
        if binding is None or binding.kind not in {"local", "function"} or binding.reassigned:
            return None
        value = binding.value
        return value if value is not None and (binding.kind == "function" or value.end_byte <= node.start_byte) else None


class Mod:
    """All Lua files of one mod, a cross-file function index and the callback registrations."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.files = {}
        for path in sorted(self.directory.rglob("*.lua")):
            label = path.relative_to(self.directory).as_posix()
            self.files[label] = FactSource(label, path.read_bytes())
        self.all_files, self.loaded = self.files, self.load_order()
        if self.loaded is not None:
            self.files = {label: self.files[label] for label in sorted(self.loaded)}
        self.aliases = set()        # global names holding the mod object
        self.globals = set()        # other globals the mod assigns
        assigned = []               # (file, global name, value) of every global assignment
        for label, source in self.files.items():
            for node in walk(source.root):
                if node.type == "assignment_statement" and node.parent.type != "variable_declaration":
                    for dest, value in assignments(node):
                        if dest.type == "identifier" and source.lookup(dest) is None:
                            self.globals.add(text(dest))
                            assigned.append((label, text(dest), value))
                if node.type == "function_declaration" and not is_local_function(node):
                    name = node.child_by_field_name("name")
                    if name is not None and name.type == "identifier":
                        self.globals.add(text(name))
        # A global can receive the mod object through a local, another global or a module (`MyMod = mod`,
        # `MyMod = include("core")`), so resolve the assigned values until no new alias appears. Handlers
        # defined on one alias and registered through another then meet in the function index.
        changed = True
        while changed:
            changed = False
            for label, name, value in assigned:
                if name not in self.aliases and (contains_register(value) or
                                                 self.ref(label, value) == ("mod", "mod")):
                    self.aliases.add(name)
                    changed = True
        self.globals -= self.aliases
        self.index = defaultdict(list)
        for label, source in self.files.items():
            for node in walk(source.root):
                if node.type == "function_declaration" and not is_local_function(node):
                    key = self.function_key(label, node.child_by_field_name("name"))
                    if key:
                        self.index[key].append((label, node))
                elif node.type == "assignment_statement" and node.parent.type != "variable_declaration":
                    for dest, value in assignments(node):
                        if value is not None and value.type == "function_definition":
                            key = self.function_key(label, dest)
                            if key:
                                self.index[key].append((label, value))
        self.callbacks = []
        for label, source in self.files.items():
            for node, _, callback, handler, extra in source.callback_registrations():
                if imgui(call(node)[0]):
                    continue        # ImGui.AddCallback(element, type, fn) is an ImGui entry, below.
                name, tier = self.callback_id(source, callback)
                self.add(label, node, name, tier, handler, extra[0] if extra else None)
            for node in walk(source.root):
                if node.type != "function_call":
                    continue
                callee, args = call(node)
                function = imgui(callee)
                if function == "AddCallback" and len(args) >= 3:
                    kind = callback_name(args[1]).rsplit(".", 1)[-1]
                    self.add(label, node, f"ImGui.AddCallback({kind})", "imgui", args[2], args[0])
                elif function:
                    # Element constructors such as ImGui.AddButton take their click or change callback inline.
                    for arg in args:
                        if arg.type in FUNCTIONS or (arg.type in INDEX or arg.type == "identifier") and self.resolve(
                                label, arg):
                            self.add(label, node, f"ImGui.{function}", "imgui", arg, args[1] if len(args) > 1 else None)

    @staticmethod
    def callback_id(source, node):
        """(name, tier) of a registration's callback ID; tier "unknown" when the ID is computed at run time."""
        while node.type == "identifier" and source.local_value(node) is not None:
            node = source.local_value(node)
        if node.type in {"number", "string"}:
            return classify(callback_name(node))
        if node.type == "dot_index_expression":
            table = node.child_by_field_name("table")
            while table.type == "identifier" and source.local_value(table) is not None:
                table = source.local_value(table)
            if text(table) in {"ModCallbacks", "IsaacCS"}:
                return classify(field(node))
        return snippet(node), "unknown"

    def add(self, label, node, name, tier, handler, extra):
        self.callbacks.append({"node": node, "file": label, "callback": name, "tier": tier, "handler": handler,
                               "functions": self.resolve(label, handler), "extra": extra})

    def load_order(self):
        """Files reachable from main.lua through literal include/require, or None if any load is dynamic."""
        loaded, queue = set(), ["main.lua"] if "main.lua" in self.files else []
        while queue:
            label = queue.pop()
            if label in loaded:
                continue
            loaded.add(label)
            for node in walk(self.files[label].root):
                if node.type != "function_call":
                    continue
                callee, args = call(node)
                if text(callee) not in {"include", "require", "dofile", "loadfile"}:
                    continue
                name = literal(args[0]) if args else None
                if name is None:
                    return None
                name = name.removesuffix(".lua").replace(".", "/") + ".lua" if text(callee) in {
                    "include", "require"} else name
                if name in self.files:
                    queue.append(name)
        return loaded

    def function_key(self, label, name):
        if name is None:
            return None
        if name.type == "identifier":
            return text(name)
        table = name.child_by_field_name("table")
        key = field(name)
        base = self.ref(label, table)
        return f"{base[1]}.{key}" if base and key else None

    def module(self, label, node):
        """Resolve include("a.b") or require("a.b") to the table that file returns."""
        callee, args = call(node)
        if text(callee) not in {"include", "require"} or not args or literal(args[0]) is None:
            return None
        name = literal(args[0]).removesuffix(".lua").replace(".", "/") + ".lua"
        source = self.files.get(name)
        if source is None or source.returned is None:
            return None
        return self.ref(name, source.returned)

    def ref(self, label, node, depth=0):
        """Name the table an expression stands for, as ("mod"|"global"|"local", path), or None.

        Function keys use it, so that `function M.draw` in one file and `hud.draw` in another, or a handler
        defined on one alias of the mod and registered through another, meet on the same path.
        """
        if node is None or depth > 12:
            return None
        source = self.files[label]
        parts = []
        while node.type in INDEX or node.type == "parenthesized_expression":
            if node.type == "parenthesized_expression":
                node = node.named_children[0] if node.named_children else None
                if node is None:
                    return None
                continue
            parts.append(field(node) or "[]")
            node = node.child_by_field_name("table")
        suffix = "".join(part if part == "[]" else "." + part for part in reversed(parts))
        if node.type == "function_call":
            if text(call(node)[0]) == "RegisterMod":
                return "mod", "mod" + suffix
            found = self.module(label, node)
            return (found[0], found[1] + suffix) if found else None
        if node.type != "identifier":
            return None
        name = text(node)
        if name == "self":
            method = node.parent
            while method is not None and not (method.type == "function_declaration" and
                                              (method.child_by_field_name("name") or node).type ==
                                              "method_index_expression"):
                method = method.parent
            if method is not None:
                base = self.ref(label, method.child_by_field_name("name").child_by_field_name("table"), depth + 1)
                return (base[0], base[1] + suffix) if base else None
        binding = source.lookup(node)
        if binding is None:
            if name in self.aliases:
                return "mod", "mod" + suffix
            if name in self.globals:
                return "global", name + suffix
            return None
        if binding.kind != "local":
            return None
        value = None if binding.reassigned else binding.value
        if value is not None and contains_register(value):
            return "mod", "mod" + suffix
        if value is not None and (value.type in INDEX or value.type in {"identifier", "function_call",
                                                                         "parenthesized_expression"}):
            followed = self.ref(label, value, depth + 1)
            if followed:
                return followed[0], followed[1] + suffix
        return "local", f"local:{label}:{name}{suffix}"

    def resolve(self, label, node):
        """Resolve a callee or handler expression to [(file, function node)]."""
        if node is None:
            return []
        if node.type in FUNCTIONS:
            return [(label, node)]
        source = self.files[label]
        if node.type == "identifier":
            binding = source.lookup(node)
            if binding is not None:
                if binding.kind == "function":
                    return [(label, binding.value)]
                value = binding.value
                if binding.kind == "local" and value is not None:
                    if value.type == "function_definition":
                        return [(label, value)]
                    if value.type in INDEX or value.type == "identifier":
                        return self.resolve(label, value)
                return []
            return list(self.index.get(text(node), []))
        if node.type in INDEX:
            base = self.ref(label, node.child_by_field_name("table"))
            key = field(node)
            return list(self.index.get(f"{base[1]}.{key}", [])) if base and key else []
        return []


def extract(directory):
    mod = Mod(directory)
    callbacks = []
    for entry in sorted(mod.callbacks, key=lambda item: (item["file"], item["node"].start_byte)):
        callbacks.append({
            "site": site(entry["file"], entry["node"]), "callback": entry["callback"], "tier": entry["tier"],
            "handlers": [site(label, function) for label, function in entry["functions"]],
            "handler_expression": None if entry["functions"] else snippet(entry["handler"]),
            "filter": snippet(entry["extra"]) if entry["extra"] is not None else None})
    return {
        "files": [{"path": label, "lines": source.root.end_point.row + 1,
                   "loaded": None if mod.loaded is None else label in mod.loaded}
                  for label, source in mod.all_files.items()],
        "callbacks": callbacks,
        "summary": {
            "lua_files": len(mod.files),
            "lua_lines": sum(source.root.end_point.row + 1 for source in mod.files.values()),
            "callbacks_by_tier": {tier: count for tier in TIERS
                                  if (count := sum(entry["tier"] == tier for entry in callbacks))},
            "unresolved_handlers": sum(entry["handler_expression"] is not None for entry in callbacks),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mod")
    parser.add_argument("--output", type=Path, default=ROOT / ".phase3")
    args = parser.parse_args()
    try:
        lock = read_lock(args.mod)
        source = original(args.mod, lock)
        facts = {"mod": args.mod, "version": lock["version"], "register_name": lock["register_name"],
                 "source": f".upstream/{args.mod}", **extract(source)}
        destination = args.output / args.mod / "facts.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(facts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, ParseError) as error:
        parser.exit(1, f"extract: {error}\n")
    summary = facts["summary"]
    print(f"{destination.relative_to(ROOT) if destination.is_relative_to(ROOT) else destination}")
    print(f"{summary['lua_files']} Lua files, {summary['lua_lines']} lines; callbacks {summary['callbacks_by_tier']}")
    if summary["callbacks_by_tier"].get("unknown"):
        print(f"{summary['callbacks_by_tier']['unknown']} callbacks with run-time IDs: find their tier in the source")
    if summary["unresolved_handlers"]:
        print(f"{summary['unresolved_handlers']} handlers not resolved: see handler_expression")


if __name__ == "__main__":
    main()
