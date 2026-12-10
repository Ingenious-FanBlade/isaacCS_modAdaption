"""Regression tests for phase 2's Lua rules, collector, and PR comment binding."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_phase2 import SDK, build_manifest, parse_manifests, run_lua
from phase2.lua_rules import Source
from phase2_comment import match_pr, render_comment


class LuaRulesTest(unittest.TestCase):
    def test_client_writes_and_container_mutations(self):
        source = Source("feature.lua", b"""
local function write()
  mod.state = mod.state or {}
  local state = mod.state
  table.sort(state)
  state[1] = 5
end
mod:AddPriorityCallback(ModCallbacks.MC_POST_RENDER, 0, write)
cs.AddCallback(mod, cs.CLIENT_ENTITY_INSTALLED, function(ent)
  local data = ent:GetData()
  rawset(data, 'hp', 3)
end)
""")
        errors = "\n".join(source.risk_errors({"mod.state", "data.hp"}))
        for message in ("writes declared state mod.state", "table.sort", "mod.state[]", "rawset"):
            self.assertIn(message, errors)

    def test_host_guards_and_local_state(self):
        source = Source("feature.lua", b"""
mod:AddCallback(ModCallbacks.MC_POST_RENDER, function()
  if ready and not cs.IsClient() then mod.rooms = 5 end
  table.sort(local_view)
  if cs.IsClient() or disabled then return end
  mod.rooms = 8
end)
""")
        self.assertEqual(list(source.risk_errors({"mod.rooms"})), [])

    def test_setter_side_effects_and_debug(self):
        source = Source("feature.lua", b"""
local function apply(v)
  mod.count = mod.count + 1
  SFXManager():Play(2)
  mod.value = v
end
local options = { set = apply }
cs.State(mod, 'value', options)
local library = _G['debug']
local example = 'debug.getinfo()'
""")
        errors = "\n".join(source.risk_errors(set()))
        self.assertIn("relative to its previous value", errors)
        self.assertIn("SFXManager():Play", errors)
        self.assertEqual(len(list(source.static_errors())), 1)


class DeclarationTest(unittest.TestCase):
    lua = "lua5.4"

    def load(self, body, directory):
        path = directory / "main.lua"
        path.write_text('''local cs = include("isaaccs_sdk")
local compat = RegisterMod("Compatibility", 1)
cs.Declare(compat, "1")
cs.WhenModLoaded("Fixture", function(mod)
  cs.Declare(mod, "1")
''' + body + "\nend)\n", encoding="utf-8")
        return path

    def test_normalized_declarations(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            self.load('''  cs.EntityData(mod, {type = 1000}, { zebra = "int", apple = "bool" })
  cs.State(mod, "state", { type = { struct = { b = "int", a = { string = { max = 3 } } } } })
  cs.Keys(mod, {Keyboard.KEY_F, Keyboard.KEY_A})''', directory)
            output = run_lua(self.lua, "manifest.lua", {"folder": folder, "target": "Fixture", "side": "host",
                                                       "patched": False, "hooks": []}, directory)
        original, _ = parse_manifests(output)
        self.assertEqual([row[1] for row in original[1]], ["apple", "zebra", "state", "keys"])
        self.assertTrue(original[1][2][2].endswith("struct{1:a=string(3);1:b=int;}"))
        self.assertEqual(original[1][3][2], "Keys 65,70")

    def test_invalid_registration_even_when_caught(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            self.load('  pcall(cs.State, mod, "invalid", { type = "unknown" })', directory)
            with self.assertRaisesRegex(ValueError, "finite IsaacCS type"):
                run_lua(self.lua, "manifest.lua", {"folder": folder, "target": "Fixture", "side": "host",
                                                   "patched": False, "hooks": []}, directory)

    def test_manifest_and_extension_key_budgets_and_side_parity(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            adapter = root / "adapters/demo"
            adapter.mkdir(parents=True)
            (root / "analysis").mkdir()
            (root / "upstream").mkdir()
            (adapter / "metadata.xml").write_text(
                "<metadata><name>Compat</name><directory>compat</directory><version>1</version></metadata>")
            (root / "analysis/demo.yml").write_text("render_reads: []\n")
            (root / "upstream/demo.lock").write_text(
                '{"directory":"demo_1","register_name":"Fixture","version":"1","workshop_id":"1","time_updated":1}')
            cases = [
                ('  cs.State(mod, ("a"):rep(62000), {type="int"})', "maximum 61440"),
                ('  local keys = {}\n  for i=1,65 do keys[i]=i end\n  cs.Keys(mod, keys)', "maximum 64"),
                ('  if cs.IsClient() then cs.State(mod, "a", {type="int"}) end', "Host and client declarations differ"),
            ]
            for body, error in cases:
                with self.subTest(error=error):
                    self.load(body, adapter)
                    with self.assertRaisesRegex(ValueError, error):
                        build_manifest(root, self.lua, root, SDK)


class CommentTest(unittest.TestCase):
    def test_fork_pr_requires_current_head_and_origin(self):
        repo = {"id": 1, "default_branch": "master"}
        report = {"head": "a" * 40, "base": "b" * 40, "diff": "```\n# heading", "truncated": False}
        run = {"head_sha": report["head"], "head_branch": "feature", "head_repository": {"id": 3},
               "id": 2, "run_attempt": 1}
        pr = {"state": "open", "head": {"ref": "feature", "sha": report["head"], "repo": {"id": 3}},
              "base": {"ref": "master", "repo": {"id": 1}}}
        self.assertTrue(match_pr(report, pr, run, repo))
        self.assertIn("    ```\n    # heading", render_comment(report, run))
        pr["head"]["repo"]["id"] = 4
        self.assertFalse(match_pr(report, pr, run, repo))
        pr["head"]["repo"]["id"] = 3
        pr["head"]["sha"] = "c" * 40
        self.assertFalse(match_pr(report, pr, run, repo))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lua", default=DeclarationTest.lua)
    args, unittest_args = parser.parse_known_args()
    DeclarationTest.lua = args.lua
    unittest.main(argv=[__file__, *unittest_args])
