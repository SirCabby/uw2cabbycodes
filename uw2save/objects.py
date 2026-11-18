"""Object-id classification helpers and fixed UW2 tables."""

RUNE_NAMES = [
    "An", "Bet", "Corp", "Des", "Ex", "Flam", "Grav", "Hur", "In", "Jux", "Kal", "Lor",
    "Mani", "Nox", "Ort", "Por", "Quas", "Rel", "Sanct", "Tym", "Uus", "Vas", "Wis", "Ylem",
]
RUNE_MEANINGS = [
    "Negate", "Small", "Death", "Down", "Freedom", "Flame", "Field", "Wind", "Create",
    "Danger", "Summon", "Light", "Life", "Poison", "Magic", "Move", "Illusion", "Change",
    "Protect", "Time", "Raise", "Great", "Know", "Matter",
]
RUNE_NONE = 24                  # "no rune" value in the rune shelf
RUNE_STONE_FIRST = 0xE8         # item id of the "An" rune stone

SKILL_NAMES = [
    "Attack", "Defense", "Unarmed", "Sword", "Axe", "Mace", "Missile", "Mana", "Lore",
    "Casting", "Traps", "Search", "Track", "Sneak", "Repair", "Charm", "Picklock",
    "Acrobat", "Appraise", "Swimming",
]

CLASS_NAMES = ["Fighter", "Mage", "Bard", "Tinker", "Druid", "Paladin", "Ranger", "Shepherd"]

WORLD_NAMES = [
    "Britannia", "Prison Tower", "Killorn Keep", "Ice Caverns", "Talorus",
    "Scintillus Academy", "Tomb of Praecor Loth", "Pits of Carnage", "Ethereal Void",
    "World 9",
]

# Experience (in tenths of a point) needed to reach each level: index = level.
# From the game's level-up table {0,1,2,3,4,6,8,12,16,24,32,48,64,96,128,192} * 500.
_LEVEL_UNITS = [0, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192]
LEVEL_XP = [0, 0] + [u * 500 for u in _LEVEL_UNITS[1:]]
MAX_LEVEL = 16
EXP_CAP = 0x7FFF0               # the game clamps experience to this (tenths)
SKILL_POINT_EXP = 1500          # one skill point per 150.0 experience in UW2


def level_for_exp(exp_tenths: int) -> int:
    level = 1
    for lvl in range(2, MAX_LEVEL + 1):
        if exp_tenths >= LEVEL_XP[lvl]:
            level = lvl
    return level


def world_of_level(dungeon_level: int) -> tuple[int, int]:
    """(world index, level within world, 1-based) for a 1-based dungeon level."""
    if dungeon_level <= 0:
        return -1, 0
    return (dungeon_level - 1) // 8, (dungeon_level - 1) % 8 + 1


def describe_level(dungeon_level: int) -> str:
    world, sub = world_of_level(dungeon_level)
    if world < 0:
        return "Unknown"
    name = WORLD_NAMES[world] if world < len(WORLD_NAMES) else f"World {world}"
    return f"{name}, level {sub}"


# --- object classes ---------------------------------------------------------

def major_class(item_id: int) -> int:
    return (item_id >> 6) & 7


def minor_class(item_id: int) -> int:
    return (item_id >> 4) & 3


def is_weapon(item_id: int) -> bool:
    return item_id < 0x20


def is_armour(item_id: int) -> bool:
    return 0x20 <= item_id < 0x40


def is_container(item_id: int) -> bool:
    return 0x80 <= item_id <= 0x8F


def is_wand(item_id: int) -> bool:
    return 0x98 <= item_id <= 0x9F


def is_spell_object(item_id: int) -> bool:
    return item_id == 0x120


def is_npc(item_id: int) -> bool:
    return 0x40 <= item_id <= 0x7F


def is_light(item_id: int) -> bool:
    return 0x90 <= item_id <= 0x97


def is_key(item_id: int) -> bool:
    return 0x100 <= item_id <= 0x10E


def is_trap_or_trigger(item_id: int) -> bool:
    return 0x180 <= item_id <= 0x1BF


def uses_spell_enchant_encoding(item_id: int, flag2: bool) -> bool:
    """True when the special property is encoded with the 6-bit spell layout."""
    return flag2


# --- paperdoll slots ----------------------------------------------------------

SLOT_NAMES = [
    "Helm", "Chest", "Gloves", "Leggings", "Boots",
    "Right shoulder", "Left shoulder", "Right hand", "Left hand",
    "Right ring", "Left ring",
    "Pack 1", "Pack 2", "Pack 3", "Pack 4", "Pack 5", "Pack 6", "Pack 7", "Pack 8",
]
SLOT_HELM, SLOT_CHEST, SLOT_GLOVES, SLOT_LEGS, SLOT_BOOTS = range(5)
SLOT_RSHOULDER, SLOT_LSHOULDER, SLOT_RHAND, SLOT_LHAND = range(5, 9)
SLOT_RRING, SLOT_LRING = 9, 10
FIRST_PACK_SLOT = 11
NUM_SLOTS = 19

# armour "paperdoll position" from OBJECTS.DAT -> slot it may be worn in
ARMOUR_CATEGORY_SLOTS = {1: (SLOT_CHEST,), 3: (SLOT_LEGS,), 4: (SLOT_GLOVES,), 5: (SLOT_BOOTS,),
                         8: (SLOT_HELM,), 9: (SLOT_RRING, SLOT_LRING)}
RESTRICTED_SLOTS = {SLOT_HELM: 8, SLOT_CHEST: 1, SLOT_GLOVES: 4, SLOT_LEGS: 3, SLOT_BOOTS: 5,
                    SLOT_RRING: 9, SLOT_LRING: 9}
