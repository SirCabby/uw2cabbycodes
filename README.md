# uw2cabbycodes – Ultima Underworld II Save Editor

A modern, cross-platform (Linux and Windows) save-game editor for
*Ultima Underworld II: Labyrinth of Worlds*. It does everything the 1993 DOS
save editors did (see [the original DOS tools](#the-original-dos-tools)), and a
lot more, without needing DOSBox.

* **Character** – name, class, gender, handedness, portrait, difficulty;
  strength/dexterity/intelligence; vitality, mana and their maximums; food,
  fatigue, poison, intoxication; level, experience and skill points. Shows when
  max vitality / mana / carry weight disagree with the game's own formulas and
  fixes them in one click.
* **Skills** – all 20, with sliders.
* **Runes** – the 24 runes in the bag (shown with the game's own rune-stone
  art) and the three runes on the casting shelf.
* **Inventory** – paperdoll and backpack with the real item icons, every
  container opened up as a tree. Add, duplicate, delete and move items, change
  an item's type, quality, stack size, owner / key number, enchantment (picked
  by name from the game's spell list), a wand's spell and charges, and whether
  it has been identified. *Repair all* and *Identify everything* in one click.
* **Carry weight stays correct.** The game keeps a running total of what you
  carry; editing items behind its back (as the old item editor did) breaks
  that total. This editor updates it with every change, and can reset a total
  that has drifted during a long game.
* **Quests & plot** – worlds reachable through the blackrock gem / visited,
  the 128 quest flags, quest values, plot timers and game variables, plus a
  read-only view of the decrypted data with your changes highlighted.
* **Save descriptions** can be edited, and every slot is listed with its
  character, level and location.

## Running it

### Linux

Needs Python 3.9+ and Qt for Python: `sudo pacman -S pyside6` (Arch/CachyOS),
`sudo apt install python3-pyside6.qtwidgets` (Debian/Ubuntu) or
`pip install PySide6`. PyQt6 works too.

```sh
python3 uw2editor.py "/path/to/folder with SAVE1..SAVE4"
```

With GOG (Heroic or Galaxy) the save folder is the game's
`cloud_saves/UNDEROM2`. Without an argument the editor reopens the last folder,
or looks next to itself and in the usual install places.

### Windows

Install Python 3.9+ from [python.org](https://www.python.org/downloads/)
(tick *Add python.exe to PATH*) and double-click **`UW2 Save Editor.bat`**.
The first run installs PySide6 for you.

To get a single `.exe` that runs without Python, run
`tools\build_windows_exe.bat` once on a Windows machine; it produces
`dist\UW2SaveEditor.exe` (PyInstaller).

### Installing a ready-to-run copy

```sh
cp config.mk.example config.mk     # then set SAVES, GAME and INSTALL_DIR in it
make install
```

`make install` copies the editor to `INSTALL_DIR` (by default a
`uw2-save-editor` folder inside your save folder, where it finds the saves and
the game files by itself) and verifies every copied file. Run the installed copy
with `python3 uw2editor.py` or `UW2 Save Editor.bat` from that folder.

### Game files

Item names, weights and icons are read from your own copy of the game. The
editor finds them by itself – including straight out of GOG's CD image
(`game.gog`) – or you can point it at the install folder or CD image with
*Locate game files…*.

As a fallback for when the game files cannot be found, `make builtin` extracts
a table of item names and weights from `GAME` into `uw2save/builtin_data.py`
(`make install` does this too). That file is generated from the game, so it is
not kept in git. Without either, items are shown by number.

## Safety

* Edit while the game is closed or at its main menu, then load the slot.
  (The game copies a save into `SAVE0` while you play; the editor never touches
  `SAVE0`.)
* Before every save the previous `PLAYER.DAT` and `DESC` are copied to
  `uw2editor-backups/SAVEn/<date-time>/` next to the save folders (the newest
  25 are kept). *File → Backups…* restores one.
* Files are written atomically, re-read and verified before they replace the
  original. A save you open and save without changes is byte-for-byte
  identical.
* If the game writes to a slot after you opened it in the editor, you are
  warned before anything is overwritten.
* Values outside the game's normal range (e.g. skills above 30) are allowed but
  highlighted.

Note: with GOG/Heroic cloud saves enabled, everything in `cloud_saves` –
including an editor installed there and the backups folder – is synchronised
as well.

## Command line

```sh
python3 -m uw2save list SAVES_FOLDER                # list the slots
python3 -m uw2save show SAVES_FOLDER/SAVE1          # character + inventory
python3 -m uw2save set SAVES_FOLDER/SAVE1 str=30 skill_sword=30 runes=all
python3 -m uw2save check SAVES_FOLDER               # verify every save round-trips
python3 -m uw2save fields                           # names usable with "set"
```

## Development

| Path | |
| --- | --- |
| `uw2save/` | the save-format library: cipher, `PLAYER.DAT` fields, inventory tree, game data (STRINGS.PAK, COMOBJ/OBJECTS.DAT, OBJECTS.GR icons, ISO 9660 reader), save slots and backups; no dependencies |
| `uw2gui/` | the Qt user interface (PySide6, or PyQt6) |
| `tests/` | unit tests and headless GUI tests |
| `tools/` | `gen_builtin.py`, `install.py`, `build_windows_exe.bat` |

```sh
make run      # start the editor on SAVES
make test     # unit + headless GUI tests
make check    # verify every save in SAVES reads and re-encodes identically
UW2EDITOR_QT=pyqt6 make test      # run against PyQt6 instead of PySide6
```

The tests read real saves from `SAVES` (read-only) and the game data from
`GAME`; the GUI tests work on a temporary copy of the 1993 "super character"
save in `uw2super.exe` when that archive is in `SAVES`. Tests whose files are
missing are skipped.

## The original DOS tools

These are not part of this repo; they are what this editor replaces.

| File | What it actually is |
| --- | --- |
| `uw2ed11/UW2EDIT.EXE` | Robin Wöhler's character editor 1.1 (Feb 1993), a Turbo Pascal program packed with LZEXE. The first to break the `PLAYER.DAT` cipher. It decrypts only the first 80-byte block and edits strength/dexterity/intelligence, vitality and mana, the 20 skills and the runes, ±1/±10 at a time, 0–255. |
| `uw2itemedit/editor.exe` | Dewi Morgan's inventory editor (1993, source included). Works on the unencrypted inventory records. It has real bugs: quality and quantity edits write to the wrong bytes for every item except the first one on a page (`i[dch+3]` instead of `i[dch*8+page*26*8+3]`), so they corrupt the first item; "quality" is shown as quality × 4 plus two bits of the position field; changing an item's type copies its flag bits (enchanted, stack, …) from the wrong record; and it never updates the carried weight (the "negative weight" problem its readme warns about). |
| `uw2super.exe` | Not an editor: a PKZIP self-extracting archive (April 1993) of a ready-made level 15 Paladin save ("David", description "Nystul"). Unzip it into a `SAVEn` folder to play it. |

## File format notes

`PLAYER.DAT` = 1 key byte + 0x37D encrypted bytes + plaintext inventory.

* The key byte is always `0xAA ^ first letter of the name`; the editor re-keys
  the file when the first letter changes, exactly as the game does.
* The character block is encrypted in 80-byte blocks with an 80-byte key table
  derived from the key byte: `P[i] = C[i] ^ (P[i-1] + C[i-1] + MA[i])`.
* `0x37E` holds the number of inventory records + 1; `0x380` is the player's
  own object, whose link field heads the inventory; `0x3A3` holds the 19
  paperdoll/backpack slots; 8-byte object records follow from `0x3E3` in
  depth-first order (top-level items chained via *next*, contents via *link*).
* An item's identification state lives in the "heading" bits of its position
  word (7 = fully identified).
* Max vitality = 30 + STR × level / 5, max mana = (Mana skill + 1) × INT / 8,
  max carry weight = 300 + 13 × STR (tenths of a stone).

Thanks to the people who worked this out first: Robin Wöhler (UW2EDIT),
Dewi Morgan, the [Underworld Adventures](https://github.com/vividos/UnderworldAdventures)
format specification (`uw-formats.txt`) and the
[UnderworldGodot](https://github.com/hankmorgan/UnderworldGodot) engine.
