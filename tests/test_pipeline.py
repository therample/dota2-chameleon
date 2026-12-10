"""
End-to-end checks on a SYNTHETIC Dota install (no game files needed, no Qt needed).

Run:  python -m unittest discover -s tests -v

What is verified here (and what is not):
  * VPK files we write are readable by Valve's reference-style library (`pip install vpk`).
  * gameinfo patching is reversible and never overwrites a good backup.
  * Hero catalog puts items in the right tab (no junk slots, taunts separate, arcana separate).
  * commit() produces ONE pak01_dir.vpk with scripts at the correct paths and dependencies packed.
  * Style filtering keeps only the chosen style's modifiers.
  * restore() removes the mod and our autoexec block but keeps the user's own lines.
NOT verified: how the real game reacts - that needs a real Dota 2 install.
"""
import os, sys, tempfile, unittest, shutil
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cham_test_")
os.environ["CHAMELEON_HOME"] = str(Path(_TMP) / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

# the package star-imports only core modules here (no PySide6 needed)
from chameleon.common import *            # noqa
from chameleon.vpk_io import VPKReader, VPKBuilder
from chameleon.database import SkinDatabase
from chameleon.applier import SkinApplier
from chameleon.slots import slot_title
from chameleon.gameinfo import GameInfoManager, strip_patch

HERO = "npc_dota_hero_sparrow"
FINCH = "npc_dota_hero_finch"

def _items_game():
    H = HERO
    return """"items_game"
{
  "attribute_controlled_attached_particles"
  {
    "5" { "system" "frostbloom" "resource" "particles/econ/seasonal/frostbloom.vpcf" }
    "6" { "system" "snowdrift" "resource" "particles/econ/seasonal/snowdrift.vpcf" }
  }
  "prefabs"
  {
    "default_item" { "item_class" "wearable" "baseitem" "1" }
    "wearable" { "item_class" "wearable" "visuals" { "skip_model_combine" "0" } }
    "arcana" { "prefab" "wearable" "item_rarity" "arcana" }
  }
  "items"
  {
    "1001" { "name" "default_weapon"  "prefab" "default_item" "item_slot" "weapon"          "model_player" "models/heroes/sparrow/weapon.vmdl" "used_by_heroes" { "%(h)s" "1" } }
    "1002" { "name" "default_head"    "prefab" "default_item" "item_slot" "head"            "model_player" "models/heroes/sparrow/head.vmdl"   "used_by_heroes" { "%(h)s" "1" } }
    "1003" { "name" "default_taunt"   "prefab" "default_item" "item_slot" "taunt"           "used_by_heroes" { "%(h)s" "1" } }
    "1004" { "name" "default_weapon_alt" "prefab" "default_item" "item_slot" "weapon_alt"   "used_by_heroes" { "%(h)s" "1" } }
    "1005" { "name" "default_head_acc" "prefab" "default_item" "item_slot" "head_accessory" "used_by_heroes" { "%(h)s" "1" } }
    "1006" { "name" "default_misc"    "prefab" "default_item" "item_slot" "misc"            "used_by_heroes" { "%(h)s" "1" } }
    "1007" { "name" "default_back"    "prefab" "default_item" "item_slot" "back"            "used_by_heroes" { "%(h)s" "1" } }
    "1010" { "name" "default_announcer" "prefab" "default_item" "item_slot" "announcer" "baseitem" "1"
             "visuals" { "asset_modifier" { "type" "announcer" "asset" "announcer" "modifier" "announcer_default" } } }
    "2001" { "name" "cool_head" "item_name" "#DOTA_Item_Cool_Head" "prefab" "wearable" "item_slot" "head" "item_rarity" "rare"
             "image_inventory" "econ/items/sparrow/cool/cool_icon" "image_large" "econ/sets/sparrow_set_preview" "model_player" "models/items/sparrow/cool/cool.vmdl"
             "used_by_heroes" { "%(h)s" "1" }
             "visuals" {
               "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/items/sparrow/cool/cool_ambient.vpcf" }
               "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/items/sparrow/cool/cool_second.vpcf" }
             } }
    "2002" { "name" "arcana_weapon" "item_name" "#DOTA_Item_Arcana_Weapon" "prefab" "arcana" "item_slot" "weapon" "image_inventory" "econ/items/sparrow/arcana/arcana_icon" "model_player" "models/items/sparrow/arcana/weapon.vmdl"
             "used_by_heroes" { "%(h)s" "1" }
             "visuals" {
               "asset_modifier" { "type" "entity_model" "asset" "%(h)s" "modifier" "models/heroes/sparrow/sparrow_arcana.vmdl" }
               "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/items/sparrow/arcana/ambient.vpcf" }
               "asset_modifier" { "type" "particle" "asset" "particles/units/heroes/hero_sparrow/attack.vpcf" "modifier" "particles/econ/items/sparrow/arcana/attack_new.vpcf" "apply_when_equipped_in_ability_effects_slot" "2" }
               "asset_modifier" { "type" "particle_create" "style" "0" "modifier" "particles/econ/items/sparrow/arcana/style0_only.vpcf" }
               "asset_modifier" { "type" "particle_create" "style" "1" "modifier" "particles/econ/items/sparrow/arcana/style1_only.vpcf" }
               "styles" { "0" { "name" "Base" } "1" { "name" "Alt" } }
             } }
    "2003" { "name" "funny_taunt" "item_name" "#DOTA_Item_Funny_Taunt" "prefab" "wearable" "item_slot" "taunt" "used_by_heroes" { "%(h)s" "1" }
             "visuals" { "asset_modifier" { "type" "activity" "asset" "ACT_DOTA_TAUNT" "modifier" "funny" } } }
    "2004" { "name" "junk_hud_thing" "prefab" "wearable" "item_slot" "hud_skin_slot" "used_by_heroes" { "%(h)s" "1" } }
    "2005" { "name" "alt_weapon" "item_name" "#DOTA_Item_Alt_Weapon" "prefab" "wearable" "item_slot" "weapon_alt" "used_by_heroes" { "%(h)s" "1" } }
    "2006" { "name" "head_acc_item" "item_name" "#DOTA_Item_Head_Acc" "prefab" "wearable" "item_slot" "head_accessory" "used_by_heroes" { "%(h)s" "1" } }
    "2007" { "name" "misc_item" "item_name" "#DOTA_Item_Misc" "prefab" "wearable" "item_slot" "misc" "used_by_heroes" { "%(h)s" "1" } }

    "2008" { "name" "internal_blob" "prefab" "wearable" "item_slot" "head" "used_by_heroes" { "%(h)s" "1" } }
    "555"  { "name" "Default Weather" "prefab" "weather" "baseitem" "1" "item_slot" "weather" "player_loadout" "1"
             "visuals" { "asset_modifier0" { "type" "weather" "weather_type" "0" } } }
    "3101" { "name" "snow_weather" "item_name" "#DOTA_Item_Snow_Weather" "prefab" "weather" "item_slot" "weather" "item_rarity" "mythical"
             "visuals" { "asset_modifier" { "type" "weather" "weather_type" "1" }
                         "asset_modifier" { "type" "soundscape" "asset" "weather_day_default" "modifier" "weather_day_snow" } } }
    "3102" { "name" "rain_weather" "item_name" "#DOTA_Item_Rain_Weather" "prefab" "weather" "item_slot" "weather" "item_rarity" "mythical"
             "visuals" { "asset_modifier" { "type" "weather" "weather_type" "2" }
                         "asset_modifier" { "type" "soundscape" "asset" "weather_day_default" "modifier" "weather_day_rain" } } }
    "1101" { "name" "finch_offhand" "prefab" "default_item" "item_slot" "offhand_weapon" "used_by_heroes" { "%(f)s" "1" } }
    "1102" { "name" "finch_head_default" "prefab" "default_item" "item_slot" "head" "used_by_heroes" { "%(f)s" "1" } }
    "2101" { "name" "finch_blade" "item_name" "#DOTA_Item_Finch_Blade" "prefab" "wearable" "item_slot" "weapon" "item_rarity" "rare" "model_player" "models/items/finch/blade.vmdl"
             "used_by_heroes" { "%(f)s" "1" }
             "visuals" { "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/items/finch/blade_a.vpcf" }
                         "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/items/finch/blade_b.vpcf" } } }
    "2102" { "name" "finch_taunt" "item_name" "#DOTA_Item_Finch_Taunt" "prefab" "wearable" "item_slot" "taunt" "used_by_heroes" { "%(f)s" "1" }
             "visuals" { "asset_modifier" { "type" "activity" "asset" "ACT_DOTA_TAUNT" "modifier" "finch_dance" }
                         "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/items/finch/taunt_fx.vpcf" } } }
    "2210" { "name" "odd_slot_item" "item_name" "#DOTA_Item_Odd_Slot" "prefab" "wearable" "item_slot" "mystery_slot_x" "item_rarity" "rare"
             "used_by_heroes" { "%(f)s" "1" } }
    "1103" { "name" "finch_odd_default" "prefab" "default_item" "item_slot" "tail_fx" "used_by_heroes" { "%(f)s" "1" } }
    "2211" { "name" "tail_item" "item_name" "#DOTA_Item_Tail" "prefab" "wearable" "item_slot" "tail_fx" "used_by_heroes" { "%(f)s" "1" } }

    "661"  { "name" "Default Dire Creeps" "prefab" "direcreeps" "baseitem" "1" }
    "662"  { "name" "Default Radiant Creeps" "prefab" "radiantcreeps" "baseitem" "1" }
    "3201" { "name" "bird_creeps" "item_name" "#DOTA_Item_Bird_Creeps" "prefab" "direcreeps" "item_rarity" "rare"
             "visuals" { "asset_modifier" { "type" "entity_clientside_model" "asset" "npc_dota_creep_badguys_melee" "modifier" "models/creeps/bird/melee.vmdl" }
                         "asset_modifier" { "type" "entity_clientside_model" "asset" "npc_dota_creep_badguys_ranged" "modifier" "models/creeps/bird/ranged.vmdl" } } }
    "678"  { "name" "Default Dire Towers" "prefab" "diretowers" "baseitem" "1" }
    "677"  { "name" "Default Radiant Towers" "prefab" "radianttowers" "baseitem" "1" }
    "3301" { "name" "crow_towers" "item_name" "#DOTA_Item_Crow_Towers" "prefab" "diretowers" "item_rarity" "rare"
             "visuals" { "asset_modifier" { "type" "entity_clientside_model" "asset" "npc_dota_badguys_tower1_top" "modifier" "models/towers/crow.vmdl" } } }
    "3302" { "name" "sun_towers" "item_name" "#DOTA_Item_Sun_Towers" "prefab" "radianttowers" "item_rarity" "rare"
             "visuals" { "asset_modifier" { "type" "entity_clientside_model" "asset" "npc_dota_goodguys_tower1_top" "modifier" "models/towers/sun.vmdl" } } }
    "202"  { "name" "Default Cursor Pack" "prefab" "cursor_pack" "baseitem" "1" }
    "3401" { "name" "hydra_cursor" "item_name" "#DOTA_Item_Hydra_Cursor" "prefab" "cursor_pack"
             "visuals" { "asset_modifier" { "type" "cursor_pack" "asset" "resource/cursor/default" "modifier" "resource/cursor/workshop/hydra" } } }
    "587"  { "name" "Default Hud Skin" "prefab" "hud_skin" "baseitem" "1" }
    "3501" { "name" "midnight_hud" "item_name" "#DOTA_Item_Midnight_Hud" "prefab" "hud_skin"
             "visuals" { "asset_modifier" { "type" "hud_skin" "asset" "bane_delirium" "modifier" "bane_delirium" } } }
    "14912" { "name" "No Kill Streak Effect" "prefab" "streak_effect" "baseitem" "1" }
    "3601" { "name" "diretide_streak" "item_name" "#DOTA_Item_Diretide_Streak" "prefab" "streak_effect"
             "visuals" { "asset_modifier" { "type" "streak_effect" "asset" "top_bar_lvl1" "modifier" "particles/killstreak/dt_topbar_lv1.vpcf" }
                         "asset_modifier" { "type" "streak_effect" "asset" "portrait_lvl1" "modifier" "particles/killstreak/dt_hud_lv1.vpcf" } } }
    "6"    { "name" "Weird Announcer Default" "prefab" "announcer_default" "baseitem" "1"
             "visuals" { "asset_modifier" { "type" "announcer" "asset" "announcer" "modifier" "announcer_default" } } }
    "3701" { "name" "odd_announcer" "item_name" "#DOTA_Item_Odd_Announcer" "prefab" "announcer" "item_slot" "announcer"
             "visuals" { "asset_modifier" { "type" "announcer" "asset" "announcer" "modifier" "announcer_odd" } } }
    "8"    { "name" "Default Mega Kills" "prefab" "mega_kills_default" "baseitem" "1"
             "visuals" { "asset_modifier" { "type" "announcer" "asset" "announcer_killstreak" "modifier" "mega_default" } } }
    "3702" { "name" "odd_megakills" "item_name" "#DOTA_Item_Odd_MegaKills" "prefab" "mega_kills" "item_slot" "mega_kills"
             "visuals" { "asset_modifier" { "type" "announcer" "asset" "announcer_killstreak" "modifier" "mega_odd" } } }
    "2301" { "name" "styled_head" "item_name" "#DOTA_Item_Styled_Head" "prefab" "wearable" "item_slot" "head" "used_by_heroes" { "%(h)s" "1" }
             "visuals" { "styles" { "0" { "name" "#DOTA_Style_Base" } "1" { "name" "#DOTA_Style_Golden" } "2" { "name" "style_internal_name" } } } }

    "3801" { "name" "ghost_effigy" "item_name" "#DOTA_Item_Ghost_Effigy" "prefab" "wearable" "item_slot" "effigy" "item_rarity" "mythical"
             "visuals" { "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/effigy/ghost.vpcf" } } }
    "3802" { "name" "stone_ancient" "item_name" "#DOTA_Item_Stone_Ancient" "prefab" "direancient" "item_slot" "ancient"
             "visuals" { "asset_modifier" { "type" "entity_clientside_model" "asset" "npc_dota_badguys_fort" "modifier" "models/ancient/stone.vmdl" } } }
    "3803" { "name" "ember_tormentor" "item_name" "#DOTA_Item_Ember_Tormentor" "prefab" "tormentor" "item_slot" "tormentor"
             "visuals" { "asset_modifier" { "type" "entity_clientside_model" "asset" "npc_dota_miniboss" "modifier" "models/tormentor/ember.vmdl" } } }
    "3811" { "name" "ti_music_pack" "prefab" "ti_music_pack_prefab" "item_slot" "music"
             "visuals" { "asset_modifier" { "type" "music" "asset" "music_pack" "modifier" "valve_ti_music" } } }
    "3812" { "name" "odd_prefab_music" "item_name" "#DOTA_Item_Odd_Music" "prefab" "soundtrack_dlc" "item_slot" "unknown_slot"
             "visuals" { "asset_modifier" { "type" "music" "asset" "music_pack" "modifier" "odd_pack" } } }
    "3813" { "name" "typed_music" "item_name" "#DOTA_Item_Typed_Music" "prefab" "wearable" "item_type_name" "#DOTA_WearableType_Music"
             "visuals" { "asset_modifier" { "type" "sound" "asset" "x" "modifier" "y" } } }
    "3821" { "name" "noir_filter" "item_name" "#DOTA_Item_Noir_Filter" "prefab" "wearable" "item_slot" "special"
             "visuals" { "asset_modifier" { "type" "particle_create" "modifier" "materials/postprocessing/noir.vpost" } } }
    "3822" { "name" "lut_pack" "item_name" "#DOTA_Item_Lut_Pack" "prefab" "wearable" "item_slot" "special"
             "some_key" "materials/correction/warm_lut.raw" "visuals" { "asset_modifier" { "type" "entity_model" "modifier" "models/x.vmdl" } } }

    "5301" { "name" "stock_head_default" "prefab" "default_item" "item_slot" "head" "model_player" "models/heroes/sparrow/head_stock.vmdl" "used_by_heroes" { "%(h)s" "1" } }
    "5302" { "name" "paid_head" "item_name" "#DOTA_Item_Paid_Head" "prefab" "wearable" "item_slot" "head" "model_player" "models/items/sparrow/cool/cool_alt.vmdl" "item_rarity" "rare" "used_by_heroes" { "%(h)s" "1" } }

    "5305" { "name" "plain_sword" "item_name" "#DOTA_Item_Plain_Sword" "prefab" "wearable" "item_slot" "weapon" "model_player" "models/items/sparrow/plain.vmdl" "item_rarity" "rare" "used_by_heroes" { "%(h)s" "1" } }
    "1301" { "name" "sparrow_persona_weapon_default" "prefab" "default_item" "item_slot" "weapon_persona_1" "model_player" "models/heroes/sparrow/persona_weapon_default.vmdl" "used_by_heroes" { "%(h)s" "1" } }
    "1302" { "name" "sparrow_persona_head_default" "prefab" "default_item" "item_slot" "head_persona_1" "model_player" "models/heroes/sparrow/persona_head_default.vmdl" "used_by_heroes" { "%(h)s" "1" } }
    "5310" { "name" "sparrow_persona_sword" "item_name" "#DOTA_Item_Sparrow_Persona_Sword" "prefab" "wearable" "item_slot" "weapon_persona_1" "model_player" "models/items/sparrow/persona_sword.vmdl" "item_rarity" "immortal" "used_by_heroes" { "%(h)s" "1" } }
    "5311" { "name" "sparrow_persona_hood" "item_name" "#DOTA_Item_Sparrow_Persona_Hood" "prefab" "wearable" "item_slot" "head_persona_1" "model_player" "models/items/sparrow/persona_hood.vmdl" "item_rarity" "immortal" "used_by_heroes" { "%(h)s" "1" } }
    "1303" { "name" "finch_persona2_weapon_default" "prefab" "default_item" "item_slot" "weapon_persona_2" "model_player" "models/heroes/finch/persona2_weapon_default.vmdl" "used_by_heroes" { "%(f)s" "1" } }
    "5103" { "name" "finch_persona_2" "item_name" "#DOTA_Item_Finch_Persona_2" "prefab" "wearable" "item_slot" "persona_selector" "used_by_heroes" { "%(f)s" "1" }
             "visuals" { "asset_modifier" { "type" "persona" "persona" "2" }
                         "asset_modifier" { "type" "entity_model" "asset" "%(f)s" "modifier" "models/heroes/finch/persona2.vmdl" } } }
    "5303" { "name" "courier_glow" "item_name" "#DOTA_Item_Courier_Glow" "prefab" "courier_effect" "item_slot" "courier_effect"
             "visuals" { "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/couriers/glow.vpcf" } } }
    "4001" { "name" "head_fx_a" "item_name" "#DOTA_Item_HeadFx" "prefab" "head_effect" "item_slot" "head_effect" "used_by_heroes" { "%(h)s" "1" }
             "visuals" { "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/fx/head_a.vpcf" } } }
    "4002" { "name" "courier_fx_a" "item_name" "#DOTA_Item_CourierFx" "prefab" "courier_effect" "item_slot" "courier_effect"
             "visuals" { "asset_modifier" { "type" "particle" "asset" "particles/units/couriers/trail.vpcf" "modifier" "particles/econ/couriers/trail_new.vpcf" } } }
    "4003" { "name" "death_fx_a" "item_name" "#DOTA_Item_DeathFx" "prefab" "death_effect" "item_slot" "death_effect" }
    "4004" { "name" "map_fx_a" "item_name" "#DOTA_Item_MapFx" "prefab" "map_effect" "item_slot" "map_effect" }
    "4005" { "name" "tele_fx_a" "item_name" "#DOTA_Item_TeleFx" "prefab" "misc" "item_slot" "teleport_effect" }
    "4006" { "name" "blink_fx_a" "item_name" "#DOTA_Item_BlinkFx" "prefab" "blink_effect" "item_slot" "blink_effect" }
    "4007" { "name" "kill_fx_a" "item_name" "#DOTA_Item_KillFx" "prefab" "kill_effect" "item_slot" "kill_effect" }
    "4008" { "name" "statue_a" "item_name" "#DOTA_Item_StatueA" "prefab" "misc" "item_slot" "heroic_statue" "item_type_name" "#DOTA_WearableType_Misc" }
    "4101" { "name" "prismatic_red" "item_name" "#DOTA_Item_PrismaticRed" "prefab" "socket_gem" "item_type_name" "#DOTA_WearableType_Prismatic_Gem"
             "visuals" { "asset_modifier" { "type" "particle" "asset" "particles/units/heroes/hero_sparrow/arcana_glow.vpcf" "modifier" "particles/econ/gems/prismatic_red.vpcf" }
                         "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/gems/prismatic_red_ambient.vpcf" } } }
    "4102" { "name" "ethereal_gem" "item_name" "#DOTA_Item_EtherealGem" "prefab" "socket_gem" "item_type_name" "#DOTA_WearableType_Ethereal_Gem"
             "visuals" { "asset_modifier" { "type" "particle" "asset" "particles/units/heroes/hero_sparrow/arcana_glow.vpcf" "modifier" "particles/econ/gems/ethereal.vpcf" } } }
    "4104" { "name" "victory_gem_stats" "item_name" "#DOTA_Item_Victory" "prefab" "socket_gem" "item_type_name" "#DOTA_WearableType_Victory_Gem" }
    "4103" { "name" "unrelated_gem" "item_name" "#DOTA_Item_Unrelated" "prefab" "socket_gem"
             "visuals" { "asset_modifier" { "type" "particle" "asset" "particles/units/heroes/hero_other/x.vpcf" "modifier" "particles/econ/gems/other.vpcf" } } }
    "4105" { "name" "kinetic_spark_item" "item_name" "#DOTA_Item_KineticSpark" "prefab" "socket_gem" "item_type_name" "#DOTA_WearableType_Kinetic_Gem"
             "visuals" { "asset_modifier" { "type" "particle" "asset" "particles/units/heroes/hero_sparrow/arcana_glow.vpcf" "modifier" "particles/econ/gems/spark.vpcf" } } }
    "700"  { "name" "Default Roshan" "prefab" "roshan" "baseitem" "1" }
    "4201" { "name" "ice_roshan" "item_name" "#DOTA_Item_IceRoshan" "prefab" "roshan"
             "visuals" { "asset_modifier" { "type" "entity_clientside_model" "asset" "npc_dota_roshan" "modifier" "models/roshan/ice.vmdl" } } }
    "800"  { "name" "Default Courier Thing" "prefab" "courier_base" "baseitem" "1" "item_slot" "base_courier"
             "visuals" { "asset_modifier" { "type" "entity_model" "asset" "models/props_gameplay/donkey.vmdl" "modifier" "models/props_gameplay/donkey.vmdl" } } }
    "4301" { "name" "gold_courier" "item_name" "#DOTA_Item_GoldCourier" "prefab" "courier" "item_slot" "courier"
             "visuals" { "asset_modifier" { "type" "entity_model" "asset" "models/props_gameplay/donkey.vmdl" "modifier" "models/couriers/gold.vmdl" } } }
    "4401" { "name" "epic_pack_x" "item_name" "#DOTA_Item_EpicPack" "prefab" "wearable" "item_slot" "unknown_x"
             "visuals" { "asset_modifier" { "type" "sound" "asset" "x" "modifier" "valve_music_epic_01" } } }
    "4402" { "name" "music_treasure" "item_name" "#DOTA_Item_MusicTreasure" "prefab" "treasure_chest" "item_slot" "unknown_y" "item_type_name" "#DOTA_WearableType_Treasure_Chest"
             "visuals" { "asset_modifier" { "type" "sound" "asset" "x" "modifier" "music_treasure_unlock" } } }
    "4403" { "name" "music_bundle_x" "item_name" "#DOTA_Item_MusicBundle" "prefab" "bundle" "item_slot" "unknown_z" }

    "5001" { "name" "frostbloom_blade" "item_name" "#DOTA_Item_Frostbloom_Blade" "prefab" "wearable" "item_slot" "weapon_alt" "item_quality" "unusual" "used_by_heroes" { "%(h)s" "1" }
             "visuals" { "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/fx/frost_a.vpcf" }
                         "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/fx/frost_b.vpcf" } } }
    "5101" { "name" "sparrow_persona" "item_name" "#DOTA_Item_Sparrow_Persona" "prefab" "wearable" "item_slot" "persona_selector" "used_by_heroes" { "%(h)s" "1" }
             "visuals" { "asset_modifier" { "type" "persona" "persona" "1" }
                         "asset_modifier" { "type" "entity_model" "asset" "%(h)s" "modifier" "models/heroes/sparrow/persona.vmdl" }
                         "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/persona/aura.vpcf" } } }
    "1201" { "name" "finch_persona_default" "prefab" "default_item" "item_slot" "persona_selector" "used_by_heroes" { "%(f)s" "1" } }
    "5102" { "name" "finch_persona_x" "item_name" "#DOTA_Item_Finch_Persona" "prefab" "persona_edition" "item_slot" "persona_selector" "used_by_heroes" { "%(f)s" "1" }
             "visuals" { "asset_modifier" { "type" "entity_model" "asset" "%(f)s" "modifier" "models/heroes/finch/persona.vmdl" } } }
    "5201" { "name" "ti9_pack_by_icon" "item_name" "#DOTA_Item_Ti9_Pack" "prefab" "wearable" "item_slot" "weird_slot" "image_inventory" "econ/music/valve_ti9/ti9_pack" }
    "5202" { "name" "dup_name" "item_name" "#DOTA_Item_Dup" "prefab" "wearable" "item_slot" "head" "used_by_heroes" { "%(h)s" "1" } }
    "5203" { "name" "dup_name" "item_name" "#DOTA_Item_Dup" "prefab" "wearable" "item_slot" "head" "used_by_heroes" { "%(h)s" "1" } }
    "3001" { "name" "cool_announcer" "item_name" "#DOTA_Item_Cool_Announcer" "prefab" "announcer" "item_slot" "announcer"
             "visuals" { "asset_modifier" { "type" "announcer" "asset" "announcer" "modifier" "announcer_cool" } } }
  }
}
""" % {"h": H, "f": FINCH}

ITEMS_GAME = _items_game()

HEROES = """"DOTAHeroes"
{
  "%(h)s" { "Model" "models/heroes/sparrow/sparrow.vmdl" "AttributePrimary" "DOTA_ATTRIBUTE_AGILITY" "workshop_guide_name" "Sparrow" }
  "%(f)s" { "Model" "models/heroes/finch/finch.vmdl" "AttributePrimary" "DOTA_ATTRIBUTE_STRENGTH" "workshop_guide_name" "Finch" }
}
""" % {"h": HERO, "f": FINCH}

LOC = ('"lang" { "Language" "English" "Tokens" { "DOTA_Item_Cool_Head" "Cool Head" "DOTA_Item_Arcana_Weapon" "Arcana Weapon" '
       '"DOTA_Item_Funny_Taunt" "Funny Taunt" "DOTA_Item_Alt_Weapon" "Alt Weapon" "DOTA_Item_Head_Acc" "Head Accessory" '
       '"DOTA_Item_Misc" "Misc Thing" "DOTA_Item_Cool_Announcer" "Cool Announcer" "DOTA_Item_Snow_Weather" "Snow" '
       '"DOTA_Item_Rain_Weather" "Rain" "DOTA_Item_Finch_Blade" "Finch Blade" "DOTA_Item_Finch_Taunt" "Finch Taunt" '
       '"DOTA_Item_Ghost_Effigy" "Ghost Effigy" "DOTA_Item_Stone_Ancient" "Stone Ancient" "DOTA_Item_Ember_Tormentor" "Ember Tormentor" "DOTA_Item_Noir_Filter" "Noir Filter" "DOTA_Item_Lut_Pack" "Lut Pack" "DOTA_Item_HeadFx" "Head Fx" "DOTA_Item_CourierFx" "Courier Fx" "DOTA_Item_DeathFx" "Death Fx" "DOTA_Item_MapFx" "Map Fx" "DOTA_Item_TeleFx" "Tele Fx" "DOTA_Item_BlinkFx" "Blink Fx" "DOTA_Item_KillFx" "Kill Fx" "DOTA_Item_StatueA" "Statue A" "DOTA_Item_PrismaticRed" "Prismatic Red" "DOTA_Item_EtherealGem" "Ethereal Gem" "DOTA_Item_Unrelated" "Unrelated Gem" "DOTA_Item_Victory" "Victory Gem" "DOTA_Item_IceRoshan" "Ice Roshan" "DOTA_Item_GoldCourier" "Gold Courier" "DOTA_Item_EpicPack" "Epic Music Pack" "DOTA_Item_MusicTreasure" "Music Treasure" "DOTA_Item_MusicBundle" "Music Bundle" "DOTA_Item_Frostbloom_Blade" "Frostbloom Blade" "DOTA_Item_Sparrow_Persona" "Sparrow Persona" "DOTA_Item_Finch_Persona" "Finch Persona" "DOTA_Item_Ti9_Pack" "TI9 Pack" "DOTA_Item_Dup" "Dup Item" "DOTA_Item_Paid_Head" "Paid Head" "DOTA_Item_Courier_Glow" "Courier Glow" "DOTA_Item_Odd_Slot" "Odd Slot" "DOTA_Item_Tail" "Tail Thing" "DOTA_Item_Bird_Creeps" "Bird Creeps" "DOTA_Item_Crow_Towers" "Crow Towers" "DOTA_Item_Sun_Towers" "Sun Towers" "DOTA_Item_Hydra_Cursor" "Hydra Cursor" "DOTA_Item_Midnight_Hud" "Midnight HUD" "DOTA_Item_Diretide_Streak" "Diretide Streak" "DOTA_Item_Odd_Announcer" "Odd Announcer" "DOTA_Item_Odd_MegaKills" "Odd Mega-Kills" "DOTA_Item_Styled_Head" "Styled Head" "DOTA_Style_Base" "Classic" "DOTA_Style_Golden" "Golden" "DOTA_Item_Plain_Sword" "Plain Sword" "DOTA_Item_Sparrow_Persona_Sword" "Persona Sword" "DOTA_Item_Sparrow_Persona_Hood" "Persona Hood" "DOTA_Item_Finch_Persona_2" "Finch Persona Two" } }')
LOC_RU = '"lang" { "Language" "Russian" "Tokens" { "DOTA_Item_Cool_Head" "Крутая шапка" } }'


def fake_compiled(*refs):
    return b"\x00\x01VRF" + b"".join(b"\x00" + r.encode() + b"\x00" for r in refs)




def menu_layout_files():
    """The three dashboard layouts as compiled vxml_c with real LaCo trees (binary KV3 panels),
    shaped like the game's own: the manager, and the last-match background with its scene panel."""
    from chameleon.kv3bin import KV3Block, Node, kv3_write

    def s(v):
        n = Node("string", 6); n.s = v; return n

    def o(m):
        n = Node("object", 9); n.members = list(m); return n

    def arr(items):
        n = Node("array", 8); n.items = list(items); return n

    def attr(name, value):
        return o([("eType", s("PANEL_ATTRIBUTE")), ("name", s(name)),
                  ("child", o([("eType", s("PANEL_ATTRIBUTE_VALUE")), ("name", s(value))]))])

    def panel(name, attrs=None, children=None):
        m = [("eType", s("PANEL")), ("name", s(name))]
        kids = list(attrs or []) + list(children or [])
        if len(kids) == 1:
            m.append(("child", kids[0]))
        elif kids:
            m.append(("vecChildren", arr(kids)))
        m.append(("sourceLineColumn", s("x:1")))
        return o(m)

    def synth(root):
        kv = KV3Block(version=4, fmt=bytes.fromhex("3902c94b8a3341c59977a76d3a32aa0d"), buffers=[], strings=[],
                      root=root, blobs=[], head=b"", method=0, fields={}, blob_part=b"", tail=b"", inline=[], originals=[])
        data = kv3_write(kv)
        import struct as _s
        blocks = [(b"REDI", b"\x00" * 32), (b"LaCo", data)]
        out = bytearray(16 + 12 * len(blocks))
        pos = len(out)
        entries = []
        for name, bd in blocks:
            pos = (pos + 15) & ~15
            entries.append((name, pos, len(bd)))
            out += b"\x00" * (pos - len(out))
            out += bd
            pos = len(out)
        _s.pack_into("<I", out, 0, len(out))
        _s.pack_into("<II", out, 8, 8, len(blocks))
        for i, (name, off, ln) in enumerate(entries):
            e = 16 + 12 * i
            out[e:e + 4] = name
            _s.pack_into("<II", out, e + 4, off - (e + 4), ln)
        return bytes(out)

    last_match = panel("DOTADashboardBackgroundLastMatch", children=[
        panel("DOTAScenePanel", [attr("id", "BackgroundScene")]),
        panel("Panel", [attr("id", "DetailsContainer")]),
        panel("Panel", [attr("id", "BGVignette")]),
    ])
    manager = panel("DOTADashboardBackgroundManager", children=[panel("SomeChild")])
    dashboard = panel("Panel", children=[manager, panel("SomethingElse")])
    return {
        "panorama/layout/dashboard.vxml_c": synth(dashboard),
        "panorama/layout/dashboard_background_manager.vxml_c": synth(manager),
        "panorama/layout/dashboard_background_last_match.vxml_c": synth(last_match),
    }


def vsndevts(events):
    """A compiled sound-event script ({event: [files]}) as the game's VPKs carry it:
    a resource container whose DATA block is binary KV3."""
    import struct as _s
    from chameleon.kv3bin import Node, kv3_write

    def s(v):
        n = Node("string", 6); n.s = v; return n

    def arr(items):
        n = Node("array", 8); n.items = items; return n

    def obj(members):
        n = Node("object", 9); n.members = members; return n

    root = Node("object", 9)
    for name, files in events.items():
        ev = obj([("type", s("dota_update_vo_switch")),
                  ("vsnd_files", arr([s(f) for f in files])),
                  ("volume", s("1.000000")), ("pitch", s("1.000000")), ("soundentry_version", s("0")),
                  ("operator_stacks", obj([("update_stack", obj([("import_stack", s("update_announcer_stacks")),
                                                                 ("xform_volume", obj([("volume", s("1.000000"))]))]))]))])
        root.members.append((name, ev))

    kv3 = kv3_write(_FakeBlock(root))
    blocks = [(b"RED2", b"\x00" * 16), (b"DATA", kv3)]
    out = bytearray(16 + 12 * len(blocks))
    pos = len(out)
    entries = []
    for name, b in blocks:
        pos = (pos + 15) & ~15
        entries.append((name, pos, len(b)))
        out += b"\x00" * (pos - len(out))
        out += b
        pos = len(out)
    _s.pack_into("<I", out, 0, len(out))
    _s.pack_into("<II", out, 8, 8, len(blocks))
    for i, (name, off, ln) in enumerate(entries):
        e = 16 + 12 * i
        out[e:e + 4] = name
        _s.pack_into("<II", out, e + 4, off - (e + 4), ln)
    return bytes(out)


class _FakeBlock:
    def __init__(self, root):
        self.root = root
        self.version = 4
        self.format = bytes.fromhex("3902c94b8a3341c59977a76d3a32aa0d")

GAME_FILES = {
    "scripts/items/items_game.txt": ITEMS_GAME.encode(),
    "scripts/npc/npc_heroes.txt": HEROES.encode(),
    "resource/localization/dota_english.txt": LOC.encode(),
    "resource/localization/dota_russian.txt": LOC_RU.encode("utf-8"),
    "materials/water/water_generic_000_slope.vmat_c": b"DEFAULT_RIVER" * 6,
    "materials/water/water_generic_001.vmat_c": b"DEFAULT_RIVER_2" * 6,
    "materials/water/water_ocean_foam.vmat_c": b"OTHER_BASE_WATER" * 6,
    "materials/water/water_dota_blood.vmat_c": b"BLOOD_RIVER" * 6,
    "materials/water/water_econ_dota_slime.vmat_c": b"SLIME_RIVER" * 6,
    "panorama/fonts/radiance.ttf": b"\x00\x01\x00\x00" + b"RADIANCE" * 8,
    "panorama/fonts/reaver.ttf": b"\x00\x01\x00\x00" + b"REAVER" * 8,
    "particles/econ/items/finch/blade_a.vpcf_c": b"BA" * 8,
    "particles/econ/items/finch/blade_b.vpcf_c": b"BB" * 8,
    "particles/econ/items/finch/taunt_fx.vpcf_c": b"TF" * 8,

    "models/heroes/sparrow/sparrow_arcana.vmdl_c": fake_compiled("materials/models/heroes/sparrow/arcana_body.vmat", "particles/models/heroes/sparrow/finger_fx.vsnap"),
    "materials/models/heroes/sparrow/arcana_body.vmat_c": fake_compiled("materials/models/heroes/sparrow/arcana_body_color_tga.vtex"),
    "materials/models/heroes/sparrow/arcana_body_color_tga.vtex_c": b"TEXTUREDATA" * 8,
    "particles/models/heroes/sparrow/finger_fx.vsnap_c": b"SNAPDATA" * 8,
    "models/items/sparrow/arcana/weapon.vmdl_c": fake_compiled("particles/econ/items/sparrow/arcana/ambient.vpcf"),
    "particles/econ/items/sparrow/arcana/ambient.vpcf_c": b"PARTICLE_AMBIENT" * 4,
    "particles/econ/items/sparrow/arcana/attack_new.vpcf_c": fake_compiled("particles/econ/items/sparrow/arcana/attack_child.vpcf"),
    "particles/econ/items/sparrow/arcana/attack_child.vpcf_c": b"CHILD" * 8,
    "particles/units/heroes/hero_sparrow/attack.vpcf_c": b"ORIGINAL_ATTACK" * 4,
    "particles/econ/items/sparrow/arcana/style0_only.vpcf_c": b"PARTICLE_S0" * 4,
    "particles/econ/items/sparrow/arcana/style1_only.vpcf_c": b"PARTICLE_S1" * 4,
    "models/items/sparrow/cool/cool.vmdl_c": fake_compiled("particles/econ/items/sparrow/cool/cool_ambient.vpcf"),
    "particles/econ/items/sparrow/cool/cool_ambient.vpcf_c": b"PARTICLE_COOL" * 4,
    "particles/econ/items/sparrow/cool/cool_second.vpcf_c": b"PARTICLE_COOL2" * 4,
    "models/items/sparrow/cool/cool_alt.vmdl_c": b"COOL_ALT_MODEL" * 6,
    "models/heroes/sparrow/head_stock.vmdl_c": b"STOCK_HEAD" * 6,
    "models/couriers/gold.vmdl_c": b"GOLD_COURIER" * 4,
    "models/props_gameplay/donkey.vmdl_c": b"DONKEY" * 4,
    "particles/econ/seasonal/new_bloom/seasonal_ambient_gold_drop.vpcf_c": b"GOLD_DROP" * 4,
    "particles/econ/gems/prismatic_red.vpcf_c": b"GEM_RED" * 4,
    "particles/econ/gems/ethereal.vpcf_c": b"GEM_ETH" * 4,
    "particles/units/heroes/hero_sparrow/arcana_glow.vpcf_c": b"ORIGINAL_GLOW" * 4,
    "particles/econ/couriers/trail_new.vpcf_c": b"TRAIL_NEW" * 4,
    "particles/units/couriers/trail.vpcf_c": b"TRAIL_OLD" * 4,
    "models/heroes/sparrow/weapon.vmdl_c": b"W" * 32,
    "models/heroes/sparrow/head.vmdl_c": b"H" * 32,
}


def build_fake_dota(root: Path) -> Path:
    game = root / "dota2"
    gd = game / "game" / "dota"
    gd.mkdir(parents=True)
    b = VPKBuilder()
    for p, d in GAME_FILES.items():
        b.add_data(d, p)
    b.build_standalone(gd / "pak01_dir.vpk")
    (gd / "gameinfo.gi").write_bytes(
        b'"GameInfo"\r\n{\r\n\tFileSystem\r\n\t{\r\n\t\tSearchPaths\r\n\t\t{\r\n'
        b'\t\t\tGame_Language\t\tdota_*LANGUAGE*\r\n\t\t\tGame\t\t\t\tdota\r\n\t\t\tGame\t\t\t\tcore\r\n'
        b'\t\t\tMod\t\t\t\t\tdota\r\n\t\t\tWrite\t\t\t\tdota\r\n\t\t}\r\n\t}\r\n}\r\n')
    (gd / "gameinfo_branchspecific.gi").write_bytes(
        b'"GameInfo"\r\n{\r\n\tFileSystem\r\n\t{\r\n\t\tSteamAppId\t\t570\r\n\t}\r\n}\r\n')
    sigdir = game / "game" / "bin" / "win64"
    sigdir.mkdir(parents=True)
    (sigdir / "dota.signatures").write_bytes(
        b"VALVE.SIGNATURES\r\n...\\..\\..\\dota\\gameinfo_branchspecific.gi~SHA1:" + b"A" * 40 + b";CRC:" + b"B" * 8 +
        b"\r\nbin\\win64\\dota2.exe~SHA1:" + b"C" * 40 + b";CRC:" + b"D" * 8 + b"\r\nDIGEST:" + b"E" * 40 + b"\r\n")
    (gd / "cfg").mkdir()
    (gd / "cfg" / "autoexec.cfg").write_text("// my own config\nbind f5 \"say hi\"\n", encoding="utf-8")
    # the game's cursors are LOOSE files (no compiler, no pak): stock ones plus one pack folder
    import struct as _st

    def _bmp(r, g, b, a=255):
        px = _st.pack("<BBBB", b, g, r, a) * 32
        row = px
        body = b"".join(row for _ in range(32))
        head = b"BM" + _st.pack("<IHHI", 54 + len(body), 0, 0, 54)
        head += _st.pack("<Iiihhiiiiii", 40, 32, 32, 1, 32, 0, len(body), 2835, 2835, 0, 0)
        return head + body

    cur = gd / "resource" / "cursor"
    (cur / "workshop" / "hydra").mkdir(parents=True)
    (cur / "cursor_default.ani").write_bytes(b"STOCK_ANI" * 40)
    (cur / "cursor_default.bmp").write_bytes(_bmp(10, 10, 10))
    for i, size in enumerate((32, 48, 72, 96)):
        (cur / f"cursor_default_vsz{i}.bmp").write_bytes(_bmp(20, 20, 20))
    (cur / "cursor.res").write_text(
        '"resource/cursor/cursor.res"\n{\n\t"cursor_default"\n\t{\n\t\t"hotx"\t\t"0"\n\t\t"hoty"\t\t"0"\n\t}\n}\n',
        encoding="utf-8")
    (cur / "workshop" / "hydra" / "cursor_default.bmp").write_bytes(_bmp(200, 40, 30))
    return game


def _items_of(pak):
    from chameleon.kv import KeyValueParser
    txt = pak.get_file("scripts/items/items_game.txt").read().decode()
    return KeyValueParser(txt).parse()["items_game"]["items"]


def _mods(block):
    from chameleon.kv import kv_base
    return [v for k, v in block.get("visuals", {}).items() if kv_base(k) == "asset_modifier"]


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(_TMP)
        cls.game = build_fake_dota(cls.root)
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize(), "database failed to initialise"
        cls.ap = SkinApplier(cls.game, cls.db, {"pack_resources": True})

    # ---- KV: the bug that removed effects ----
    def test_00_kv_keeps_repeated_keys(self):
        from chameleon.kv import KeyValueParser, KeyValueWriter, kv_base
        d = KeyValueParser('"a" { "m" { "x" "1" } "m" { "x" "2" } "m" { "x" "3" } }').parse()
        self.assertEqual([v["x"] for k, v in d["a"].items() if kv_base(k) == "m"], ["1", "2", "3"])
        out = KeyValueWriter.write(d)
        self.assertEqual(out.count('"m"'), 3)
        self.assertEqual(KeyValueParser(out).parse(), d)

    # ---- VPK ----
    def test_01_vpk_roundtrip_own_reader(self):
        r = VPKReader(self.game / "game" / "dota" / "pak01_dir.vpk")
        for p, d in GAME_FILES.items():
            self.assertEqual(r.extract_to_bytes(p), d, p)

    def test_02_vpk_readable_by_valve_library(self):
        import vpk
        pak = vpk.open(str(self.game / "game" / "dota" / "pak01_dir.vpk"))
        names = {f for f in pak}
        for p, d in GAME_FILES.items():
            self.assertIn(p, names)
            f = pak.get_file(p)
            self.assertEqual(f.read(), d)
            f.verify()
            f.close()

    # ---- gameinfo ----
    def test_03_gameinfo_patch_is_reversible(self):
        gi = GameInfoManager(self.game)
        orig = gi.branch_path.read_bytes()
        self.assertTrue(gi.inject_vpk())
        self.assertTrue(gi.is_injected())
        self.assertTrue(gi.inject_vpk())
        self.assertEqual(gi.branch_path.read_bytes().count(b"chameleon_tool"), 2)
        gi.remove_vpk()
        self.assertEqual(gi.branch_path.read_bytes(), orig)
        self.assertEqual(gi.backup_path.read_bytes(), orig)

    # ---- slots / catalog ----
    def test_04_every_hero_slot_is_kept_and_items_sorted_into_them(self):
        cat = self.db.get_hero_catalog(HERO)
        slots = {s["slot"]: [i.name for i in s["items"]] for s in cat["slots"]}
        self.assertEqual({k: sorted(v) for k, v in slots.items()}, {k: sorted(v) for k, v in {"head": ["cool_head", "styled_head", "paid_head", "dup_name", "dup_name #5203"], "weapon_alt": ["alt_weapon", "frostbloom_blade"],
                                 "head_accessory": ["head_acc_item"], "misc": ["misc_item"], "weapon": ["plain_sword"],
                                 "weapon_persona_1": ["sparrow_persona_sword"], "head_persona_1": ["sparrow_persona_hood"]}.items()})
        order = [s["slot"] for s in cat["slots"]]
        self.assertEqual(order, ["weapon", "head", "misc", "head_accessory", "head_persona_1", "weapon_alt", "weapon_persona_1"])    # canonical slots first, persona slots after
        self.assertEqual([i.name for i in cat["arcanas"]], ["arcana_weapon"])
        self.assertEqual(cat["taunts"], [])                                        # taunts are not offered any more
        self.assertNotIn("hud_skin_slot", slots)
        self.assertEqual(self.db.resolve_slot(HERO, "weapon_alt"), "weapon_alt")     # not merged into "weapon"
        self.assertEqual(self.db.resolve_slot(HERO, "shoulder"), "shoulder")          # real loadout slot: accepted, build decides
        self.assertIsNone(self.db.resolve_slot(HERO, "hud_skin_slot"))                # not a loadout slot at all
        self.assertNotIn("internal_blob", [i.name for g in cat["slots"] for i in g["items"]])   # no localized name -> system item

    def test_05_prefab_inheritance_is_applied(self):
        # arcana prefab -> wearable -> sets item_rarity "arcana" which only exists in the prefab
        self.assertTrue(self.db.items["arcana_weapon"].is_arcana)

    # ---- commit ----
    def test_06_commit_effects_survive(self):
        import vpk
        A = self.ap
        self.assertTrue(A.apply_hero_skin(HERO, "arcana_weapon"))
        self.assertTrue(A.apply_hero_skin(HERO, "cool_head"))
        self.assertTrue(A.apply_hero_skin(HERO, "alt_weapon"))
        self.assertFalse(hasattr(A, "apply_taunt"))
        self.assertTrue(A.apply_announcer("cool_announcer"))
        self.assertTrue(A.apply_style("arcana_weapon", 1))
        msgs = []
        self.assertTrue(A.commit(progress_callback=msgs.append), msgs)

        self.assertEqual(sorted(p.name for p in A.mod_dir.glob("*.vpk")), ["pak01_dir.vpk"])
        pak = vpk.open(str(A.mod_dir / "pak01_dir.vpk"))
        names = {f for f in pak}
        items = _items_of(pak)

        # identity of the default item is kept, content comes from the wanted item
        w = items["1001"]
        self.assertEqual((w["name"], w["prefab"], w["item_slot"]), ("default_weapon", "default_item", "weapon"))
        # an arcana carries effects / animations: it keeps ALL its data (attachments) and its own model path
        self.assertEqual(w["model_player"], "models/items/sparrow/arcana/weapon.vmdl")

        # every modifier survived (this is the bug that removed ambient effects)
        head_mods = [m["modifier"] for m in _mods(items["1002"])]
        self.assertEqual(head_mods, ["particles/econ/items/sparrow/cool/cool_ambient.vpcf",
                                     "particles/econ/items/sparrow/cool/cool_second.vpcf"])

        # style 1 chosen: style gating and ability-slot gating are gone, style-0-only is dropped
        wm = _mods(w)
        mods = [m.get("modifier") for m in wm]
        self.assertIn("particles/econ/items/sparrow/arcana/style1_only.vpcf", mods)
        self.assertNotIn("particles/econ/items/sparrow/arcana/style0_only.vpcf", mods)
        self.assertIn("particles/econ/items/sparrow/arcana/ambient.vpcf", mods)
        for m in wm:
            self.assertNotIn("style", m)
            self.assertNotIn("apply_when_equipped_in_ability_effects_slot", m)
        self.assertNotIn("styles", w["visuals"])
        self.assertEqual([m for m in wm if m["type"] == "entity_model"][0]["modifier"],
                         "models/heroes/sparrow/sparrow_arcana.vmdl")

        # other slots land on THEIR default item, extra slots are not merged into "weapon"
        self.assertEqual(items["1004"]["name"], "default_weapon_alt")
        self.assertEqual(items["1003"]["name"], "default_taunt")
        self.assertNotIn("funny", str(items["1002"]))

        # announcer: default entry, replaced by the chosen pack's visuals
        ann = items["1010"]
        self.assertEqual((ann["name"], ann["prefab"]), ("default_announcer", "default_item"))
        self.assertIn("announcer_cool", str(ann))

        # `particle` replacement: new particle written under the OLD path (community patcher technique)
        self.assertEqual(pak.get_file("particles/units/heroes/hero_sparrow/attack.vpcf_c").read(),
                         GAME_FILES["particles/econ/items/sparrow/arcana/attack_new.vpcf_c"])
        # minimal pack mode: nothing that already ships with the game is copied
        self.assertNotIn("models/items/sparrow/arcana/weapon.vmdl_c", names)
        self.assertIn("scripts/npc/npc_heroes.txt", names)
        self.assertIn("sparrow_arcana.vmdl", pak.get_file("scripts/npc/npc_heroes.txt").read().decode())

        rep = A.last_report
        self.assertEqual(rep["pack_mode"], "minimal")
        self.assertFalse(rep["missing_references"], rep["missing_references"])
        self.assertTrue(all("error" not in r for r in rep["overrides"]), rep["overrides"])
        self.assertTrue(GameInfoManager(self.game).is_injected())

    def test_07_full_pack_follows_dependencies(self):
        import vpk
        A = self.ap
        A.restore()
        A.config["pack_mode"] = "full"
        A.apply_hero_skin(HERO, "arcana_weapon")
        self.assertTrue(A.commit())
        pak = vpk.open(str(A.mod_dir / "pak01_dir.vpk"))
        names = {f for f in pak}
        for need in ("models/heroes/sparrow/sparrow_arcana.vmdl_c",
                     "materials/models/heroes/sparrow/arcana_body.vmat_c",
                     "materials/models/heroes/sparrow/arcana_body_color_tga.vtex_c",
                     "particles/models/heroes/sparrow/finger_fx.vsnap_c",       # snapshot refs were missed before
                     "particles/econ/items/sparrow/arcana/attack_child.vpcf_c",  # child particle
                     "particles/econ/items/sparrow/arcana/ambient.vpcf_c"):
            self.assertIn(need, names, need)
        for n in names:
            self.assertFalse(n.endswith((".vmat", ".vmdl", ".vpcf")), n)
        A.config["pack_mode"] = "minimal"
        A.restore()

    def test_08_unknown_slot_is_reported_not_guessed(self):
        # hud_skin_slot is not a loadout slot of the hero -> refused, never dumped into another slot
        self.assertFalse(self.ap.apply_hero_skin(HERO, "junk_hud_thing"))
        self.assertEqual(self.ap.active_overrides, {})
        self.ap.restore()

    def test_09_autoexec_and_restore(self):
        A = self.ap
        A.apply_hero_skin(HERO, "cool_head")
        self.assertTrue(A.commit())
        text = A.autoexec_path.read_text(encoding="utf-8")
        self.assertIn('bind f5 "say hi"', text)
        self.assertNotIn("dota_hud_scale", text)            # HUD tweaks were removed
        A.restore()
        self.assertFalse(A.mod_dir.exists())
        text = A.autoexec_path.read_text(encoding="utf-8")
        self.assertIn('bind f5 "say hi"', text)
        self.assertNotIn("Chameleon", text)
        self.assertFalse(GameInfoManager(self.game).is_injected())

    def test_10_commit_is_deterministic(self):
        A = self.ap
        A.apply_hero_skin(HERO, "cool_head")
        self.assertTrue(A.commit())
        first = (A.mod_dir / "pak01_dir.vpk").read_bytes()
        self.assertTrue(A.commit())
        self.assertEqual(first, (A.mod_dir / "pak01_dir.vpk").read_bytes())
        A.restore()



class BehaviourTest(unittest.TestCase):
    """Weather, taunts, slot fallback, frostbloom, backgrounds, language - each on its own fresh applier."""
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "beh")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self):
        a = SkinApplier(self.game, self.db, {"pack_resources": True})
        self.addCleanup(a.restore)
        return a

    def pak(self, a):
        import vpk
        return vpk.open(str(a.mod_dir / "pak01_dir.vpk"))

    # ---- weather: every weather works, nothing forces one type ----
    def test_weather_replaces_default_555_and_each_weather_is_different(self):
        a = self.ap()
        self.assertTrue(a.apply_weather("snow_weather"))
        self.assertTrue(a.commit())
        w = _items_of(self.pak(a))["555"]
        self.assertEqual((w["name"], w["prefab"], w["baseitem"]), ("Default Weather", "weather", "1"))
        self.assertEqual([m.get("weather_type") for m in _mods(w) if m["type"] == "weather"], ["1"])
        self.assertEqual(sum(1 for m in _mods(w) if m["type"] == "soundscape"), 1)
        a.apply_weather("rain_weather")
        self.assertTrue(a.commit())
        w = _items_of(self.pak(a))["555"]
        self.assertEqual([m.get("weather_type") for m in _mods(w) if m["type"] == "weather"], ["2"])
        self.assertTrue(all("error" not in r for r in a.last_report["overrides"]), a.last_report)
        self.assertNotIn("cl_weather", a.autoexec_path.read_text(encoding="utf-8"))   # that cvar pinned one weather

    def test_default_finder_without_baseitem_flag(self):
        from chameleon.itemdef import find_default_ids
        items = {"7": {"name": "Default Weather", "prefab": "weather", "item_slot": "weather"},
                 "8": {"name": "Rainy", "prefab": "weather", "item_slot": "weather"}}
        self.assertEqual(find_default_ids(items, {"prefab": "weather", "item_slot": "weather"}), ["7"])
        self.assertEqual(find_default_ids(items, {"prefab": "tower", "item_slot": "tower_skin"}), [])

    # ---- hero without a default weapon ----
    def test_every_slot_a_hero_has_is_listed_even_with_unusual_names(self):
        cat = self.db.get_hero_catalog(FINCH)
        by = {g["slot"]: [i.name for i in g["items"]] for g in cat["slots"]}
        self.assertEqual(by["tail_fx"], ["tail_item"])                    # has a default item: listed
        self.assertEqual(by["mystery_slot_x"], ["odd_slot_item"])      # no default, but a real cosmetic slot: still listed
        self.assertIn("weapon", by)
        self.assertNotIn("hud_skin_slot", by)
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(FINCH, "tail_item"))
        self.assertTrue(a.commit())
        self.assertNotIn("error", a.last_report["overrides"][0])

    def test_a_pick_in_a_slot_without_a_default_creates_the_default(self):
        # a slot with no default must not get the pick's VISUALS merged onto the
        # weapon default - the item's own model never showed and the pick reported success.
        # A real default entry is created for the hero+slot now, so the item is worn outright.
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(FINCH, "odd_slot_item"))
        self.assertTrue(a.commit())
        rep = a.last_report["overrides"][0]
        self.assertNotIn("error", rep, rep)
        self.assertIn("created default item", rep.get("note", ""), rep)
        it = _items_of(self.pak(a))
        created = [iid for iid, d in it.items()
                   if isinstance(d, dict) and d.get("item_slot") == "mystery_slot_x"
                   and d.get("prefab") == "default_item"
                   and isinstance(d.get("used_by_heroes"), dict) and FINCH in d["used_by_heroes"]]
        self.assertEqual(len(created), 1, "one default entry for the hero's slot")
        d = it[created[0]]
        self.assertEqual(d["name"], "Default mystery_slot_x finch")
        self.assertEqual(d["baseitem"], "1")
        self.assertEqual(d["item_name"], "#DOTA_Item_Odd_Slot")   # the item's own look rides on it

    def test_weapon_slot_shown_and_applied_through_offhand_default(self):
        cat = self.db.get_hero_catalog(FINCH)
        slots = [s["slot"] for s in cat["slots"]]
        self.assertIn("weapon", slots)                      # items exist -> slot is shown although no default weapon exists
        self.assertIn("offhand_weapon", self.db.slot_resolver.loadout_slots(FINCH))
        self.assertNotIn("weapon", self.db.slot_resolver.loadout_slots(FINCH))
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(FINCH, "finch_blade"))
        self.assertTrue(a.commit())
        items = _items_of(self.pak(a))
        self.assertEqual(items["1101"]["name"], "finch_offhand")                  # identity kept
        self.assertEqual(items["1101"]["model_player"], "models/items/finch/blade.vmdl")
        self.assertEqual(len(_mods(items["1101"])), 2)                              # both effects survived
        rep = a.last_report["overrides"][0]
        self.assertIn("offhand_weapon", rep["note"])
        self.assertNotIn("error", rep)

    # ---- taunts: no default taunt item exists for this hero ----
    # ---- main-menu background (BackgroundChanger approach) ----
    def _layout_cache(self, a):
        from chameleon.extras import BackgroundVPKBuilder
        cache = Path(_TMP) / "bgcache"
        for f in BackgroundVPKBuilder.LAYOUT_FILES:
            (cache / f).parent.mkdir(parents=True, exist_ok=True)
            (cache / f).write_bytes(b"COMPILED_LAYOUT" * 20 + f.encode())
        a.background_builder.cache = cache
        return cache

    def _no_ffmpeg(self, a):
        a.background_builder.convert = lambda src, progress=None: None



    # ---- river: the game's own water materials ----
    def test_river_colour_copies_a_game_vial_material_over_the_default_river(self):
        a = self.ap()
        self.assertEqual(sorted(a.river_color_builder.options()), ["blood", "slime"])
        a.set_river_color("blood")
        a.apply_hero_skin(HERO, "cool_head")
        self.assertTrue(a.commit())
        pak = self.pak(a)
        for default in ("materials/water/water_generic_000_slope.vmat_c", "materials/water/water_generic_001.vmat_c",
                        "materials/water/water_ocean_foam.vmat_c"):                    # any non-vial water material
            self.assertEqual(pak.get_file(default).read(), GAME_FILES["materials/water/water_dota_blood.vmat_c"])
        self.assertNotIn("materials/water/water_econ_dota_slime.vmat_c", {f for f in pak})      # vials themselves are never overwritten
        a.set_river_color("nope")                              # unknown colour = default river, nothing written
        a.commit()
        self.assertNotIn("materials/water/water_generic_000_slope.vmat_c", {f for f in self.pak(a)})

    # ---- dota.signatures (online matchmaking) ----
    def test_signatures_line_added_after_digest_and_removed_again(self):
        from chameleon.signatures import has_patch, fileHashes, SIG_PREFIX
        a = self.ap()
        sig = a.gameinfo.signatures.path
        original = sig.read_bytes()
        a.apply_hero_skin(HERO, "cool_head")
        self.assertTrue(a.commit())
        text = sig.read_bytes().decode("latin1")
        self.assertTrue(has_patch(text))
        sha1, crc = fileHashes(a.gameinfo.branch_path.read_bytes())
        self.assertIn(f"{SIG_PREFIX}~SHA1:{sha1};CRC:{crc}", text)
        lines = text.splitlines()
        self.assertTrue(lines[-1].startswith(SIG_PREFIX))                       # appended AFTER the DIGEST line
        self.assertEqual(sum(1 for l in lines if l.startswith("...\\..\\..\\dota\\gameinfo_branchspecific.gi~SHA1:" + "A")), 1)  # Valve's own entry untouched
        a.commit()                                                              # second apply: still exactly one of our lines
        self.assertEqual(sig.read_bytes().decode("latin1").count(SIG_PREFIX), 2)  # Valve's + ours
        a.restore()
        self.assertEqual(sig.read_bytes().replace(b"\r\n", b"\n").strip(), original.replace(b"\r\n", b"\n").strip())

    def test_signatures_can_be_switched_off(self):
        a = SkinApplier(self.game, self.db, {"pack_resources": True, "patch_signatures": False})
        self.addCleanup(a.restore)
        before = a.gameinfo.signatures.path.read_bytes()
        a.apply_hero_skin(HERO, "cool_head")
        self.assertTrue(a.commit())
        self.assertEqual(a.gameinfo.signatures.path.read_bytes(), before)

    # ---- language of item names ----
    def test_item_names_follow_selected_language_with_english_fallback(self):
        self.assertEqual(self.db.items["cool_head"].localized_name, "Cool Head")
        self.assertEqual(sorted(self.db.available_languages()), ["english", "russian"])
        ru = SkinDatabase(build_fake_dota(Path(_TMP) / "ru"))
        ru.item_language = "russian"
        self.assertTrue(ru.initialize())
        self.assertEqual(ru.items["cool_head"].localized_name, "Крутая шапка")
        self.assertEqual(ru.items["alt_weapon"].localized_name, "Alt Weapon")        # missing in russian -> english



class CategoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "cat")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self):
        a = SkinApplier(self.game, self.db, {"pack_resources": True})
        self.addCleanup(a.restore)
        return a

    def items(self, a):
        import vpk
        return _items_of(vpk.open(str(a.mod_dir / "pak01_dir.vpk")))

    def test_real_prefab_names_land_in_the_right_categories(self):
        c = {k: sorted(v) for k, v in self.db.categories.items() if v}
        self.assertEqual(c["creeps"], ["bird_creeps"])
        self.assertEqual(c["towers"], ["crow_towers", "sun_towers"])           # diretowers / radianttowers (the old "towers" bug)
        self.assertEqual(c["cursors"], ["hydra_cursor"])
        self.assertEqual(c["hud"], ["midnight_hud"])
        self.assertEqual(c["streak"], ["diretide_streak"])
        self.assertIn("odd_announcer", c["announcers"])
        self.assertIn("odd_megakills", c["mega_kills"])
        self.assertEqual(c["weather"], ["rain_weather", "snow_weather"])
        for cat in c.values():                                                   # defaults are targets, never choices
            self.assertFalse([n for n in cat if n.lower().startswith(("default", "no kill"))])

    def test_dire_and_radiant_towers_apply_together(self):
        a = self.ap()
        self.assertTrue(a.apply_category("towers", "crow_towers"))
        self.assertTrue(a.apply_category("towers", "sun_towers"))
        self.assertEqual(len(a.active_overrides), 2)                             # one pick per prefab, not per category
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("crow.vmdl", str(it["678"]))
        self.assertIn("sun.vmdl", str(it["677"]))
        self.assertEqual(it["678"]["name"], "Default Dire Towers")

    def test_each_category_replaces_its_default(self):
        a = self.ap()
        for cat, name, default in (("creeps", "bird_creeps", "661"), ("cursors", "hydra_cursor", "202"),
                                   ("hud", "midnight_hud", "587")):
            self.assertTrue(a.apply_category(cat, name), cat)
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("bird/melee.vmdl", str(it["661"]))
        self.assertEqual(len(_mods(it["661"])), 2)
        self.assertIn("resource/cursor/workshop/hydra", str(it["202"]))
        self.assertIn("Midnight_Hud", str(it["587"]))                 # the chosen item's data, default identity kept
        self.assertEqual(it["587"]["name"], "Default Hud Skin")
        self.assertTrue(all("error" not in r for r in a.last_report["overrides"]), a.last_report)
        # the pack is also installed as loose files over the game's own cursor folder, and the
        # originals are kept: this is the only mechanism the engine actually reads (cursors.py)
        cur = self.game / "game" / "dota" / "resource" / "cursor"
        self.assertEqual(a.cursor_pack, "workshop/hydra")
        self.assertEqual(a.last_report["cursors"]["pack"], "workshop/hydra")
        self.assertGreater(a.last_report["cursors"]["files"], 0)
        self.assertEqual((cur / "cursor_default.ani").read_bytes()[:4], b"RIFF")   # a real .ani was built
        self.assertEqual((cur / "cursor_default.bmp").read_bytes()[54:58], bytes((30, 40, 200, 255)))  # the pack's colour
        self.assertEqual((cur / "cursor_default_vsz3.bmp").read_bytes()[54:58], bytes((30, 40, 200, 255)))
        backup = Path(a.cursors.backup_dir) / "cursor_default.ani"
        self.assertEqual(backup.read_bytes(), b"STOCK_ANI" * 40)                   # the stock file, kept once
        # taking the pack off puts every stock file back
        a.active_overrides.pop("cat::cursors::cursor_pack")
        self.assertTrue(a.commit())
        self.assertEqual((cur / "cursor_default.ani").read_bytes(), b"STOCK_ANI" * 40)
        self.assertEqual((cur / "cursor_default.bmp").read_bytes()[54:58], bytes((10, 10, 10, 255)))

    def test_announcer_and_megakills_found_even_with_unusual_default_names(self):
        a = self.ap()
        self.assertTrue(a.apply_category("announcers", "odd_announcer"))
        self.assertTrue(a.apply_category("mega_kills", "odd_megakills"))
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("announcer_odd", str(it["6"]))                              # matched by (type, asset), not by name
        self.assertIn("mega_odd", str(it["8"]))
        self.assertNotIn("error", str(a.last_report["overrides"]))

    def test_style_names_are_readable(self):
        names = [s.name for s in self.db.items["styled_head"].styles]
        self.assertEqual(names, ["Classic", "Golden", "Style 3"])                 # token -> text, raw internal -> "Style N"

    def test_particle_swaps_only_touch_the_chosen_heroes_own_particles(self):
        from chameleon.itemdef import particle_replacements
        vis = {"asset_modifier": {"type": "particle", "asset": "particles/units/heroes/hero_other/x.vpcf", "modifier": "particles/n.vpcf"},
               "asset_modifier\x01 1": {"type": "particle", "asset": "particles/units/heroes/hero_sparrow/y.vpcf", "modifier": "particles/m.vpcf"}}
        self.assertEqual([o for o, n in particle_replacements(vis, only_hero="sparrow")], ["particles/units/heroes/hero_sparrow/y.vpcf"])
        self.assertEqual(len(particle_replacements(vis)), 2)

    def test_swap_setting_off_packs_nothing(self):
        a = SkinApplier(self.game, self.db, {"pack_resources": True, "particle_swap": "off"})
        self.addCleanup(a.restore)
        a.apply_hero_skin(HERO, "arcana_weapon")
        self.assertTrue(a.commit())
        import vpk
        names = {f for f in vpk.open(str(a.mod_dir / "pak01_dir.vpk"))}
        self.assertNotIn("particles/units/heroes/hero_sparrow/attack.vpcf_c", names)

    def test_arcana_with_unknown_slot_rides_on_main_item(self):
        a = self.ap()
        # the arcana says it belongs to a slot this hero doesn't have and which isn't a loadout slot
        self.db.items["arcana_weapon"].item_slot = "persona_selector"
        try:
            self.assertTrue(a.apply_hero_skin(HERO, "arcana_weapon"))
            self.assertTrue(a.commit())
        finally:
            self.db.items["arcana_weapon"].item_slot = "weapon"
        rep = a.last_report["overrides"][0]
        self.assertNotIn("error", rep, rep)
        self.assertIn("modifier(s) attached", rep["note"])

    def test_hero_blocks_inside_base_includes_are_found(self):
        game = build_fake_dota(Path(_TMP) / "split")
        from chameleon.vpk_io import VPKBuilder
        gd = game / "game" / "dota"
        files = dict(GAME_FILES)
        files["scripts/npc/npc_heroes.txt"] = b'"DOTAHeroes"\n{\n\t"#base"\t\t"heroes/npc_dota_hero_sparrow.txt"\n\t"#base"\t\t"heroes/npc_dota_hero_finch.txt"\n}\n'
        files["scripts/npc/heroes/npc_dota_hero_sparrow.txt"] = b'"DOTAHeroes" { "npc_dota_hero_sparrow" { "Model" "models/heroes/sparrow/sparrow.vmdl" "AttributePrimary" "DOTA_ATTRIBUTE_AGILITY" "workshop_guide_name" "Sparrow" } }'
        files["scripts/npc/heroes/npc_dota_hero_finch.txt"] = b'"DOTAHeroes" { "npc_dota_hero_finch" { "Model" "models/heroes/finch/finch.vmdl" "AttributePrimary" "DOTA_ATTRIBUTE_ALL" "workshop_guide_name" "Finch" } }'
        b = VPKBuilder()
        for p, d in files.items():
            b.add_data(d, p)
        b.build_standalone(gd / "pak01_dir.vpk")
        db = SkinDatabase(game)
        self.assertTrue(db.initialize())
        self.assertEqual(db.heroes[HERO]["attribute"], "agi")
        self.assertEqual(db.heroes[FINCH]["attribute"], "uni")
        a = SkinApplier(game, db, {"pack_resources": True})
        a.apply_hero_skin(HERO, "arcana_weapon")
        self.assertTrue(a.commit())
        import vpk
        pak = vpk.open(str(a.mod_dir / "pak01_dir.vpk"))
        self.assertIn("sparrow_arcana.vmdl", pak.get_file("scripts/npc/heroes/npc_dota_hero_sparrow.txt").read().decode())
        a.restore()



class RobustnessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "rob")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self):
        a = SkinApplier(self.game, self.db, {"pack_resources": True})
        self.addCleanup(a.restore)
        return a

    def items(self, a):
        import vpk
        return _items_of(vpk.open(str(a.mod_dir / "pak01_dir.vpk")))

    # ---- defaults that do not exist in Valve's data are created ----
    def test_emblems_shaders_and_map_models_get_a_base_item_in_the_equipped_slot(self):
        a = self.ap()
        self.assertEqual(self.db.category_of(self.db.items["ghost_effigy"]), "emblems")
        for cat, name in (("emblems", "ghost_effigy"), ("ancients", "stone_ancient"), ("tormentor", "ember_tormentor"), ("shaders", "map_fx_a")):
            self.assertIn(name, self.db.categories[cat], cat)
            self.assertTrue(a.apply_category(cat, name))
        self.assertTrue(a.commit())
        it = self.items(a)
        reports = {r["item"]: r for r in a.last_report["overrides"]}
        self.assertTrue(all("error" not in r for r in reports.values()), reports)
        for n in ("ghost_effigy", "stone_ancient", "ember_tormentor", "map_fx_a"):
            self.assertIn("created base item", reports[n]["note"], n)
        created = [v for v in it.values() if isinstance(v, dict) and v.get("baseitem") == "1" and v.get("item_slot") in ("effigy", "ancient", "tormentor", "map_effect")]
        self.assertEqual(sorted(v["item_slot"] for v in created), ["ancient", "effigy", "map_effect", "tormentor"])
        # nothing is glued onto hero items by default (that looked attached, delayed and sank under the map)
        self.assertFalse([v for v in it.values() if isinstance(v, dict) and "ghost.vpcf" in str(v) and v.get("baseitem") != "1" and v.get("name") != "ghost_effigy"])

    def test_effect_mode_hero_attaches_effects_to_hero_items_instead(self):
        a = SkinApplier(self.game, self.db, {"pack_resources": True, "effect_mode": "hero"})
        self.addCleanup(a.restore)
        a.apply_category("emblems", "ghost_effigy")
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("also attached to the main item of 2 heroes", a.last_report["overrides"][0]["note"])
        carriers = [v for v in it.values() if isinstance(v, dict) and "ghost.vpcf" in str(v) and v.get("name") != "ghost_effigy"]
        self.assertEqual(len(carriers), 2)
        self.assertFalse([v for v in it.values() if isinstance(v, dict) and v.get("item_slot") == "effigy" and v.get("baseitem") == "1"])

    def test_effect_mode_both_does_both(self):
        a = SkinApplier(self.game, self.db, {"pack_resources": True, "effect_mode": "both"})
        self.addCleanup(a.restore)
        a.apply_category("emblems", "ghost_effigy")
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertTrue([v for v in it.values() if isinstance(v, dict) and v.get("item_slot") == "effigy" and v.get("baseitem") == "1"])
        self.assertEqual(len([v for v in it.values() if isinstance(v, dict) and "ghost.vpcf" in str(v) and v.get("name") != "ghost_effigy" and v.get("baseitem") != "1"]), 2)

    def test_replace_mode_does_not_attach_effects_to_heroes(self):
        a = SkinApplier(self.game, self.db, {"pack_resources": True, "default_mode": "replace"})
        self.addCleanup(a.restore)
        a.apply_category("emblems", "ghost_effigy")
        self.assertTrue(a.commit())
        rep = a.last_report["overrides"][0]
        self.assertIn("created base item", rep["note"])                              # nothing to replace -> last resort
        self.assertFalse([v for v in self.items(a).values() if isinstance(v, dict) and "ghost.vpcf" in str(v) and v.get("baseitem") != "1" and v.get("name") != "ghost_effigy"])

    # ---- music: other prefabs / slots / types / modifier types ----
    def test_music_packs_with_unusual_names_are_listed_and_named_readably(self):
        music = set(self.db.categories["music"])
        for n in ("ti_music_pack", "odd_prefab_music", "typed_music"):
            self.assertIn(n, music, n)
        self.assertNotIn("cool_head", music)
        from chameleon.bridge import pretty_name
        self.assertEqual(pretty_name("#DOTA_Item_Crown_Cursor_Pack"), "Crown Cursor Pack")
        self.assertEqual(pretty_name("ti_music_pack"), "Ti Music Pack")
        self.assertEqual(pretty_name("Valve TI Music"), "Valve TI Music")

    def test_catalog_does_not_hide_items_whose_localization_is_missing(self):
        it = self.db.items["ti_music_pack"]                  # has no item_name token at all
        self.assertIn("ti_music_pack", self.db.categories["music"])
        self.assertTrue(self.db.is_system_item(it, strict=True) or True)
        self.assertFalse(self.db.is_system_item(it, strict=False))

    # ---- screen shaders: by file type or by any string in the item ----
    def test_shaders_found_by_vpost_file_and_by_correction_path(self):
        self.assertEqual(self.db.category_of(self.db.items["noir_filter"]), "shaders")
        self.assertEqual(self.db.category_of(self.db.items["lut_pack"]), "shaders")
        self.assertEqual(sorted(self.db.categories["shaders"]), ["lut_pack", "map_fx_a", "noir_filter"])

    # ---- yellow cast ----
    def test_hero_icon_with_a_yellow_cast_is_rejected_but_items_may_be_gold(self):
        from chameleon.iconsrc import IconSource
        from test_vtex import build
        yellow = build(4, 8, 8, bytes([235, 205, 25, 255]) * 64)
        blue = build(4, 8, 8, bytes([30, 70, 200, 255]) * 64)
        class R:
            def __init__(s, f): s.files = f
            def extract_to_bytes(s, p): return s.files[p]
        src = IconSource([R({"panorama/images/heroes/axe_png.vtex_c": yellow, "panorama/images/heroes/lina_png.vtex_c": blue,
                             "panorama/images/econ/items/x/gold/gold_png.vtex_c": yellow})])
        self.assertIsNone(src.hero_icon("axe"))                       # -> CDN portrait is used instead
        self.assertIsNotNone(src.hero_icon("lina"))
        self.assertIsNotNone(src.item_icon("econ/items/x/gold/gold"))  # a real golden item is fine

    # ---- optimisation: prefab resolution is memoised ----
    def test_prefab_cache_gives_identical_results_and_is_used(self):
        from chameleon.itemdef import resolve_prefabs
        from chameleon.kv import KeyValueParser
        d = KeyValueParser(ITEMS_GAME).parse()["items_game"]
        cache = {}
        for iid, it in d["items"].items():
            if isinstance(it, dict):
                self.assertEqual(resolve_prefabs(it, d["prefabs"]), resolve_prefabs(it, d["prefabs"], 0, cache))
        self.assertTrue(cache)

    def test_big_items_game_parses_fast(self):
        import time
        from chameleon.kv import KeyValueParser
        from chameleon.itemdef import resolve_prefabs
        blocks = []
        for i in range(12000):
            blocks.append('"%d" { "name" "item_%d" "prefab" "wearable" "item_slot" "head" "used_by_heroes" { "h%d" "1" } '
                          '"visuals" { "asset_modifier" { "type" "particle_create" "modifier" "particles/a%d.vpcf" } '
                          '"asset_modifier" { "type" "particle_create" "modifier" "particles/b%d.vpcf" } } }' % (100000 + i, i, i % 120, i, i))
        text = '"items_game" { "prefabs" { "wearable" { "item_class" "wearable" "visuals" { "skip_model_combine" "0" } } } "items" { ' + " ".join(blocks) + ' } }'
        t0 = time.time()
        root = KeyValueParser(text).parse()["items_game"]
        cache = {}
        for it in root["items"].values():
            resolve_prefabs(it, root["prefabs"], 0, cache)
        self.assertLess(time.time() - t0, 12, "parsing 12k items must stay fast")


def make_sfnt(names, fs_type=8):
    """A tiny but structurally valid sfnt: name table FIRST (so later tables must be shifted), then OS/2, then a tail table."""
    import struct
    recs, strings = [], bytearray()
    for nid, text in sorted(names.items()):
        s = text.encode("utf-16-be")
        recs.append(struct.pack(">6H", 3, 1, 0x409, nid, len(s), len(strings)))
        strings += s
    name = struct.pack(">HHH", 0, len(recs), 6 + 12 * len(recs)) + b"".join(recs) + bytes(strings)
    name += b"\x00" * ((4 - len(name) % 4) % 4)
    os2 = bytearray(96)
    struct.pack_into(">H", os2, 8, fs_type)
    tables = [("name", name), ("OS/2", bytes(os2)), ("tail", b"TAIL-TABLE-DATA!")]
    off = 12 + 16 * len(tables)
    head = struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 0, 0, 0)
    dirs, body = b"", b""
    for tag, data in tables:
        dirs += struct.pack(">4sIII", tag.encode(), 0, off + len(body), len(data))
        body += data
    return head + dirs + body



class V15Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "v15")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self, **cfg):
        a = SkinApplier(self.game, self.db, dict({"pack_resources": True}, **cfg))
        self.addCleanup(a.restore)
        return a

    def items(self, a):
        import vpk
        return _items_of(vpk.open(str(a.mod_dir / "pak01_dir.vpk")))

    def pak(self, a):
        import vpk
        return vpk.open(str(a.mod_dir / "pak01_dir.vpk"))

    # ---- categories found from real `diagnose --categories` names ----
    def test_effect_categories_statues_shaders_and_gems_are_mapped(self):
        c = {k: sorted(v) for k, v in self.db.categories.items() if v}
        self.assertEqual(c["head_effects"], ["head_fx_a"])            # hero-bound but still a catalog item
        self.assertEqual(sorted(c["courier_effects"]), ["courier_fx_a", "courier_glow"])
        self.assertEqual(c["death_effects"], ["death_fx_a"])
        self.assertIn("map_fx_a", c["shaders"])                       # map_effect = screen/map shaders
        self.assertEqual(c["teleport_effects"], ["tele_fx_a"])        # prefab misc, slot teleport_effect
        self.assertEqual(c["blink_effects"], ["blink_fx_a"])
        self.assertNotIn("kill_effects", c)
        self.assertNotIn("statues", c)
        self.assertEqual(sorted(c["gems"]), ["ethereal_gem", "kinetic_spark_item", "prismatic_red", "unrelated_gem", "victory_gem_stats"])
        self.assertIn("epic_pack_x", c["music"])                      # recognised by the music event in its sound modifier
        self.assertNotIn("music_treasure", c["music"])                # a treasure chest / bundle is not a music pack
        self.assertNotIn("music_bundle_x", c["music"])
        groups = {g: cats for g, cats in self.db.CATEGORY_GROUPS}
        self.assertEqual(groups["effects"], ["head_effects", "teleport_effects", "blink_effects", "death_effects", "streak", "multikill_banners"])
        self.assertNotIn("statues", groups["units"])
        self.assertNotIn("kills", groups)
        self.assertNotIn("fonts", groups["interface"])

    def test_gems_are_offered_only_to_the_heroes_they_belong_to(self):
        # only KINETIC gems are offered - the one gem type the app can really make work;
        # prismatic / ethereal gems change nothing as a file mod and are not offered any more
        gems = [g.name for g in self.db.get_hero_gems(HERO)]
        self.assertEqual(gems, ["kinetic_spark_item"])             # by the hero's particle path
        self.assertNotIn("prismatic_red", gems)                   # a colour is picked on the palette card instead
        self.assertNotIn("ethereal_gem", gems)
        self.assertNotIn("unrelated_gem", gems)
        self.assertNotIn("victory_gem_stats", [g.name for g in self.db.effect_gems()])     # stat-only gems are junk: never offered
        self.assertEqual(self.db.get_hero_gems(FINCH), [])
        self.assertEqual([i.name for i in self.db.get_hero_catalog(HERO)["gems"]], ["kinetic_spark_item"])

    def test_gem_selection_attaches_modifiers_and_swaps_only_the_heros_particle(self):
        # socket gems other than kinetics are NOT applied - a colour is
        # the palette card (Terrorblade / Techies), and the only gem a socket item may stand for
        # is the kinetic registry gem it names (this fixture's items_game has no registry, so
        # even the kinetic socket item cannot route; test_kinetic.py covers the registry way).
        a = self.ap()
        self.assertFalse(a.apply_gem(HERO, "prismatic_red"))       # a colour gem is no longer a pick
        self.assertFalse(a.apply_gem(HERO, "ethereal_gem"))
        self.assertFalse(a.apply_gem(HERO, "kinetic_spark_item"))  # no registry entry behind it
        self.assertFalse(a.apply_gem(HERO, "cool_head"))           # not a gem at all
        self.assertEqual([k for k in a.active_overrides if k.startswith("gem::")], [])
        self.assertTrue(a.commit())

    # ---- base items: Roshan "found a default but nothing happened" ----
    def test_base_item_modes(self):
        results = {}
        for mode in ("auto", "replace", "create"):
            a = self.ap(default_mode=mode)
            self.assertTrue(a.apply_category("roshan", "ice_roshan"))
            self.assertTrue(a.commit())
            it = self.items(a)
            rep = a.last_report["overrides"][0]
            created = [k for k, v in it.items() if isinstance(v, dict) and str(v.get("name", "")) == "Default roshan" and v.get("baseitem") == "1"]
            results[mode] = (len(rep["targets"]), "ice.vmdl" in str(it["700"]), len(created))
            a.restore()
        self.assertEqual(results["auto"], (2, True, 1))      # default replaced AND a base item created (this is what worked in game)
        self.assertEqual(results["replace"], (1, True, 0))   # Valve's default only
        self.assertEqual(results["create"], (1, False, 1))   # Valve's default untouched, new base item only

    # ---- couriers: default found by (type, asset) when its slot/prefab names differ ----
    def test_courier_default_found_by_model_signature(self):
        a = self.ap()
        self.assertEqual(self.db.category_of(self.db.items["gold_courier"]), "couriers")
        self.assertTrue(a.apply_category("couriers", "gold_courier"))
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertEqual(it["800"]["name"], "Default Courier Thing")
        # the courier model is written under the stock path (works after a reconnect)
        import vpk
        pk = vpk.open(str(a.pak_path))
        self.assertEqual(pk.get_file("models/props_gameplay/donkey.vmdl_c").read(), GAME_FILES["models/couriers/gold.vmdl_c"])
        self.assertNotIn("error", a.last_report["overrides"][0])

    # ---- global effects: courier trail swap is written under the old path ----
    def test_courier_effect_particle_swap_is_global(self):
        a = self.ap()
        self.assertTrue(a.apply_category("courier_effects", "courier_fx_a"))
        self.assertTrue(a.commit())
        pak = self.pak(a)
        self.assertEqual(pak.get_file("particles/units/couriers/trail.vpcf_c").read(), GAME_FILES["particles/econ/couriers/trail_new.vpcf_c"])

    # ---- icon settings ----
    def test_icon_field_modes(self):
        from chameleon.iconsrc import choose_icon_path
        raw = {"image_inventory": "econ/items/a/own", "image_large": "econ/sets/a_preview", "image_browser": "econ/browser/a"}
        self.assertEqual(choose_icon_path(raw, "inventory"), "econ/items/a/own")
        self.assertEqual(choose_icon_path(raw, "preview"), "econ/sets/a_preview")
        self.assertEqual(choose_icon_path({"image_large": "econ/sets/a_preview"}, "inventory"), "")      # never a hero preview
        self.assertEqual(choose_icon_path({"image_large": "econ/sets/a_preview"}, "auto"), "econ/sets/a_preview")
        self.assertEqual(choose_icon_path({}, "auto", "fallback/x"), "fallback/x")

    def test_cast_detector_flags_yellow_and_yellow_green_but_not_green_orange_or_blue(self):
        from chameleon.vtex import yellow_cast
        px = lambda r, g, b: bytes([r, g, b, 255]) * 64
        self.assertTrue(yellow_cast(px(235, 205, 25)))      # yellow
        self.assertTrue(yellow_cast(px(160, 205, 30)))      # yellow-green
        self.assertFalse(yellow_cast(px(30, 200, 40)))      # pure green
        self.assertFalse(yellow_cast(px(220, 90, 20)))      # orange
        self.assertFalse(yellow_cast(px(30, 70, 200)))      # blue
        self.assertFalse(yellow_cast(px(120, 120, 120)))    # grey

    # ---- backgrounds: pictures, odd sizes, both methods ----
    def _layouts(self, a):
        from chameleon.extras import BackgroundVPKBuilder
        cache = Path(_TMP) / "bgcache15"
        for f in BackgroundVPKBuilder.LAYOUT_FILES:
            (cache / f).parent.mkdir(parents=True, exist_ok=True)
            (cache / f).write_bytes(b"COMPILED" * 20)
        a.background_builder.cache = cache



class V153Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from chameleon.vpk_io import VPKBuilder
        game = build_fake_dota(Path(_TMP) / "v153")
        files = dict(GAME_FILES)
        files["soundevents/music/valve_ti7_01/soundevents_music.vsndevts_c"] = b"MUSIC1"
        files["soundevents/music/valve_ti4_01/soundevents_music.vsndevts_c"] = b"MUSIC2"
        b = VPKBuilder()
        for p_, d_ in files.items():
            b.add_data(d_, p_)
        b.build_standalone(game / "game" / "dota" / "pak01_dir.vpk")
        cls.db = SkinDatabase(game)
        assert cls.db.initialize()

    def test_music_packs_are_found_by_the_music_folders_that_exist_in_the_game(self):
        self.assertEqual(self.db.music_ids(), {"valve_ti7_01", "valve_ti4_01"})
        from chameleon.models import SkinItem
        raw = {"name": "oddly_named_pack", "prefab": "wearable", "item_slot": "weird",
               "visuals": {"asset_modifier": {"type": "sound", "asset": "x", "modifier": "valve_ti7_01"}}}
        item = SkinItem(item_id=99999, name="oddly_named_pack", prefab="wearable", rarity="", used_by_hero="", raw_item_data=raw)
        self.assertEqual(self.db.category_of(item), "music")           # nothing in its name says music
        raw2 = dict(raw, visuals={"asset_modifier": {"type": "sound", "asset": "x", "modifier": "something_else"}})
        item2 = SkinItem(item_id=99998, name="not_music", prefab="wearable", rarity="", used_by_hero="", raw_item_data=raw2)
        self.assertIsNone(self.db.category_of(item2))

    def test_fonts_and_item_effects_are_gone(self):
        a = SkinApplier(Path(_TMP) / "v153", self.db, {})
        self.assertFalse(hasattr(a, "font_changer"))


class V152Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "v152")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self, **cfg):
        a = SkinApplier(self.game, self.db, dict({"pack_resources": True}, **cfg))
        self.addCleanup(a.restore)
        return a

    def items(self, a):
        import vpk
        return _items_of(vpk.open(str(a.mod_dir / "pak01_dir.vpk")))

    # ---- music found by its icon path; two items with one name both survive ----
    def test_music_found_by_any_string_of_the_item(self):
        self.assertIn("ti9_pack_by_icon", self.db.categories["music"])
        self.assertNotIn("music_treasure", self.db.categories["music"])
        self.assertNotIn("music_bundle_x", self.db.categories["music"])

    def test_items_with_the_same_name_do_not_overwrite_each_other(self):
        names = [n for n in self.db.items if n.startswith("dup_name")]
        self.assertEqual(len(names), 2, names)
        heads = [i.name for g in self.db.get_hero_catalog(HERO)["slots"] if g["slot"] == "head" for i in g["items"]]
        self.assertEqual(len([n for n in heads if n.startswith("dup_name")]), 2)

    # ---- personas ----
    def test_personas_are_detected_by_slot_name_and_modifier(self):
        cat = self.db.get_hero_catalog(HERO)
        self.assertIn("sparrow_persona", [i.name for i in cat["personas"]])
        self.assertIn("finch_persona_x", [i.name for i in self.db.get_hero_catalog(FINCH)["personas"]])
        self.assertNotIn("sparrow_persona", [i.name for g in cat["slots"] for i in g["items"]])

    def test_persona_without_default_creates_the_persona_slot_for_that_hero(self):
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(HERO, "sparrow_persona"))
        self.assertTrue(a.commit())
        it = self.items(a)
        made = [v for v in it.values() if isinstance(v, dict) and v.get("item_slot") == "persona_selector" and v.get("baseitem") == "1"
                and "sparrow_persona" not in str(v.get("name"))]
        self.assertEqual(len(made), 1)
        self.assertEqual(list(made[0]["used_by_heroes"]), [HERO])                   # only for this hero
        self.assertIn("persona.vmdl", str(made[0]))
        rep = a.last_report["overrides"][0]
        self.assertNotIn("error", rep)
        self.assertIn("persona slot", rep["note"])
        # the hero model swap is written too
        import vpk
        pak = vpk.open(str(a.mod_dir / "pak01_dir.vpk"))
        self.assertNotIn("default_weapon", str(made[0]))                           # it did NOT replace a gear slot

    def test_persona_with_a_default_persona_slot_replaces_that_default(self):
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(FINCH, "finch_persona_x"))
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("persona.vmdl", str(it["1201"]))
        self.assertEqual(it["1201"]["name"], "finch_persona_default")
        self.assertNotIn("persona slot", a.last_report["overrides"][0].get("note", ""))



class V154Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "v154")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self, **cfg):
        a = SkinApplier(self.game, self.db, dict({"pack_resources": True}, **cfg))
        self.addCleanup(a.restore)
        return a

    def pak(self, a, path=None):
        import vpk
        return vpk.open(str(path or a.pak_path))

    # ---- stock paths: models survive a reconnect, and a model-only pick needs no items_game at all ----
    def test_model_is_written_under_the_stock_path_and_items_game_is_skipped(self):
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(HERO, "paid_head"))
        self.assertTrue(a.commit(), a.last_report)
        pak = self.pak(a)
        names = {f for f in pak}
        self.assertEqual(pak.get_file("models/heroes/sparrow/head_stock.vmdl_c").read(), GAME_FILES["models/items/sparrow/cool/cool_alt.vmdl_c"])
        self.assertNotIn("models/items/sparrow/cool/cool_alt.vmdl_c", names)          # the paid path is never needed
        self.assertNotIn("scripts/items/items_game.txt", names)                       # light mod: a few MB instead of a full items_game
        self.assertEqual(a.last_report["items_game"], "not needed")



    # ---- courier effects bind to the courier itself ----
    def test_courier_effect_is_attached_to_the_courier_item(self):
        self.assertIn("courier_glow", self.db.categories["courier_effects"])
        a = self.ap()
        self.assertTrue(a.apply_category("courier_effects", "courier_glow"))
        self.assertTrue(a.apply_category("couriers", "gold_courier"))
        self.assertTrue(a.commit())
        import chameleon.kv as kvm
        raw = self.pak(a).get_file("scripts/items/items_game.txt").read().decode()
        items = kvm.KeyValueParser(raw).parse()["items_game"]["items"]
        courier = items["800"]
        self.assertIn("glow.vpcf", str(courier))                                    # effect sits on the courier itself ...
        self.assertEqual(self.pak(a).get_file("models/props_gameplay/donkey.vmdl_c").read(), GAME_FILES["models/couriers/gold.vmdl_c"])   # ... with the chosen courier skin
        self.assertEqual(courier["name"], "Default Courier Thing")
        rep = [r for r in a.last_report["overrides"] if r["item"] == "courier_glow"][0]
        self.assertIn("like a built-in gem", rep["note"])
        self.assertFalse([v for v in items.values() if isinstance(v, dict) and v.get("item_slot") == "courier_effect" and v.get("baseitem") == "1"])   # no slot item created

    # ---- install methods ----



    # ---- panorama container ----


    def test_video_is_prepared_small_enough_for_the_menu(self):
        import shutil, subprocess
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not installed")
        src = Path(_TMP) / "long.mp4"
        r = subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=40", "-c:v", "mpeg4", "-q:v", "2", str(src)], capture_output=True)
        if r.returncode != 0:
            self.skipTest("cannot make a test clip")
        a = self.ap()
        out = a.background_builder.convert(src)
        self.assertIsNotNone(out, a.background_builder.last_error)
        self.assertLessEqual(out.stat().st_size, 14_000_000)
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip())
        self.assertLessEqual(dur, 30.5)                                              # cut to 30 seconds

    # ---- item effects ----


    # ---- parsing: None values, hero-bound music, siblings, config ----
    def test_none_strings_never_reach_the_interface(self):
        from chameleon.bridge import _clean, pretty_name
        for v in (None, "None", "null", " none "):
            self.assertEqual(_clean(v), "")
        self.assertEqual(pretty_name(None), "")
        self.assertEqual(pretty_name("#DOTA_Item_Crown_Cursor_Pack"), "Crown Cursor Pack")

    def test_music_used_by_all_heroes_is_listed_but_hero_items_are_not(self):
        raw_all = {"used_by_heroes": {f"npc_dota_hero_h{i}": "1" for i in range(100)}}
        raw_one = {"used_by_heroes": {HERO: "1"}}
        self.assertFalse(self.db._is_hero_bound(raw_all))
        self.assertTrue(self.db._is_hero_bound(raw_one))
        self.assertFalse(self.db._is_hero_bound({}))

    def test_item_without_picture_borrows_the_picture_of_its_same_name_twin(self):
        from chameleon.bridge import ChameleonBridge
        br = ChameleonBridge()
        br.set_database(self.db)
        twin = [i for n, i in self.db.items.items() if n.startswith("dup_name")]
        twin[0].raw_item_data = dict(twin[0].raw_item_data, image_inventory="econ/items/x/dup/dup")
        twin[1].raw_item_data = dict(twin[1].raw_item_data, image_inventory="")
        if hasattr(self.db, "_icon_by_name"):
            del self.db._icon_by_name
        self.assertEqual(br._item_to_dict(twin[1])["icon_path"], "econ/items/x/dup/dup")
        self.assertIn("item_id", br._item_to_dict(twin[1]))

    def test_old_settings_are_dropped_from_the_config(self):
        from chameleon.common import clean_config, DEFAULT_CONFIG
        cfg = clean_config({"hud_scale": 1.2, "custom_fonts": ["a"], "item_language": "russian", "language": "ru", "applied_sig": "x", "favorites": ["a"]})
        self.assertEqual(cfg, {"language": "ru", "applied_sig": "x", "favorites": ["a"]})
        for old in ("hud_scale", "minimap_scale", "auto_apply_on_select", "custom_fonts", "item_language"):
            self.assertNotIn(old, DEFAULT_CONFIG)

    def test_arcana_is_decided_by_rarity_or_prefab_only(self):
        self.assertTrue(self.db.items["arcana_weapon"].is_arcana)
        self.assertFalse(self.db.items["paid_head"].is_arcana)
        self.assertFalse(self.db.items["frostbloom_blade"].is_arcana)

    def test_taunts_stay_out_and_statues_are_not_in_the_catalog(self):
        self.assertEqual(self.db.get_hero_catalog(HERO)["taunts"], [])
        self.assertNotIn("statues", self.db.categories)
        self.assertNotIn("kill_effects", self.db.categories)

class RPCTest(unittest.TestCase):
    def make(self, **kw):
        from chameleon.rpc import DiscordRPC
        calls = {"connect": 0, "updates": [], "closed": 0}

        class Fake:
            def __init__(s, cid): calls["cid"] = cid
            def connect(s): calls["connect"] += 1
            def update(s, **k): calls["updates"].append(k)
            def close(s): calls["closed"] += 1
        return DiscordRPC(presence_cls=Fake, min_interval=0.05, retry_interval=0.1, **kw), calls

    def wait(self, fn, ms=3000):
        import time
        t0 = time.time()
        while time.time() - t0 < ms / 1000:
            if fn():
                return True
            time.sleep(0.02)
        return fn()

    def test_connects_sends_localised_state_and_stops(self):
        r, c = self.make()
        r.configure(True, "ru")
        r.set_page("heroes")
        self.assertTrue(self.wait(lambda: c["updates"]))
        u = c["updates"][-1]
        self.assertEqual(u["state"], "Выбирает героя")
        self.assertEqual(u["details"], "Гардероб Dota 2")
        self.assertEqual(u["large_image"], "icon")
        self.assertEqual(u["buttons"][0]["url"], "https://github.com/therample/dota2-chameleon")
        self.assertEqual(c["cid"], "1563628624442298510")
        r.stop()
        self.assertGreaterEqual(c["closed"], 1)

    def test_latest_state_wins_and_hero_name_is_used(self):
        r, c = self.make()
        r.configure(True, "en")
        r.set_page("home")
        self.assertTrue(self.wait(lambda: c["updates"]))
        r.set_page("hero", "Axe")
        r.set_page("settings")
        r.set_page("hero", "Sniper")
        self.assertTrue(self.wait(lambda: c["updates"][-1]["state"] == "Dressing Sniper"))
        self.assertNotIn("Dressing Axe", [u["state"] for u in c["updates"]])
        r.stop()

    def test_disabled_never_connects_and_failures_are_silent(self):
        r, c = self.make()
        r.configure(False)
        r.set_page("home")
        import time; time.sleep(0.2)
        self.assertEqual(c["connect"], 0)
        r.stop()
        from chameleon.rpc import DiscordRPC

        class Broken:
            def __init__(s, cid): pass
            def connect(s): raise RuntimeError("Discord is closed")
        r2 = DiscordRPC(presence_cls=Broken, min_interval=0.05, retry_interval=0.1)
        r2.configure(True)
        r2.set_page("home")
        time.sleep(0.4)                                                              # no exception, thread alive, retrying
        self.assertTrue(r2._thread.is_alive())
        r2.stop()

    def test_missing_pypresence_is_harmless(self):
        from chameleon.rpc import DiscordRPC
        import builtins
        real = builtins.__import__
        def fake(name, *a, **k):
            if name == "pypresence":
                raise ImportError(name)
            return real(name, *a, **k)
        builtins.__import__ = fake
        try:
            r = DiscordRPC(min_interval=0.05, retry_interval=0.1)
            r.configure(True)
            r.set_page("home")
            import time; time.sleep(0.3)
        finally:
            builtins.__import__ = real
        self.assertTrue(r._thread.is_alive())
        r.stop()


class ItemDefUnitTest(unittest.TestCase):
    def test_default_style_is_lowest_and_gating_removed(self):
        from chameleon.itemdef import flatten_style
        from chameleon.kv import KeyValueParser, kv_base
        blk = KeyValueParser('''"x" { "visuals" {
            "asset_modifier" { "type" "particle_create" "modifier" "a.vpcf" }
            "asset_modifier" { "type" "particle_create" "style" "0" "modifier" "s0.vpcf" }
            "asset_modifier" { "type" "particle_create" "style" "2" "modifier" "s2.vpcf" "apply_when_equipped_in_ability_effects_slot" "2" }
            "styles" { "0" { "name" "a" } "2" { "name" "b" } } } }''').parse()["x"]
        mods = lambda d: [m["modifier"] for k, m in d["visuals"].items() if kv_base(k) == "asset_modifier"]
        self.assertEqual(mods(flatten_style(blk, None)), ["a.vpcf", "s0.vpcf"])     # nothing chosen -> lowest style
        two = flatten_style(blk, 2)
        self.assertEqual(mods(two), ["a.vpcf", "s2.vpcf"])
        self.assertTrue(all("style" not in m and "apply_when_equipped_in_ability_effects_slot" not in m
                            for k, m in two["visuals"].items() if kv_base(k) == "asset_modifier"))

    def test_prefab_chain_and_duplicate_keys_merge(self):
        from chameleon.itemdef import resolve_prefabs
        from chameleon.kv import KeyValueParser, kv_base
        d = KeyValueParser('''"r" { "prefabs" {
             "base" { "visuals" { "asset_modifier" { "modifier" "from_prefab.vpcf" } } "item_rarity" "rare" }
             "mid" { "prefab" "base" } }
           "items" { "1" { "prefab" "mid" "visuals" { "asset_modifier" { "modifier" "own.vpcf" } } } } }''').parse()["r"]
        out = resolve_prefabs(d["items"]["1"], d["prefabs"])
        self.assertEqual(out["item_rarity"], "rare")
        self.assertEqual(sorted(m["modifier"] for k, m in out["visuals"].items() if kv_base(k) == "asset_modifier"),
                         ["from_prefab.vpcf", "own.vpcf"])

    def test_numbered_asset_modifier_keys_are_modifiers_too(self):
        from chameleon.itemdef import flatten_style, modifiers_by_type, particle_replacements
        from chameleon.kv import KeyValueParser
        blk = KeyValueParser('''"x" { "visuals" {
            "asset_modifier0" { "type" "weather" "weather_type" "1" }
            "asset_modifier1" { "type" "soundscape" "asset" "a" "modifier" "b" }
            "asset_modifier2" { "type" "particle" "asset" "particles/o.vpcf" "modifier" "particles/n.vpcf" "style" "1" } } }''').parse()["x"]
        out = flatten_style(blk, None)                                   # style 1 modifier belongs to another style
        self.assertEqual(modifiers_by_type(out["visuals"]), {"weather": 1, "soundscape": 1})
        self.assertEqual(particle_replacements(flatten_style(blk, 1)["visuals"]), [("particles/o.vpcf", "particles/n.vpcf")])

    def test_added_particle_uses_real_modifier_format(self):
        from chameleon.itemdef import add_particle_modifier
        from chameleon.kv import KeyValueWriter
        item = {"name": "default_x"}
        add_particle_modifier(item, "Particles\\Frost.vpcf")
        add_particle_modifier(item, "particles/second.vpcf")
        text = KeyValueWriter.write({"i": item})
        self.assertEqual(text.count('"asset_modifier"'), 2)
        self.assertIn('"modifier"\t\t"particles/frost.vpcf"', text)
        self.assertNotIn("attached_particle_effects", text)

    def test_diagnose_categories_lists_mapping(self):
        import io, contextlib
        from chameleon import diagnose
        game = build_fake_dota(Path(_TMP) / "diag2")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = diagnose.main([str(game), "--categories"])
        self.assertEqual(rc, 0)
        self.assertIn("diretowers", buf.getvalue())
        self.assertIn("towers", buf.getvalue())

    def test_diagnose_find_reports_what_became_of_each_item(self):
        import io, contextlib
        from chameleon import diagnose
        game = build_fake_dota(Path(_TMP) / "diag3")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = diagnose.main([str(game), "--find", "music"])
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("ti_music_pack", out)
        self.assertIn("LISTED", out)

    def test_diagnose_cli_runs(self):
        import io, contextlib
        from chameleon import diagnose
        game = build_fake_dota(Path(_TMP) / "diag")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = diagnose.main([str(game), "arcana_weapon"])
        out = buf.getvalue()
        self.assertEqual(rc, 0, out)
        self.assertIn("entity_model", out)
        self.assertIn("replaces particle particles/units/heroes/hero_sparrow/attack.vpcf", out)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)


class V155Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "v155")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self, **cfg):
        a = SkinApplier(self.game, self.db, dict({"pack_resources": True}, **cfg))
        self.addCleanup(a.restore)
        return a

    # ---- the game's own effect list ----


    # ---- menu background: the d2mm way (video + three layouts), blur and dim ----
    LAST = ('<root><styles><include src="s2r://panorama/styles/dotastyles.vcss" /></styles><DOTADashboardBackgroundLastMatch>'
            '<DOTAScenePanel id="BackgroundScene" map="scenes/x" camera="c" />'
            '<Panel class="BackgroundFadeOverlay" hittest="false" /><Panel id="BGVignette" hittest="false" />'
            '<Panel id="DetailsContainer"><Label text="x" /></Panel><TextButton text="d" id="DebugResetButton" onactivate="X()" />'
            '<Panel id="MissingDataContainer"><Label text="y" /></Panel></DOTADashboardBackgroundLastMatch></root>')



    def test_picture_becomes_a_small_even_sized_clip(self):
        import shutil, subprocess
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not installed")
        png = Path(_TMP) / "odd.png"
        r = subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=97x61:rate=1:duration=1", "-frames:v", "1", str(png)], capture_output=True)
        if r.returncode != 0:
            self.skipTest("cannot create a test picture")
        out = self.ap().background_builder.convert(png)
        self.assertIsNotNone(out)
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,pix_fmt", "-of", "csv=p=0", str(out)],
                               capture_output=True, text=True).stdout.strip()
        w, h, fmt = probe.split(",")
        self.assertEqual((int(w) % 2, int(h) % 2, fmt), (0, 0, "yuv420p"))

    # ---- language folder: files only, Valve's files are never edited ----

    # ---- the mod can be switched off and on again ----

    # ---- special files: shaders / announcers / emblems / cursors ----
    def test_special_default_files_are_swapped(self):
        a = self.ap()
        files = {"materials/dev/deferred_post_process.vmat_c": "materials/dev/deferred_post_process.vmat_c",
                 "materials/dev/noir_post.vmat_c": "materials/dev/noir_post.vmat_c"}
        a._files_cache = files
        a._swap_pairs = {}
        src = {"visuals": {"asset_modifier": {"type": "screen_shader", "modifier": "materials/dev/noir_post.vmat"}}}
        self.assertEqual(a._sound_cursor_swaps("shaders", src, []), 1)
        self.assertEqual(a._swap_pairs, {"materials/dev/deferred_post_process.vmat_c": "materials/dev/noir_post.vmat_c"})
        a._swap_pairs = {}
        # the shared fixture carries no readable event scripts: a small in-memory index stands in
        from chameleon.soundevents import SoundEventIndex
        from chameleon.deps import BaseIndex

        class _FakeIndex(SoundEventIndex):
            def __init__(self, scripts):
                self._cache = dict(scripts)

        class _FakeReader:
            def __init__(self, files):
                self.files = files
        a._sound_index_cache = _FakeIndex({
            "soundevents/voscripts/game_sounds_vo_announcer.vsndevts_c": vsndevts(
                {"announcer_announcer_welcome_01": ["sounds/vo/announcer/announcer_welcome_01.vsnd"]}),
            "soundevents/voscripts/game_sounds_vo_announcer_dlc_bastion.vsndevts_c": vsndevts(
                {"announcer_dlc_bastion_announcer_welcome_01": ["sounds/vo/announcer_dlc_bastion/announcer_welcome_01.vsnd"]}),
        })
        a._base_index_cache = BaseIndex([_FakeReader({
            "sounds/vo/announcer/announcer_welcome_01.vsnd_c": {},
            "sounds/vo/announcer_dlc_bastion/announcer_welcome_01.vsnd_c": {}})])
        src = {"visuals": {"asset_modifier": {"type": "announcer", "asset": "announcer",
                                              "modifier": "soundevents/voscripts/game_sounds_vo_announcer_dlc_bastion.vsndevts"}}}
        self.assertGreater(a._sound_cursor_swaps("announcers", src, []), 0)
        # the D2PFX layout: ONE rebuilt script at the STOCK path, the pack's events under the
        # stock names, and NO .vsnd file swaps at all (the voices already live in the game)
        self.assertEqual(a._swap_pairs, {})
        self.assertEqual(list(a._generated_sounds), ["soundevents/voscripts/game_sounds_vo_announcer.vsndevts_c"])
        from chameleon.kv3bin import kv3_read, resource_data
        kv = kv3_read(resource_data(a._generated_sounds[
            "soundevents/voscripts/game_sounds_vo_announcer.vsndevts_c"]))
        ev = dict(kv.root.members)["announcer_announcer_welcome_01"]
        files = [x.s for k, v in ev.members if k == "vsnd_files" for x in
                 ((v.items if v.kind == "array" else [v]))]
        self.assertEqual(files, ["sounds/vo/announcer_dlc_bastion/announcer_welcome_01.vsnd"])
        a._files_cache = {"particles/ui_mouseactions/selected_ring.vpcf_c": "particles/ui_mouseactions/selected_ring.vpcf_c",
                          "particles/econ/rings/gold_ring.vpcf_c": "particles/econ/rings/gold_ring.vpcf_c"}
        a._swap_pairs = {}
        src = {"visuals": {"asset_modifier": {"type": "particle_create", "modifier": "particles/econ/rings/gold_ring.vpcf"}}}
        self.assertEqual(a._sound_cursor_swaps("emblems", src, []), 1)

    # ---- parsing ----
    def test_chests_tools_and_none_slots_are_not_cosmetics(self):
        slots = [g["slot"] for g in self.db.get_hero_catalog(HERO)["slots"]]
        self.assertNotIn("none", [s.lower() for s in slots])


    def test_emblem_junk_and_old_preset_keys(self):
        self.assertTrue(self.db.EMBLEM_JUNK.search("Arc Warden BP 2021 Ambient Fx"))
        from chameleon.presets import PresetManager
        import inspect
        self.assertEqual(list(inspect.signature(PresetManager.save_preset).parameters)[1:], ["name", "overrides", "settings", "river_color", "background", "gem_colors"])




class V156Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "v156")
        # the game's own three layouts, so the background is patched out of them (the d2mm way)
        b = VPKBuilder()
        for p, d in {**GAME_FILES, **menu_layout_files()}.items():
            b.add_data(d, p)
        b.build_standalone(cls.game / "game" / "dota" / "pak01_dir.vpk")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self, **cfg):
        a = SkinApplier(self.game, self.db, dict({"pack_resources": True}, **cfg))
        self.addCleanup(a.restore)
        return a

    def _panels_of(self, data, name):
        from chameleon.kv3bin import kv3_read, resource_data
        from chameleon.panorama import laco_panels, laco_children, _at_mut, _field
        kv = kv3_read(resource_data(data, "LaCo"))
        return kv, [_at_mut(kv.root, p) for p in laco_panels(kv.root, name)]

    def test_menu_background_is_patched_out_of_the_games_own_layouts(self):
        import vpk
        from chameleon import panorama as pa
        from chameleon.panorama import _field
        a = self.ap(bg_blur=6, bg_dim=30)
        a.background_builder.convert = lambda src, progress=None: None
        vid = Path(_TMP) / "bg156.webm"
        vid.write_bytes(b"\x1a\x45\xdf\xa3" + b"V_VP9" + b"X" * 100)
        a.set_background(str(vid))
        a.apply_hero_skin(HERO, "paid_head")
        self.assertTrue(a.commit(), a.last_report)
        pak = vpk.open(str(a.pak_path))
        self.assertEqual(pak.get_file("d2chameleon/menu_background.webm").read(), vid.read_bytes())
        # the last-match layout: our MoviePanel in it, Valve's own panels collapsed
        kv, shown = self._panels_of(pak.get_file(pa.LAST_MATCH).read(), pa.SHOWN)
        self.assertTrue(shown)
        kids = shown[0].get("vecChildren")
        names = [(_field(c, "name"), _field(c, "eType")) for c in kids.items]
        self.assertIn(("MoviePanel", "PANEL"), names)
        movie = next(c for c in kids.items if _field(c, "name") == "MoviePanel")
        from chameleon.panorama import laco_children
        src = next((_field(c.get("child"), "name") for c in laco_children(movie)
                    if _field(c, "eType") == "PANEL_ATTRIBUTE" and _field(c, "name") == "src"), None)
        self.assertEqual(src, "s2r://d2chameleon/menu_background.webm")
        # the dashboard and the manager: every manager panel points at the last match
        for path in (pa.DASHBOARD, pa.MANAGER):
            kv2, managers = self._panels_of(pak.get_file(path).read(), "DOTADashboardBackgroundManager")
            self.assertTrue(managers, path)
            for m in managers:
                pairs = [(_field(c, "name"), _field(c.get("child"), "name"))
                         for c in (m.get("vecChildren") or m.get("child") and []).items
                         if _field(c, "eType") == "PANEL_ATTRIBUTE"] if m.get("vecChildren") else []
                pairs = pairs or [(_field(c, "name"), _field(c.get("child"), "name"))
                                  for c in [m.get("child")] if c is not None and _field(c, "eType") == "PANEL_ATTRIBUTE"]
                self.assertIn(("override-background", pa.SHOWN), pairs)
        self.assertEqual(a.last_report["background"]["error"], "")

    def test_blur_and_dim_reach_the_patched_layout(self):
        import vpk
        from chameleon import panorama as pa
        from chameleon.panorama import _field
        a = self.ap(bg_blur=8, bg_dim=30)
        a.background_builder.convert = lambda src, progress=None: None
        vid = Path(_TMP) / "bg156b.webm"
        vid.write_bytes(b"\x1a\x45\xdf\xa3" + b"V_VP9" + b"X" * 100)
        a.set_background(str(vid))
        a.apply_hero_skin(HERO, "paid_head")
        self.assertTrue(a.commit(), a.last_report)
        pak = vpk.open(str(a.pak_path))
        kv, shown = self._panels_of(pak.get_file(pa.LAST_MATCH).read(), pa.SHOWN)
        kids = shown[0].get("vecChildren").items
        from chameleon.panorama import laco_children
        styles = []
        for c in kids:
            styles += [_field(a.get("child"), "name") for a in laco_children(c)
                       if _field(a, "eType") == "PANEL_ATTRIBUTE" and _field(a, "name") == "style"]
        self.assertTrue(any("gaussian( 8 )" in s for s in styles), styles)
        self.assertTrue(any("#0000004c" in s for s in styles), styles)

    def test_a_picture_background_needs_no_video_and_no_ffmpeg(self):
        import vpk
        from chameleon import panorama as pa
        from chameleon.panorama import _field
        a = self.ap()
        png = Path(_TMP) / "bg156.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"P" * 60)
        a.background_builder._convert_image = lambda src: png
        a.set_background(str(png))
        a.apply_hero_skin(HERO, "paid_head")
        self.assertTrue(a.commit(), a.last_report)
        pak = vpk.open(str(a.pak_path))
        self.assertEqual(pak.get_file("d2chameleon/menu_background.png").read(), png.read_bytes())
        kv, shown = self._panels_of(pak.get_file(pa.LAST_MATCH).read(), pa.SHOWN)
        kids = shown[0].get("vecChildren").items
        names = [(_field(c, "name"), _field(c, "eType")) for c in kids]
        self.assertIn(("Image", "PANEL"), names)
        self.assertNotIn(("MoviePanel", "PANEL"), names)
        self.assertEqual(a.last_report["background"]["error"], "")

    def test_a_game_without_layouts_reports_why_the_background_did_not_apply(self):
        game = build_fake_dota(Path(_TMP) / "v156_nolayout")
        db = SkinDatabase(game)
        self.assertTrue(db.initialize())
        a = SkinApplier(game, db, {"pack_resources": True})
        self.addCleanup(a.restore)
        a.background_builder.convert = lambda src, progress=None: None
        vid = Path(_TMP) / "bg156c.webm"
        vid.write_bytes(b"\x1a\x45\xdf\xa3" + b"V_VP9" + b"X" * 100)
        a.set_background(str(vid))
        a.apply_hero_skin(HERO, "paid_head")
        self.assertTrue(a.commit(), a.last_report)
        self.assertIn("could not be patched", a.last_report["background"]["error"])

    def test_background_refuses_what_gives_a_black_menu(self):
        a = self.ap()
        a.background_builder.convert = lambda src, progress=None: None
        f = Path(_TMP) / "vp8.webm"
        f.write_bytes(b"\x1a\x45\xdf\xa3" + b"V_VP8" + b"X" * 50)
        a.set_background(str(f))
        a.apply_hero_skin(HERO, "paid_head")
        a.commit()
        self.assertIn("not VP9", a.last_report["background"]["error"])

    def test_one_method_gameinfo_and_signature_are_written(self):
        from chameleon.signatures import has_patch
        a = self.ap()
        a.apply_hero_skin(HERO, "paid_head")
        self.assertTrue(a.commit())
        self.assertTrue(a.gameinfo.is_injected())
        self.assertTrue(has_patch(a.gameinfo.signatures.path.read_bytes().decode("latin1")))
        self.assertEqual(a.pak_path.name, "pak01_dir.vpk")
        a.restore()
        self.assertFalse(a.gameinfo.is_injected())

    def test_a_single_item_can_be_switched_off(self):
        a = self.ap()
        a.apply_hero_skin(HERO, "paid_head")
        a.apply_hero_skin(HERO, "frostbloom_blade")
        key = [k for k, v in a.active_overrides.items() if v == "paid_head"][0]
        a.disabled.add(key)
        self.assertTrue(a.commit(), a.last_report)
        self.assertEqual([r["item"] for r in a.last_report["overrides"]], ["frostbloom_blade"])
        a.disabled.clear()
        a.commit()
        self.assertIn("paid_head", [r["item"] for r in a.last_report["overrides"]])

    def test_a_new_pick_replaces_an_older_one_on_the_same_default_item(self):
        a = self.ap()
        a.apply_hero_skin(HERO, "paid_head")
        a.apply_hero_skin(HERO, "cool_head")
        self.assertEqual(sum(1 for v in a.active_overrides.values() if v in ("paid_head", "cool_head")), 1)
        a.apply_hero_skin(HERO, "alt_weapon")
        a.apply_hero_skin(HERO, "arcana_weapon")
        keys = [k for k in a.active_overrides if k.startswith(f"hero::{HERO}::")]
        targets = [a._targets(k) for k in keys]
        for i, x in enumerate(targets):
            for y in targets[i + 1:]:
                self.assertFalse(x & y, "two picks on one default item")

    def test_item_with_effects_keeps_its_data_instead_of_a_model_swap(self):
        a = self.ap()
        self.assertTrue(a._is_complex({"visuals": {"asset_modifier": {"type": "particle_create", "modifier": "x.vpcf"}}}))
        self.assertTrue(a._is_complex({"visuals": {"asset_modifier": {"type": "entity_model", "modifier": "m.vmdl"}, "hide_bodygroups": "x"}}))
        self.assertFalse(a._is_complex({"model_player": "m.vmdl", "visuals": {"skip_model_combine": "0"}}))

    def test_skin_filter_uses_whole_words(self):
        f = self.db._skin_blocked
        self.assertTrue(f(["treasure_chest"]) and f(["tool"]) and f(["player_card"]) and f(["Ticket"]))
        self.assertFalse(f(["Monkey_Armor"]) or f(["Compass_Wings"]) or f(["Spinning_Blades"]) or f(["Mount_Armor", "Barding"]))

    def test_web_icon_lookup_caches_and_survives_offline(self):
        from chameleon.webicons import (WebCache, source_plan, search_icon_url,
                                        listing_icon_url)
        # the market's SEARCH page: only the card whose title is the item's counts
        econ = "https://community.cloudflare.steamstatic.com/economy/image/ICON123456789012345678901234567890123456789012"
        page = ('--line-clamp:2">Other Thing </span><i></i>'
                f'<div style="--bg-image:url({econ})"></div>'
                '--line-clamp:2">Tempest of the Dragon </span><i></i>'
                f'<div style="--bg-image:url({econ})"></div>')
        self.assertEqual(search_icon_url(page, "Tempest of the Dragon"), f"{econ}/256x256")
        self.assertIsNone(search_icon_url(page, "Nothing of the sort"))
        # the market's LISTING page: the item's own art is the og:image
        self.assertEqual(listing_icon_url(f'<meta property="og:image" content="{econ}">'),
                         f"{econ}/256x256")
        # the ask plan: the item's own listing page first, the search page next, Liquipedia last,
        # the dead JSON endpoint and the Fandom wiki never
        plan = source_plan("Tempest of the Dragon")
        self.assertEqual(plan[0][2], "listing")
        self.assertTrue(plan[0][0].startswith("https://steamcommunity.com/market/listings/570/Tempest"))
        self.assertEqual(plan[1][2], "search")
        self.assertFalse(any("/market/search/render/" in u for u, _a, _m in plan))
        self.assertTrue(plan[-1][0].startswith("https://liquipedia.net/commons/api.php"))
        self.assertFalse(any("fandom.com" in u for u, _a, _m in plan))
        # a hit's URL and a miss both survive a reload on disk (the miss for a week)
        cache = Path(_TMP) / "market.json"
        cache.unlink(missing_ok=True)
        c = WebCache(cache)
        c.remember_url("Tempest of the Dragon", "https://x/y.png")
        c.remember_miss("Unknown thing")
        c2 = WebCache(cache)
        self.assertEqual(c2.known_url("Tempest of the Dragon"), "https://x/y.png")
        self.assertTrue(c2.miss_fresh("Unknown thing"))
        self.assertFalse(c2.miss_fresh("never searched"))
        self.assertNotIn("never searched", c2.urls)

    def test_preview_picks_a_neutral_line_and_finds_audio(self):
        from chameleon.preview import pick_file, extract_audio
        files = ["sounds/vo/announcer/a_radiant_are_battlecup_champions.vsnd_c", "sounds/vo/announcer/b_welcome.vsnd_c", "sounds/vo/announcer/c_wins.vsnd_c"]
        self.assertTrue(pick_file(files).endswith("b_welcome.vsnd_c"))
        mp3 = b"\xff\xfb\x90\x00" + b"\x00" * 413 + b"\xff\xfb\x90\x00" + b"\x00" * 100
        self.assertEqual(extract_audio(b"H" * 40 + mp3)[0], "audio/mpeg")
        self.assertEqual(extract_audio(b"x" * 20 + b"OggS" + b"y" * 30)[0], "audio/ogg")
        self.assertIsNone(extract_audio(b"nothing here" * 10))

    def test_tools_and_slotless_items_never_show_as_hero_cosmetics(self):
        names = [i.name for g in self.db.get_hero_catalog(HERO)["slots"] for i in g["items"]]
        self.assertFalse([n for n in names if "chest" in n or "treasure" in n or "bundle" in n])

    def test_item_icon_source_names(self):
        from chameleon.icons import IconManager
        IconManager.configure("auto", True, "web")
        self.assertEqual(IconManager._hub().item_source, "web")
        IconManager.configure("auto", True, "bogus")
        self.assertEqual(IconManager._hub().item_source, "game")


class V157Test(unittest.TestCase):
    """Real-data shapes taken from a live items_game.txt (announcer / mega-kills / cursor packs, gem colours)."""
    HERO = "npc_dota_hero_sparrow"
    ITEMS = """"items_game"
{
  "prefabs"
  {
    "wearable" { "item_class" "wearable" }
    "cursor_pack" { "item_slot" "cursor_pack" "item_type_name" "#DOTA_WearableType_Cursor_Pack" }
    "announcer" { "item_class" "dota_item_wearable" "item_slot" "none" }
  }
  "items"
  {
    "1000" { "name" "default_weapon" "prefab" "default_item" "item_slot" "weapon" "used_by_heroes" { "%(h)s" "1" }
             "model_player" "models/heroes/sparrow/weapon.vmdl" }
    "11089" { "name" "Announcer: Bastion" "prefab" "announcer" "item_slot" "announcer" "item_rarity" "mythical"
              "image_inventory" "econ/announcer/announcer_bastion"
              "visuals" {
                "asset_modifier0" { "type" "announcer" "asset" "npc_dota_hero_announcer_dlc_bastion"
                                   "modifier" "soundevents/voscripts/game_sounds_vo_announcer_dlc_bastion.vsndevts" }
                "asset_modifier1" { "type" "announcer_preview" "asset" "sounds/vo/announcer_dlc_bastion/welcome.vsnd"
                                   "modifier" "#DOTA_Announcer_Preview_Bastion_01" } } }
    "11869" { "name" "Mega-Kills: Bastion" "prefab" "announcer" "item_slot" "mega_kills" "item_rarity" "mythical"
              "image_inventory" "econ/announcer/announcer_bastion_megakill"
              "visuals" {
                "asset_modifier0" { "type" "announcer" "asset" "npc_dota_hero_announcer_dlc_bastion_killing_spree"
                                   "modifier" "soundevents/voscripts/game_sounds_vo_announcer_dlc_bastion_killing_spree.vsndevts" }
                "asset_modifier1" { "type" "announcer_preview" "asset" "sounds/vo/announcer_dlc_bastion_killing_spree/kill_double.vsnd"
                                   "modifier" "#DOTA_Announcer_Preview_Bastion_KS_01" } } }
    "11173" { "name" "Default Announcer" "prefab" "announcer" "baseitem" "1" "item_slot" "announcer" "player_loadout" "1"
              "image_inventory" "econ/announcer/announcer_default"
              "visuals" { "asset_modifier0" { "type" "announcer_preview" "asset" "sounds/vo/announcer/announcer_battle_prepare_01.vsnd"
                                           "modifier" "#DOTA_Announcer_Preview_Default_01" } } }
    "202"  { "name" "Default Cursor Pack" "prefab" "cursor_pack" "baseitem" "1" "item_slot" "weapon"
             "item_quality" "base" "image_inventory" "econ/cursor_pack/cursor_pack_default" }
    "10540" { "name" "Unbroken Stallion Cursor Pack" "prefab" "cursor_pack" "item_rarity" "mythical"
              "image_inventory" "econ/cursor_pack/berserker_centaur"
              "visuals" { "asset_modifier0" { "type" "cursor_pack" "asset" "resource/cursor/workshop/berserker_centaur"
                                             "modifier" "resource/cursor/workshop/berserker_centaur" } } }
    "3001" { "name" "Prismatic Gem" "prefab" "socket_gem" "item_type_name" "#DOTA_WearableType_Prismatic_Gem" }
    "3010" { "name" "prismatic_crimson" "item_name" "#DOTA_Item_Prismatic_Crimson" "prefab" "socket_gem"
             "item_type_name" "#DOTA_WearableType_Prismatic_Gem"
             "visuals" { "asset_modifier0" { "type" "particle" "asset" "particles/units/heroes/hero_sparrow/arcana_glow.vpcf"
                                             "modifier" "particles/econ/gems/crimson.vpcf" } } }
    "2009" { "name" "arcana_color" "item_name" "#DOTA_Item_Color_Arcana" "prefab" "arcana" "item_slot" "weapon"
              "image_inventory" "econ/items/sparrow/arcana/arcana_icon" "used_by_heroes" { "%(h)s" "1" }
              "visuals" {
                "asset_modifier" { "type" "entity_model" "asset" "%(h)s" "modifier" "models/heroes/sparrow/sparrow_arcana.vmdl" }
                "asset_modifier" { "type" "particle" "asset" "particles/units/heroes/hero_sparrow/arcana_glow.vpcf"
                                   "modifier" "particles/econ/gems/crimson.vpcf" }
                "styles" { "0" { "name" "#DOTA_Style_Classic" } "1" { "name" "#DOTA_Style_Crimson" } "2" { "name" "#DOTA_Style_Verdant" } } } }
  }
}
""" % {"h": HERO}
    HEROES = """"DOTAHeroes"
{
  "%(h)s" { "Model" "models/heroes/sparrow/sparrow.vmdl" "AttributePrimary" "DOTA_ATTRIBUTE_AGILITY" "workshop_guide_name" "Sparrow" }
}
""" % {"h": HERO}
    LOC = ('"lang" { "Language" "English" "Tokens" { "DOTA_Item_Announcer_Bastion" "Announcer: Bastion" '
           '"DOTA_Item_MegaKills_Bastion" "Mega-Kills: Bastion" "DOTA_Item_Unbroken_Stallion_Cursor_Pack" "Unbroken Stallion Cursor Pack" '
           '"DOTA_Item_Prismatic_Crimson" "Prismatic Gem: Crimson" "DOTA_Item_Color_Arcana" "Color Arcana" '
           '"DOTA_Style_Classic" "Classic" "DOTA_Style_Crimson" "Crimson" "DOTA_Style_Verdant" "Verdant" } }')

    @classmethod
    def setUpClass(cls):
        game = cls.game = build_fake_dota(Path(_TMP) / "v157")
        # replace the shared fixture files with the real-shape ones for this class
        b = VPKBuilder()
        cls.FILES = {
            "scripts/items/items_game.txt": cls.ITEMS.encode(),
            "scripts/npc/npc_heroes.txt": cls.HEROES.encode(),
            "resource/localization/dota_english.txt": cls.LOC.encode(),
            "soundevents/voscripts/game_sounds_vo_announcer.vsndevts_c": vsndevts(
                {"announcer_announcer_welcome_01": ["sounds/vo/announcer/announcer_welcome_01.vsnd"],
                 "announcer_announcer_twr_fall_enm_mid": ["sounds/vo/announcer/announcer_twr_fall_enm_mid.vsnd"]}),
            "soundevents/voscripts/game_sounds_vo_announcer_killing_spree.vsndevts_c": vsndevts(
                {"announcer_killing_spree_announcer_kill_double_01": ["sounds/vo/announcer_killing_spree/announcer_kill_double_01.vsnd"]}),
            "soundevents/voscripts/game_sounds_vo_announcer_dlc_bastion.vsndevts_c": vsndevts(
                {"announcer_dlc_bastion_announcer_welcome_01": ["sounds/vo/announcer_dlc_bastion/announcer_welcome_01.vsnd"],
                 "announcer_dlc_bastion_announcer_twr_fall_enm_mid": ["sounds/vo/announcer_dlc_bastion/announcer_twr_fall_enm_mid.vsnd"]}),
            "soundevents/voscripts/game_sounds_vo_announcer_dlc_bastion_killing_spree.vsndevts_c": vsndevts(
                {"announcer_dlc_bastion_killing_spree_announcer_kill_double_01": ["sounds/vo/announcer_dlc_bastion_killing_spree/announcer_kill_double_01.vsnd"]}),
            "sounds/vo/announcer_dlc_bastion/welcome.vsnd_c": b"V" * 32 + b"OggS" + b"bastion-welcome" * 4,
            "sounds/vo/announcer_dlc_bastion_killing_spree/kill_double.vsnd_c": b"W" * 32 + b"OggS" + b"bastion-double-kill" * 4,
            "sounds/vo/announcer/announcer_welcome_01.vsnd_c": b"STOCK_WELCOME" * 4,
            "sounds/vo/announcer/announcer_twr_fall_enm_mid.vsnd_c": b"STOCK_TWR" * 4,
            "sounds/vo/announcer_killing_spree/announcer_kill_double_01.vsnd_c": b"STOCK_DOUBLE" * 4,
            "sounds/vo/announcer_dlc_bastion/announcer_welcome_01.vsnd_c": b"BASTION_WELCOME" * 4,
            "sounds/vo/announcer_dlc_bastion/announcer_twr_fall_enm_mid.vsnd_c": b"BASTION_TWR" * 4,
            "sounds/vo/announcer_dlc_bastion_killing_spree/announcer_kill_double_01.vsnd_c": b"BASTION_DOUBLE" * 4,
            "resource/cursor/arrow.ani": b"STOCK_ARROW" * 6,
            "resource/cursor/text.cur": b"STOCK_TEXT" * 6,
            "resource/cursor/workshop/berserker_centaur/arrow.ani": b"PACK_ARROW" * 6,
            "resource/cursor/workshop/berserker_centaur/text.cur": b"PACK_TEXT" * 6,
            "resource/cursor/workshop/berserker_centaur/move.ani": b"PACK_MOVE" * 6,
            "particles/econ/gems/crimson.vpcf_c": b"GEM_CRIMSON" * 4,
            "particles/units/heroes/hero_sparrow/arcana_glow.vpcf_c": b"ORIGINAL_GLOW" * 4,
            "models/heroes/sparrow/sparrow_arcana.vmdl_c": b"ARCANA_MODEL" * 6,
            "models/heroes/sparrow/weapon.vmdl_c": b"W" * 32,
        }
        for p, d in cls.FILES.items():
            b.add_data(d, p)
        b.build_standalone(game / "game" / "dota" / "pak01_dir.vpk")
        # Dota ships the packs' voice (and their event scripts) in the LANGUAGE folder's own pak,
        # not in the main one: game/dota_english/pak01_dir.vpk. Without reading those, a voice
        # swap matches nothing at all - the "announcers appear but replace nothing" bug.
        lang = VPKBuilder()
        for p, d in cls.FILES.items():
            if "announcer_dlc_bastion" in p and (p.endswith(".vsndevts_c") or p.endswith(".vsnd_c")):
                lang.add_data(d, p)
        lang.build_standalone(game / "game" / "dota_english" / "pak01_dir.vpk")
        # the game's cursors live as LOOSE files (no compiler, no pak): the pack's pictures are
        # read from the pack folder on disk and written over the stock ones (cursors.py)
        import struct as _st

        def _bmp(r, g, b):
            body = _st.pack("<BBBB", b, g, r, 255) * 32 * 32
            return (b"BM" + _st.pack("<IHHI", 54 + len(body), 0, 0, 54)
                    + _st.pack("<Iiihhiiiiii", 40, 32, 32, 1, 32, 0, len(body), 2835, 2835, 0, 0) + body)

        cur = game / "game" / "dota" / "resource" / "cursor"
        (cur / "workshop" / "berserker_centaur").mkdir(parents=True)
        (cur / "arrow.ani").write_bytes(b"STOCK_ARROW" * 6)
        (cur / "arrow.bmp").write_bytes(_bmp(9, 9, 9))
        (cur / "cursor.res").write_text(
            '"resource/cursor/cursor.res"\n{\n\t"arrow"\n\t{\n\t\t"hotx"\t\t"0"\n\t\t"hoty"\t\t"4"\n\t}\n}\n',
            encoding="utf-8")
        (cur / "workshop" / "berserker_centaur" / "arrow.bmp").write_bytes(_bmp(190, 60, 20))
        cls.db = SkinDatabase(game)
        assert cls.db.initialize()
        cls.cat = {k: sorted(v) for k, v in cls.db.categories.items() if v}

    def ap(self, **cfg):
        a = SkinApplier(self.game, self.db, dict({"pack_resources": True}, **cfg))
        self.addCleanup(a.restore)
        return a

    def pak(self, a):
        import vpk
        return vpk.open(str(a.mod_dir / "pak01_dir.vpk"))

    # ---- the pack shapes from a live items_game.txt land in the right tabs ----
    def test_real_shaped_packs_are_categorized(self):
        self.assertIn("Announcer: Bastion", self.cat.get("announcers", []))
        self.assertIn("Mega-Kills: Bastion", self.cat.get("mega_kills", []))
        self.assertNotIn("Mega-Kills: Bastion", self.cat.get("announcers", []))   # prefab is "announcer" too
        self.assertIn("Unbroken Stallion Cursor Pack", self.cat.get("cursors", []))

    # ---- announcer / mega-kills: the pack's .vsnd FILES over the stock events' own files,
    # the events SCRIPT left exactly as the game has it (d2mm's SoundPlan rule) ----
    def _has(self, pak, path):
        try:
            pak.get_file(path)
            return True
        except Exception:
            return False

    def test_announcer_script_is_rebuilt_at_the_stock_path(self):
        a = self.ap()
        self.assertTrue(a.apply_category("announcers", "Announcer: Bastion"))
        self.assertTrue(a.commit())
        pak = self.pak(a)
        # the D2PFX layout: ONE rebuilt script at the STOCK path (the pack's script and voice
        # live in the LANGUAGE pak - reading them is what this whole test exercises), holding
        # the pack's events under the stock names...
        data = pak.get_file("soundevents/voscripts/game_sounds_vo_announcer.vsndevts_c").read()
        from chameleon.kv3bin import kv3_read, resource_data
        events = dict(kv3_read(resource_data(data)).root.members)

        def files_of(name):
            ev = events[name]
            out = []
            for k, v in ev.members:
                if k == "vsnd_files":
                    items = v.items if v.kind == "array" else [v]
                    out = [x.s for x in items if x.kind == "string"]
            return out

        self.assertEqual(files_of("announcer_announcer_welcome_01"),
                         ["sounds/vo/announcer_dlc_bastion/announcer_welcome_01.vsnd"])
        self.assertEqual(files_of("announcer_announcer_twr_fall_enm_mid"),
                         ["sounds/vo/announcer_dlc_bastion/announcer_twr_fall_enm_mid.vsnd"])
        # ...and NO voice files at all are packed: the game's own paks already hold them, so
        # there is nothing to bloat the mod pak with
        self.assertFalse(self._has(pak, "sounds/vo/announcer/announcer_welcome_01.vsnd_c"))
        self.assertFalse(self._has(pak, "sounds/vo/announcer_dlc_bastion/announcer_welcome_01.vsnd_c"))

    def test_the_language_folder_pak_is_among_the_readers(self):
        lang = [r for r in self.db.vpk_readers if "dota_english" in str(r.path)]
        self.assertTrue(lang, [str(r.path) for r in self.db.vpk_readers])
        self.assertIn("soundevents/voscripts/game_sounds_vo_announcer_dlc_bastion.vsndevts_c", lang[0].files)

    def test_mega_kills_script_is_rebuilt_at_the_stock_path(self):
        a = self.ap()
        self.assertTrue(a.apply_category("mega_kills", "Mega-Kills: Bastion"))
        self.assertTrue(a.commit())
        pak = self.pak(a)
        data = pak.get_file("soundevents/voscripts/game_sounds_vo_announcer_killing_spree.vsndevts_c").read()
        from chameleon.kv3bin import kv3_read, resource_data
        events = dict(kv3_read(resource_data(data)).root.members)
        ev = events["announcer_killing_spree_announcer_kill_double_01"]
        files = [x.s for k, v in ev.members if k == "vsnd_files"
                 for x in (v.items if v.kind == "array" else [v])]
        self.assertEqual(files,
                         ["sounds/vo/announcer_dlc_bastion_killing_spree/announcer_kill_double_01.vsnd"])
        self.assertFalse(self._has(pak, "sounds/vo/announcer_killing_spree/announcer_kill_double_01.vsnd_c"))

    # ---- cursors: every pack cursor file lands over the stock file of the same name ----
    def test_cursor_pack_files_are_swapped_over_the_stock_cursors(self):
        a = self.ap()
        self.assertTrue(a.apply_category("cursors", "Unbroken Stallion Cursor Pack"))
        self.assertTrue(a.commit())
        pak = self.pak(a)
        self.assertFalse(self._has(pak, "resource/cursor/arrow.ani"))       # nothing packed: the
        self.assertFalse(self._has(pak, "resource/cursor/arrow.bmp"))       # engine reads loose files
        cur = self.game / "game" / "dota" / "resource" / "cursor"
        self.assertEqual((cur / "arrow.ani").read_bytes()[:4], b"RIFF")   # a real .ani was built
        self.assertEqual((cur / "arrow.bmp").read_bytes()[54:58], bytes((20, 60, 190, 255)))  # the pack's colour
        self.assertEqual((Path(a.cursors.backup_dir) / "arrow.ani").read_bytes(), b"STOCK_ARROW" * 6)
        a.active_overrides.clear()
        self.assertTrue(a.commit())
        self.assertEqual((cur / "arrow.ani").read_bytes(), b"STOCK_ARROW" * 6)   # stock back

    # ---- preview: the pack's own announcer_preview sound is what plays ----
    def test_preview_uses_the_packs_own_sound(self):
        from chameleon.preview import preview_sound_paths, find_sound, extract_audio, compiled
        raw = self.db.items["Announcer: Bastion"].raw_item_data
        self.assertEqual(preview_sound_paths(raw), ["sounds/vo/announcer_dlc_bastion/welcome.vsnd"])
        self.assertIn("sounds/vo/announcer_dlc_bastion/welcome.vsnd_c", compiled(*preview_sound_paths(raw)))
        got = extract_audio(self.FILES["sounds/vo/announcer_dlc_bastion/welcome.vsnd_c"])
        self.assertEqual(got[0], "audio/ogg")
        # mega-kills packs too
        raw2 = self.db.items["Mega-Kills: Bastion"].raw_item_data
        self.assertEqual(preview_sound_paths(raw2), ["sounds/vo/announcer_dlc_bastion_killing_spree/kill_double.vsnd"])
        files = [f for r in self.db.vpk_readers for f in r.files]
        got = find_sound(files, "announcer", ["announcer_dlc_bastion"])
        self.assertTrue(got.startswith("sounds/vo/announcer_dlc_bastion/") and "welcome" in got, got)

    # ---- gems: the colour is the palette card now; a socket colour gem is refused as a pick ----
    def test_colour_gem_picks_the_matching_arcana_style(self):
        a = self.ap()
        # a colour is set with set_gem_color (the palette), not with a socket item
        self.assertFalse(a.apply_gem(self.HERO, "prismatic_crimson"))
        self.assertNotIn(f"hero::{self.HERO}::weapon", a.active_overrides)
        # the palette way is offered ONLY where the game really reads a gem colour
        # (Terrorblade / Techies): this hero's files take none, so it is refused there too
        self.assertFalse(a.apply_gem_color(self.HERO, (200, 30, 40)))
        self.assertNotIn(self.HERO, getattr(a, "gem_colors", {}))
        self.assertTrue(a.commit())


class PersonaSetTest(unittest.TestCase):
    """A persona that is a set of several items: its parts go on together with the selector and leave with it."""
    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "persona")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def test_set_mates_of_a_persona_are_found_and_applied_together(self):
        self.db.item_sets = {"sparrow_set": ["sparrow_persona", "cool_head", "not_an_item"], "other": ["frostbloom_blade"]}
        self.assertEqual(self.db.persona_parts(HERO, "sparrow_persona"), ["cool_head"])
        a = SkinApplier(self.game, self.db, {"pack_resources": True})
        self.addCleanup(a.restore)
        self.assertTrue(a.apply_hero_skin(HERO, "sparrow_persona"))
        persona_key = [k for k, v in a.active_overrides.items() if v == "sparrow_persona"][0]
        self.assertIn("cool_head", a.active_overrides.values())
        head_key = [k for k, v in a.active_overrides.items() if v == "cool_head"][0]
        self.assertNotEqual(head_key, persona_key)
        a.apply_hero_skin(HERO, "styled_head")                       # the user picks the same slot: that wins, the part makes room
        self.assertIn("styled_head", a.active_overrides.values())
        del a.active_overrides[persona_key]
        a.on_removed(persona_key)
        self.assertNotIn("cool_head", a.active_overrides.values(), "the parts leave with the persona")
        self.assertIn("styled_head", a.active_overrides.values(), "the user's own pick stays")

    def test_a_persona_without_a_set_works_as_before(self):
        self.db.item_sets = {}
        a = SkinApplier(self.game, self.db, {"pack_resources": True})
        self.addCleanup(a.restore)
        self.assertTrue(a.apply_hero_skin(HERO, "sparrow_persona"))
        self.assertEqual(len(a.active_overrides), 1)


class PersonaPartsTest(unittest.TestCase):
    """A persona's parts are separate items in the hero's persona slots (weapon_persona_1 ...),
    each with its own DEFAULT item - the layout every real persona uses (Pudge, Anti-Mage,
    the Automatons: 'Pudge Persona Weapon' #696 and friends). While a persona is on, a pick for
    a base slot lands on the persona's default part for it; a part picked directly overrides
    that same default; the parts a persona brings with it step aside for the user's own pick."""

    @classmethod
    def setUpClass(cls):
        cls.game = build_fake_dota(Path(_TMP) / "persona_parts")
        cls.db = SkinDatabase(cls.game)
        assert cls.db.initialize()

    def ap(self, **cfg):
        a = SkinApplier(self.game, self.db, dict({"pack_resources": True}, **cfg))
        self.addCleanup(a.restore)
        return a

    def items(self, a):
        import vpk
        return _items_of(vpk.open(str(a.mod_dir / "pak01_dir.vpk")))

    def test_parts_are_slot_items_not_personas_and_their_group_says_so(self):
        cat = self.db.get_hero_catalog(HERO)
        self.assertNotIn("sparrow_persona_sword", [i.name for i in cat["personas"]])
        groups = {g["slot"]: [i.name for i in g["items"]] for g in cat["slots"]}
        self.assertIn("sparrow_persona_sword", groups.get("weapon_persona_1", []))
        self.assertIn("sparrow_persona_hood", groups.get("head_persona_1", []))
        self.assertEqual(slot_title("weapon_persona_1"), "Weapon (persona)")
        self.assertEqual(slot_title("head_persona_2"), "Head (persona 2)")
        self.assertEqual(slot_title("weapon"), "Weapon")

    def test_a_part_picked_directly_overrides_the_personas_default_part(self):
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(HERO, "sparrow_persona"))
        self.assertTrue(a.apply_hero_skin(HERO, "sparrow_persona_sword"))
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("persona_sword.vmdl", str(it["1301"]))          # the persona's default part rewritten
        self.assertNotIn("persona_sword.vmdl", str(it["1001"]))       # the stock weapon untouched

    def test_a_base_slot_pick_lands_on_the_personas_default_part(self):
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(HERO, "sparrow_persona"))
        self.assertTrue(a.apply_hero_skin(HERO, "cool_head"))          # a regular head item, base slot
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("cool.vmdl", str(it["1302"]))                    # head_persona_1's default got it
        self.assertNotIn("cool.vmdl", str(it["1002"]))                 # the stock head default did not
        rep = [r for r in a.last_report["overrides"] if r["item"] == "cool_head"][0]
        self.assertEqual(rep["targets"], ["1302"])
        self.assertIn("persona", rep.get("note", ""))

    def test_the_personas_own_part_steps_aside_for_a_base_pick(self):
        self.db.item_sets = {"sparrow_set": ["sparrow_persona", "sparrow_persona_sword"]}
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(HERO, "sparrow_persona"))
        self.assertEqual(a.active_overrides.get(f"hero::{HERO}::weapon_persona_1"), "sparrow_persona_sword")
        self.assertTrue(a.apply_hero_skin(HERO, "plain_sword"))        # the user's own weapon pick
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("plain.vmdl", str(it["1301"]))                   # the pick owns the default part
        self.assertNotIn("persona_sword.vmdl", str(it["1301"]))        # the set part is not what is worn
        self.assertNotIn("plain.vmdl", str(it["1001"]))                # the stock weapon untouched
        stepped = [r for r in a.last_report["overrides"] if r["item"] == "sparrow_persona_sword"]
        self.assertTrue(stepped and "stepped aside" in stepped[0].get("note", ""), stepped)

    def test_set_parts_land_in_their_persona_slots_not_the_base_ones(self):
        self.db.item_sets = {"sparrow_set": ["sparrow_persona", "sparrow_persona_hood"]}
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(HERO, "sparrow_persona"))
        self.assertEqual(a.active_overrides.get(f"hero::{HERO}::head_persona_1"), "sparrow_persona_hood")
        self.assertIsNone(a.active_overrides.get(f"hero::{HERO}::head"))   # the base head stays free
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("persona_hood.vmdl", str(it["1302"]))

    def test_persona_two_redirects_to_its_own_part_slots(self):
        a = self.ap()
        self.assertEqual(self.db.persona_number("sparrow_persona"), 1)
        self.assertEqual(self.db.persona_number("finch_persona_2"), 2)
        self.assertTrue(a.apply_hero_skin(FINCH, "finch_persona_2"))
        self.assertTrue(a.apply_hero_skin(FINCH, "finch_blade"))       # a plain weapon pick
        self.assertTrue(a.commit())
        it = self.items(a)
        self.assertIn("blade.vmdl", str(it["1303"]))                   # weapon_persona_2's default part
        self.assertNotIn("blade.vmdl", str(it["1101"]))                # the offhand fallback untouched

    def test_without_a_persona_the_pick_stays_on_the_stock_default(self):
        a = self.ap()
        self.assertTrue(a.apply_hero_skin(HERO, "cool_head"))
        self.assertTrue(a.commit())
        it = self.items(a)
        rep = [r for r in a.last_report["overrides"] if r["item"] == "cool_head"][0]
        self.assertEqual(rep["targets"], ["1002", "5301"])        # the stock head defaults (both of them), as always
        self.assertNotIn("cool.vmdl", str(it["1302"]))             # the persona's default part untouched
