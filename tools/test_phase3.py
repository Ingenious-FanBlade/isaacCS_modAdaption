"""Regression tests for phase 3: callback extraction, split validation and the pending-task checks."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import check_phase2
from check_phase2 import placeholder, run_lua
from phase3.callbacks import BY_NAME, classify
from phase3.extract import extract
from tasks import check_analyses


def write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def facts(files):
    with TemporaryDirectory() as folder:
        write(Path(folder), files)
        return extract(Path(folder))


def registered(result):
    return {entry["site"]: (entry["callback"], entry["tier"], entry["handlers"]) for entry in result["callbacks"]}


class CallbackTest(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(classify("MC_POST_RENDER")[1], "display")
        self.assertEqual(classify("MC_HUD_RENDER")[1], "display")
        self.assertEqual(classify("MC_HUD_UPDATE")[1], "hud")
        self.assertEqual(classify("MC_POST_UPDATE")[1], "host")
        self.assertEqual(classify("CLIENT_STATE_CHANGED")[1], "client")
        self.assertEqual(classify(2), ("MC_POST_RENDER", "display"))

    def test_name_rule_exceptions(self):
        # references/rules.md states the tiers as a name rule; its exceptions must match the table.
        self.assertEqual({name for name in BY_NAME if "RENDER" not in name and "HUD" not in name},
                         {"MC_GET_SHADER_PARAMS", "MC_PRE_GET_LIGHTING_ALPHA", "MC_MENU_INPUT_ACTION",
                          "MC_PRE_SFX_PLAY", "MC_POST_SFX_PLAY", "MC_PRE_MUSIC_PLAY", "MC_PRE_MUSIC_LAYER_TOGGLE",
                          "MC_PRE_MUSIC_PLAY_JINGLE"})


class ExtractTest(unittest.TestCase):
    def test_registration_forms_and_handlers(self):
        result = facts({"main.lua": """local mod = RegisterMod("Fixture", 1)
local hud = include("hud")
local CB = ModCallbacks
local HUD_ID = CB.MC_HUD_RENDER
function mod:onHud() end
local function onUpdate() end
mod:AddCallback(HUD_ID, mod.onHud)
mod:AddPriorityCallback(CB.MC_POST_UPDATE, CallbackPriority.LATE, onUpdate)
Isaac.AddCallback(mod, 2, hud.draw)
mod:AddCallback(ModCallbacks.MC_POST_NPC_RENDER, function() end, EntityType.ENTITY_GAPER)
mod:AddCallback("FIXTURE_EVENT", onUpdate)
for _, entry in ipairs(hud.extra) do mod:AddCallback(entry.id, entry.fn) end
""", "hud.lua": """local M = { extra = {} }
function M.draw() end
return M
""", "unused.lua": "return 1\n"})
        self.assertEqual(registered(result), {
            "main.lua:7": ("MC_HUD_RENDER", "display", ["main.lua:5"]),
            "main.lua:8": ("MC_POST_UPDATE", "host", ["main.lua:6"]),
            "main.lua:9": ("MC_POST_RENDER", "display", ["hud.lua:2"]),
            "main.lua:10": ("MC_POST_NPC_RENDER", "display", ["main.lua:10"]),
            # A custom callback is an unknown ID, which IsaacCS blocks on clients.
            "main.lua:11": ("FIXTURE_EVENT", "host", ["main.lua:6"]),
            # An ID computed at run time could be any tier.
            "main.lua:12": ("entry.id", "unknown", [])})
        entries = {entry["site"]: entry for entry in result["callbacks"]}
        self.assertEqual(entries["main.lua:10"]["filter"], "EntityType.ENTITY_GAPER")
        # A handler the extractor cannot follow is listed for the agent to read in the source.
        self.assertEqual(entries["main.lua:12"]["handler_expression"], "entry.fn")
        self.assertEqual(result["summary"]["unresolved_handlers"], 1)
        self.assertEqual(result["summary"]["callbacks_by_tier"], {"display": 3, "host": 2, "unknown": 1})
        self.assertEqual({entry["path"]: entry["loaded"] for entry in result["files"]},
                         {"hud.lua": True, "main.lua": True, "unused.lua": False})

    def test_handlers_through_global_aliases(self):
        # The mod object reaches globals through a module's return value, another global and a method's self;
        # handlers defined on one name and registered through another still resolve.
        result = facts({"core.lua": """local mod = RegisterMod("Fixture", 1)
return mod
""", "main.lua": """Core = include("core")
Shared = Core
function Core:init() Owner = self end
function Shared.onRender() end
function Owner.onUpdate() end
Other = {}
function Other.draw() end
Core:AddCallback(ModCallbacks.MC_POST_RENDER, Core.onRender)
Core:AddCallback(ModCallbacks.MC_POST_UPDATE, Shared.onUpdate)
Core:AddCallback(ModCallbacks.MC_POST_HUD_RENDER, Other.draw)
"""})
        self.assertEqual([entry["handlers"] for entry in result["callbacks"]],
                         [["main.lua:4"], ["main.lua:5"], ["main.lua:7"]])

    def test_imgui_entries_run_on_clients(self):
        result = facts({"main.lua": """local mod = RegisterMod("Fixture", 1)
local function toggled(value) end
ImGui.CreateMenu("FixMenu", "Fixture")
ImGui.AddElement("FixMenu", "FixReset", ImGuiElement.Button, "Reset")
ImGui.AddCallback("FixReset", ImGuiCallback.Clicked, function() end)
ImGui.AddButton("FixMenu", "FixGo", "Go", function() end, false)
ImGui.AddCheckbox("FixMenu", "FixShow", "Show", toggled, true)
"""})
        self.assertEqual(registered(result), {
            "main.lua:5": ("ImGui.AddCallback(Clicked)", "imgui", ["main.lua:5"]),
            "main.lua:6": ("ImGui.AddButton", "imgui", ["main.lua:6"]),
            "main.lua:7": ("ImGui.AddCheckbox", "imgui", ["main.lua:2"])})
        self.assertEqual([entry["filter"] for entry in result["callbacks"]], ['"FixReset"', '"FixGo"', '"FixShow"'])
        self.assertEqual(result["summary"]["callbacks_by_tier"], {"imgui": 3})

    def test_dynamic_loads(self):
        result = facts({"main.lua": """local mod = RegisterMod("Fixture", 1)
local part = "extra"
include(part)
""", "extra.lua": "return 1\n"})
        # A dynamic include makes the load order unknown: every file counts.
        self.assertEqual({entry["loaded"] for entry in result["files"]}, {None})


def task(id, mod, kind, declarations=(), local_only=None):
    return {"id": id, "mod": mod, "kind": kind, "scope": [f"adapters/{mod}/features/{id}.lua"], "depends_on": [],
            "declarations": list(declarations), "local_only": local_only or {}, "failure_modes": ["x"],
            "acceptance": {"trigger": ["x"], "expect": "x"}, "size": "S"}


def analysis(classification, wiring=(), render_reads=(), features=()):
    return {"classification": classification, "register_name": "Demo", "callbacks": {"MC_POST_RENDER": "x"},
            "render_reads": list(render_reads), "wiring": list(wiring), "directory_references": [],
            "features": list(features)}


class AnalysisTest(unittest.TestCase):
    def check(self, tasks, table):
        return check_analyses({entry["id"]: entry for entry in tasks}, {"demo": table})

    def test_valid_wiring_split(self):
        tasks = [task("demo-wiring", "demo", "wiring"),
                 task("demo-hud", "demo", "feature", [{"kind": "State", "name": "score"}], {"player.name": "local"})]
        point = {"point": "GetPlayer(0)", "task": "demo-wiring", "hook": "getPlayer()", "implementation": "x"}
        errors, warnings = self.check(tasks, analysis("wiring", [point], ["mod.score", "player.name"],
                                                      [{"name": "HUD", "task": "demo-hud", "summary": "x"}]))
        self.assertEqual((errors, warnings), ([], []))

    def test_ownership_coverage_and_classification(self):
        tasks = [task("demo-wiring", "demo", "wiring"), task("demo-hud", "demo", "feature")]
        point = {"point": "GetPlayer(0)", "task": "demo-hud", "hook": "getPlayer()", "implementation": "x"}
        errors, _ = self.check(tasks, analysis("wiring", [point], ["mod.score"],
                                               [{"name": "HUD", "task": "demo-gone", "summary": "x"}]))
        text = "\n".join(errors)
        for message in ("belongs to feature task demo-hud", "wiring task demo-wiring owns no wiring point",
                        "render read mod.score needs", "belongs to unknown task demo-gone"):
            self.assertIn(message, text)
        errors, _ = self.check(tasks, analysis("direct"))
        self.assertIn("a direct mod has no wiring points or wiring tasks", "\n".join(errors))
        errors, _ = self.check(tasks, {**analysis("wiring"), "wiring": [{**point, "hook": "getPlayer"}]})
        self.assertIn("$.wiring[0].hook", "\n".join(errors))

    def test_small_mod_split_into_several_features(self):
        tasks = [task("demo-a", "demo", "feature", [{"kind": "State", "name": "a"}]),
                 task("demo-b", "demo", "feature", [{"kind": "EntityData", "name": "b"}])]
        errors, warnings = self.check(tasks, analysis("direct", render_reads=["mod.a", "data.b"]))
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)


class PendingTest(unittest.TestCase):
    lua = "lua5.4"

    def test_placeholders_and_pending_tasks(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            write(root, {"adapters/demo/features/a.lua": "-- The demo-a task replaces this placeholder.\nreturn false\n",
                         "adapters/demo/features/b.lua": "return function(cs, mod) end\n",
                         "patches/demo/001-hooks.patch": "x"})
            self.assertTrue(placeholder(root / "adapters/demo/features/a.lua"))
            self.assertFalse(placeholder(root / "adapters/demo/features/b.lua"))
            with mock.patch.object(check_phase2, "ROOT", root):
                self.assertTrue(check_phase2.pending(task("a", "demo", "feature")))
                self.assertFalse(check_phase2.pending(task("b", "demo", "feature")))
                wiring = {**task("w", "demo", "wiring"), "scope": ["patches/demo/002-next.patch"]}
                self.assertTrue(check_phase2.pending(wiring))
                wiring["scope"].append("patches/demo/001-hooks.patch")
                self.assertFalse(check_phase2.pending(wiring))

    def run_spec(self, body, cases, *, pending=False, manual=False):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            spec = root / "demo_spec.lua"
            spec.write_text("return function(spec)\n" + body + "\nend\n", encoding="utf-8")
            options = {"path": str(spec), "label": "demo_spec.lua", "cases": cases, "adapter": str(root),
                       "manual": manual, "pending": pending}
            return run_lua(self.lua, "spec.lua", options, root).decode("utf-8").strip()

    def test_pending_specs_and_manual_gating(self):
        failing = 'spec.case("a", function() error("not yet") end)\nspec.case("b", function() end)'
        self.assertEqual(self.run_spec(failing, ["a", "b"], pending=True),
                         "demo_spec.lua: pending task, 1 of 2 cases fail until it is implemented")
        with self.assertRaisesRegex(ValueError, "not yet"):
            self.run_spec(failing, ["a", "b"])
        # Pending specs still have to match the failure modes one to one.
        with self.assertRaisesRegex(ValueError, "Missing specification: c"):
            self.run_spec(failing, ["a", "b", "c"], pending=True)
        manual = 'spec.manual("a", "patch-apply")'
        with self.assertRaisesRegex(ValueError, "only for wiring tasks of workshop mods"):
            self.run_spec(manual, ["a"])
        self.assertEqual(self.run_spec(manual, ["a"], manual=True), "demo_spec.lua: 1 verified by patch-apply")
        with self.assertRaisesRegex(ValueError, "needs"):
            self.run_spec('spec.manual("a", "review")', ["a"], manual=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lua", default=PendingTest.lua)
    args, unittest_args = parser.parse_known_args()
    PendingTest.lua = args.lua
    unittest.main(argv=[__file__, *unittest_args])
