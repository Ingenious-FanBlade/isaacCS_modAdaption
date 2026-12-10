"""AST checks for direct, statically identifiable violations of mod-api §8.2."""

from collections import defaultdict
import re

from tree_sitter import Language, Parser
import tree_sitter_lua


PARSER = Parser(Language(tree_sitter_lua.language()))
FUNCTIONS = {"function_definition", "function_declaration"}
MUTATIONS = {"table.sort", "table.insert", "table.remove", "table.move"}
EFFECT = re.compile(r"(?:Play(?:Sound|Music)?|Spawn\w*|AddCoins|AddCollectible|AddHearts|TakeDamage|"
                    r"GiveItem|RemoveCollectible|ExecuteCommand|SaveData|SendIntent|MarkDirty|Sprite|SFXManager)\Z")


def walk(node):
    """Yield named nodes in source order without recursion, so deeply nested mods do not overflow."""
    stack = [node]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.named_children))


def text(node):
    return node.text.decode("utf-8") if node is not None else ""


def literal(node):
    if node is not None and node.type == "string":
        value = text(node.child_by_field_name("content"))
        if "\\" not in value:
            return value
    return None


def field(node):
    value = node.child_by_field_name("field") or node.child_by_field_name("method")
    return text(value) if value is not None and value.type == "identifier" and node.type != "bracket_index_expression" else literal(value)


def assignments(node):
    lists = [child for child in node.named_children if child.type in {"variable_list", "expression_list"}]
    if lists:
        values = lists[1].children_by_field_name("value") if len(lists) == 2 else []
        for index, dest in enumerate(lists[0].children_by_field_name("name")):
            yield dest, values[index] if index < len(values) else None


def call(node):
    callee, args = node.child_by_field_name("name"), node.child_by_field_name("arguments")
    return callee, [arg for arg in args.named_children if arg.type != "comment"] if args else []


def callback_name(node):
    return (literal(node) or field(node) or text(node)) if node is not None else ""


def client_callback(name):
    return (name.startswith("CLIENT_") or
            (name.startswith("MC_") and ("RENDER" in name or "HUD" in name or name in {
                "MC_GET_SHADER_PARAMS", "MC_PRE_GET_LIGHTING_ALPHA", "MC_MENU_INPUT_ACTION"})))


def client_truth(expr):
    """Evaluate simple IsClient guards from the client's perspective."""
    if expr is not None and expr.type == "function_call":
        callee, _ = call(expr)
        if field(callee) == "IsClient":
            return True
    if expr is not None and expr.type == "unary_expression" and text(expr.child_by_field_name("operator")) == "not":
        value = client_truth(expr.child_by_field_name("operand"))
        return None if value is None else not value
    if expr is not None and expr.type == "parenthesized_expression":
        return client_truth(expr.named_children[0])
    if expr is not None and expr.type == "binary_expression":
        operator = text(expr.child_by_field_name("operator"))
        values = [client_truth(expr.child_by_field_name(side)) for side in ("left", "right")]
        if operator == "and" and False in values:
            return False
        if operator == "or" and True in values:
            return True
        if operator in {"and", "or"} and values[0] == values[1]:
            return values[0]
    return None


class Source:
    def __init__(self, path, source):
        self.path = path
        # Nodes keep neither their tree nor the source buffer that Node.text reads alive.
        self.source = source
        self.tree = PARSER.parse(source)
        self.root = self.tree.root_node
        self.locals = defaultdict(list)
        self.functions = defaultdict(list)
        for node in walk(self.root):
            if node.type == "function_declaration":
                self.functions[text(node.child_by_field_name("name"))].append(node)
            if node.type == "assignment_statement":
                for dest, value in assignments(node):
                    if node.parent.type == "variable_declaration":
                        self.locals[text(dest)].append((dest, value, node.parent.parent))
                    if value is not None and value.type == "function_definition":
                        self.functions[text(dest)].append(value)

    def diagnostic(self, node, message):
        return f"{self.path}:{node.start_point.row + 1}: {message}"

    def local_value(self, node):
        if node is None or node.type != "identifier":
            return None
        for dest, value, scope in reversed(self.locals[text(node)]):
            if dest.end_byte < node.start_byte < scope.end_byte and (value is None or value.end_byte <= node.start_byte):
                return value
        return None

    def path_of(self, node, *, follow=True):
        if node is None:
            return ""
        if node.type == "identifier":
            return (self.path_of(self.local_value(node)) if follow else "") or text(node)
        if node.type.endswith("index_expression"):
            base = self.path_of(node.child_by_field_name("table"), follow=follow)
            key = field(node)
            return base + ("." + key if key else "[]") if base else ""
        if node.type == "function_call":
            callee, _ = call(node)
            method = field(callee)
            if method == "GetData":
                return "data"
        return ""

    def static_errors(self):
        for node in walk(self.root):
            if node.is_error or node.is_missing:
                yield self.diagnostic(node, "Lua syntax error")
            if node.type == "identifier" and text(node) == "debug":
                if all(node.parent.child_by_field_name(key) != node for key in ("field", "name", "method")):
                    yield self.diagnostic(node, "debug library is forbidden")
            if node.type.endswith("index_expression") and self.path_of(node) in {"_G.debug", "_ENV.debug"}:
                yield self.diagnostic(node, "debug library is forbidden")

    def resolve_functions(self, node):
        if node is None:
            return []
        if node.type in FUNCTIONS:
            return [node]
        assigned = self.local_value(node)
        if assigned is not None:
            return self.resolve_functions(assigned)
        return self.functions.get(text(node), [])

    def callback_registrations(self):
        """Yield (call, owner, callback ID, handler, extra arguments) for AddCallback and AddPriorityCallback.

        mod:AddCallback(id, fn) has the owner in the callee; Isaac.AddCallback(mod, id, fn) and
        IsaacCS.AddCallback(mod, id, fn) pass it first. AddPriorityCallback puts a priority before fn.
        """
        for node in walk(self.root):
            if node.type != "function_call":
                continue
            callee, args = call(node)
            method = field(callee)
            if method not in {"AddCallback", "AddPriorityCallback"}:
                continue
            method_call = callee.type == "method_index_expression"
            offset = (not method_call) + (method == "AddPriorityCallback")
            if len(args) > offset + 1:
                owner = callee.child_by_field_name("table") if method_call else args[0]
                yield node, owner, args[int(not method_call)], args[offset + 1], args[offset + 2:]

    def risk_errors(self, synced):
        roots = []
        for _, _, callback, handler, _ in self.callback_registrations():
            if client_callback(callback_name(callback)):
                roots.extend((fn, "client") for fn in self.resolve_functions(handler))
        for node in walk(self.root):
            if node.type != "function_call":
                continue
            callee, args = call(node)
            method = field(callee)
            if method in {"State", "EntityState"} and len(args) >= 3:
                options = self.local_value(args[2]) or args[2]
                for item in options.named_children:
                    key = item.child_by_field_name("name")
                    if text(key) == "set" or literal(key) == "set":
                        roots.extend((fn, "set") for fn in self.resolve_functions(item.child_by_field_name("value")))
        visited = set()
        for fn, mode in roots:
            yield from self.check_function(fn, mode, synced, visited)

    def check_function(self, fn, mode, synced, visited):
        if (fn, mode) in visited:
            return
        visited.add((fn, mode))

        def is_synced(path):
            return any(path == key or path.startswith((key + ".", key + "[]")) for key in synced)

        def scan(node):
            if node is None or node.type in FUNCTIONS:
                return  # A nested function runs only if we follow a call to it.
            if mode == "client" and node.type in {"if_statement", "elseif_statement"}:
                condition = node.child_by_field_name("condition")
                yield from scan(condition)
                truth = client_truth(condition)
                if truth is not False:
                    yield from scan(node.child_by_field_name("consequence"))
                if truth is not True:
                    for alternative in node.children_by_field_name("alternative"):
                        yield from scan(alternative)
                return
            if node.type == "assignment_statement":
                for target, value in assignments(node):
                    if target.type == "identifier" and node.parent.type == "variable_declaration":
                        continue
                    path = self.path_of(target, follow=target.type != "identifier")
                    if mode == "client" and is_synced(path):
                        yield self.diagnostic(target, f"client callback writes declared state {path}")
                    if mode == "set" and value and value.type in {"binary_expression", "unary_expression"} and path:
                        operator = text(value.child_by_field_name("operator"))
                        if operator not in {"or", "and"} and any(self.path_of(part) == path for part in walk(value)):
                            yield self.diagnostic(target, f"set updates {path} relative to its previous value")
            if node.type == "function_call":
                callee, args = call(node)
                name = self.path_of(callee)
                if name in MUTATIONS and args:
                    mutated = args[4] if name == "table.move" and len(args) >= 5 else args[0]
                    if (mode == "client" and is_synced(self.path_of(mutated))) or mode == "set":
                        yield self.diagnostic(node, f"{mode} mutates a table in place with {name}")
                if mode == "client" and name == "rawset" and len(args) == 3:
                    container, key = self.path_of(args[0]), literal(args[1])
                    if is_synced(container) or (key and is_synced(f"{container}.{key}")):
                        yield self.diagnostic(node, "client callback writes declared state with rawset")
                if mode == "set" and EFFECT.fullmatch(field(callee) or name):
                    yield self.diagnostic(node, f"set has a side effect through {text(callee)}")
                for helper in self.resolve_functions(callee):
                    yield from self.check_function(helper, mode, synced, visited)
            for child in node.named_children:
                yield from scan(child)
                if child.type == "return_statement":
                    break
                if mode == "client" and child.type == "if_statement" and client_truth(child.child_by_field_name("condition")) is True:
                    body = child.child_by_field_name("consequence")
                    if body is not None and body.named_children and body.named_children[-1].type == "return_statement":
                        break

        body = fn.child_by_field_name("body")
        if body is not None:
            yield from scan(body)
