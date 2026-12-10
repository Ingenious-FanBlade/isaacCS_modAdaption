"""Client callback tiers for fact extraction.

The table mirrors ModApiCallbackAllowedInPhase in IsaacCS mod/src/game/mods/mod_api.cpp, working tree on
cba382c5e11d09a1900740f56ede707ec64fea0f. Any callback outside it runs only on the Host.
Run this file with --isaaccs <IsaacCS checkout> to compare the table with that source.
"""

import argparse
from pathlib import Path
import re
import sys


# display: native display scope; hud: local HUD maintenance; menu: main, character-select and pause screens;
# audio: local sounds only (replayed Host audio skips these). IsaacCS CLIENT_* callbacks are tier "client".
# Any other ModCallbacks ID runs only on the Host. In REPENTOGON 1.1.3 that comes down to: every callback whose
# name contains RENDER or HUD, plus the eight listed here without either word (references/rules.md says so too).
# ImGui callbacks never pass RunCallbackInternal: REPENTOGON calls them itself on every machine, tier "imgui".
TIERS = {
    "display": {
        2: "MC_POST_RENDER", 21: "MC_GET_SHADER_PARAMS", 25: "MC_POST_FAMILIAR_RENDER", 28: "MC_POST_NPC_RENDER",
        32: "MC_POST_PLAYER_RENDER", 36: "MC_POST_PICKUP_RENDER", 41: "MC_POST_TEAR_RENDER",
        45: "MC_POST_PROJECTILE_RENDER", 49: "MC_POST_LASER_RENDER", 52: "MC_POST_KNIFE_RENDER",
        56: "MC_POST_EFFECT_RENDER", 59: "MC_POST_BOMB_RENDER", 1022: "MC_HUD_RENDER", 1024: "MC_POST_HUD_RENDER",
        1027: "MC_PRE_HISTORYHUD_RENDER", 1028: "MC_POST_HISTORYHUD_RENDER", 1038: "MC_PRE_RENDER_PLAYER_HEAD",
        1039: "MC_PRE_RENDER_PLAYER_BODY", 1044: "MC_POST_ROOM_RENDER_ENTITIES", 1045: "MC_POST_RENDER_PLAYER_HEAD",
        1046: "MC_POST_RENDER_PLAYER_BODY", 1079: "MC_POST_PLAYERHUD_RENDER_ACTIVE_ITEM",
        1080: "MC_PRE_FAMILIAR_RENDER", 1081: "MC_PRE_NPC_RENDER", 1082: "MC_PRE_PLAYER_RENDER",
        1083: "MC_PRE_PICKUP_RENDER", 1084: "MC_PRE_TEAR_RENDER", 1085: "MC_PRE_PROJECTILE_RENDER",
        1086: "MC_PRE_KNIFE_RENDER", 1087: "MC_PRE_EFFECT_RENDER", 1088: "MC_PRE_BOMB_RENDER",
        1089: "MC_PRE_SLOT_RENDER", 1090: "MC_POST_SLOT_RENDER", 1091: "MC_POST_PLAYERHUD_RENDER_HEARTS",
        1102: "MC_POST_NIGHTMARE_SCENE_RENDER", 1106: "MC_PRE_BACKDROP_RENDER_WALLS",
        1107: "MC_PRE_BACKDROP_RENDER_FLOOR", 1108: "MC_PRE_BACKDROP_RENDER_WATER",
        1109: "MC_POST_BACKDROP_PRE_RENDER_WALLS", 1118: "MC_PRE_PLAYERHUD_RENDER_HEARTS",
        1119: "MC_PRE_PLAYERHUD_RENDER_ACTIVE_ITEM", 1135: "MC_PRE_RENDER", 1139: "MC_POST_ITEM_OVERLAY_RENDER",
        1150: "MC_PRE_GET_LIGHTING_ALPHA", 1151: "MC_PRE_RENDER_GRID_LIGHTING",
        1152: "MC_PRE_RENDER_ENTITY_LIGHTING", 1264: "MC_PRE_PLAYERHUD_TRINKET_RENDER",
        1272: "MC_POST_ROOM_TRANSITION_RENDER", 1293: "MC_PRE_PLAYERHUD_RENDER_INVENTORY",
        1294: "MC_POST_PLAYERHUD_RENDER_INVENTORY", 1295: "MC_PRE_PLAYERHUD_RENDER_POOP_SPELL_QUEUE",
        1296: "MC_POST_PLAYERHUD_RENDER_POOP_SPELL_QUEUE", 1297: "MC_PRE_PLAYERHUD_RENDER_CRAFTING_TABLE",
        1298: "MC_POST_PLAYERHUD_RENDER_CRAFTING_TABLE", 1432: "MC_PRE_GRID_ENTITY_SPIKES_RENDER",
        1433: "MC_POST_GRID_ENTITY_SPIKES_RENDER", 1434: "MC_PRE_GRID_ENTITY_WEB_RENDER",
        1435: "MC_POST_GRID_ENTITY_WEB_RENDER", 1436: "MC_PRE_GRID_ENTITY_TNT_RENDER",
        1437: "MC_POST_GRID_ENTITY_TNT_RENDER", 1438: "MC_PRE_GRID_ENTITY_TRAPDOOR_RENDER",
        1439: "MC_POST_GRID_ENTITY_TRAPDOOR_RENDER", 1440: "MC_PRE_GRID_ENTITY_STAIRCASE_RENDER",
        1441: "MC_POST_GRID_ENTITY_STAIRCASE_RENDER", 1444: "MC_PRE_GRID_ENTITY_DECORATION_RENDER",
        1445: "MC_POST_GRID_ENTITY_DECORATION_RENDER", 1446: "MC_PRE_GRID_ENTITY_DOOR_RENDER",
        1447: "MC_POST_GRID_ENTITY_DOOR_RENDER", 1448: "MC_PRE_GRID_ENTITY_FIRE_RENDER",
        1449: "MC_POST_GRID_ENTITY_FIRE_RENDER", 1450: "MC_PRE_GRID_ENTITY_LOCK_RENDER",
        1451: "MC_POST_GRID_ENTITY_LOCK_RENDER", 1452: "MC_PRE_GRID_ENTITY_TELEPORTER_RENDER",
        1453: "MC_POST_GRID_ENTITY_TELEPORTER_RENDER", 1454: "MC_PRE_GRID_ENTITY_PIT_RENDER",
        1455: "MC_POST_GRID_ENTITY_PIT_RENDER", 1456: "MC_PRE_GRID_ENTITY_POOP_RENDER",
        1457: "MC_POST_GRID_ENTITY_POOP_RENDER", 1458: "MC_PRE_GRID_ENTITY_ROCK_RENDER",
        1459: "MC_POST_GRID_ENTITY_ROCK_RENDER", 1460: "MC_PRE_GRID_ENTITY_PRESSUREPLATE_RENDER",
        1461: "MC_POST_GRID_ENTITY_PRESSUREPLATE_RENDER", 1462: "MC_PRE_GRID_ENTITY_WALL_RENDER",
        1463: "MC_POST_GRID_ENTITY_WALL_RENDER", 1479: "MC_PRE_MINIMAP_RENDER", 1480: "MC_POST_MINIMAP_RENDER",
    },
    "hud": {
        1020: "MC_HUD_UPDATE", 1021: "MC_POST_HUD_UPDATE", 1029: "MC_POST_HISTORYHUD_RECOMPUTE",
    },
    "menu": {
        1464: "MC_MENU_INPUT_ACTION", 1023: "MC_MAIN_MENU_RENDER", 1329: "MC_PRE_RENDER_CHARACTER_SELECT_PAGE",
        1330: "MC_POST_RENDER_CHARACTER_SELECT_PAGE", 1331: "MC_PRE_RENDER_CHARACTER_SELECT_PORTRAIT",
        1332: "MC_POST_RENDER_CHARACTER_SELECT_PORTRAIT", 1333: "MC_PRE_RENDER_CUSTOM_CHARACTER_MENU",
        1216: "MC_PRE_COMPLETION_MARKS_RENDER", 1217: "MC_POST_COMPLETION_MARKS_RENDER",
        1218: "MC_PRE_PAUSE_SCREEN_RENDER", 1219: "MC_POST_PAUSE_SCREEN_RENDER",
    },
    "audio": {
        1030: "MC_PRE_SFX_PLAY", 1031: "MC_POST_SFX_PLAY", 1034: "MC_PRE_MUSIC_PLAY",
        1035: "MC_PRE_MUSIC_LAYER_TOGGLE", 1094: "MC_PRE_MUSIC_PLAY_JINGLE",
    },
}
CLIENT_TIERS = ("display", "hud", "menu", "audio", "client", "imgui")
BY_ID = {number: (name, tier) for tier, names in TIERS.items() for number, name in names.items()}
BY_NAME = {name: (number, tier) for number, (name, tier) in BY_ID.items()}
SOURCE_TIERS = {
    "ClientNativeDisplayCallbacks()": "display", "ClientHudUpdateCallbacks()": "hud",
    "ClientHudPostUpdateCallbacks()": "hud", "menu_input && ClientCallbackInStableMenu()": "menu",
    "ClientCallbackMenuAllowed()": "menu", "ClientCallbackMenuAllowed() || ClientPauseRenderCallbacks()": "menu",
    "ClientPauseRenderCallbacks()": "menu", "!replay_audio": "audio",
}


def classify(callback):
    """Return (name, tier) for a ModCallbacks name, an IsaacCS CLIENT_* name or a numeric ID."""
    if isinstance(callback, int) or (isinstance(callback, str) and callback.isdigit()):
        number = int(callback)
        return BY_ID.get(number, (str(number), "host"))
    name = callback.rsplit(".", 1)[-1]
    if name.startswith("CLIENT_"):
        return name, "client"
    return name, BY_NAME.get(name, (None, "host"))[1]


def from_source(source):
    """Parse the allow switch of mod_api.cpp into {id: (name, tier)}."""
    body = source[source.index("bool ModApiCallbackAllowedInPhase"):]
    body = body[:body.index("default:")]
    constants = {name: int(value) for name, value in re.findall(r"constexpr int (k\w+)=(\d+);", source)}
    result, pending = {}, []
    for line in body.splitlines():
        if case := re.match(r"\s*case (\w+): // (\w+)", line):
            pending.append((int(case[1]) if case[1].isdigit() else constants[case[1]], case[2]))
        elif (returned := re.match(r"\s*return (.+);", line)) and pending:
            tier = SOURCE_TIERS.get(returned[1])
            if tier is None:
                raise ValueError(f"Unknown client callback condition: {returned[1]}")
            result.update((number, (name, tier)) for number, name in pending)
            pending = []
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isaaccs", type=Path, required=True)
    args = parser.parse_args()
    root = args.isaaccs / "mod/src/game/mods"
    source = (root / "mod_api.cpp").read_text(encoding="utf-8") + (root / "mod_api.h").read_text(encoding="utf-8")
    current = from_source(source)
    changes = sorted(set(current.items()) ^ set(BY_ID.items()))
    for number, (name, tier) in changes:
        print(f"{'+' if current.get(number) == (name, tier) else '-'} {number} {name} {tier}")
    sys.exit(1 if changes else 0)


if __name__ == "__main__":
    main()
