# MoM Narrator

A small helper you keep open next to the Steam app of **Mansions of Madness (Second Edition)**.
Press a key while playing and it reads the story text on screen out loud.

It takes a screenshot, finds the dialog text with offline OCR, and speaks it with a woman's or a man's voice.

> Unofficial fan project. It is not made by or affiliated with Fantasy Flight Games.

## Keys

| Key | What it does |
| --- | --- |
| **G** | Read with a woman's voice. Pressing it again while reading does nothing. |
| **B** | Read with a man's voice. Pressing it again while reading does nothing. |
| **R** | Read with the default voice: a man's, or a woman's if you choose that under **Default read voice** in the window. Quoted speech uses a woman's voice when the text says a woman or girl is speaking, and a man's when it says a man is; otherwise the chosen voice. |
| **T** | Read the buttons on screen, in the default voice. Buttons are never read by themselves. |
| **P** | Pause. Press **P** again to resume with the same voice, or **G**, **B** or **R** to resume with that voice instead. A sentence that was cut off starts again from its beginning. |
| **C** | Cancel (stop). The next read takes a new screenshot and starts from the beginning. (Not S: the game uses S to move around.) |
| **F** | At a pass/fail check: read only the "If you fail..." part (see below). |
| **Shift+R** | At a pass/fail check: read the pass part, then the fail part, for when one player passes and another fails. |

### Select Scenario

On the Select Scenario screen, **R** reads the scenario's name and its description.

### Pass/fail checks

When the text has a test with two outcomes ("If you pass, ... If you fail, ..."), reading stops just before
"If you pass" and waits for you to roll. Then press **R** to hear the pass part, **F** to hear the fail part,
or **Shift+R** to hear both.
Either way, a paragraph after the whole check, such as "Then flip the Spell you attacked with.", is read
afterwards too. **C** stops. The outcome is read in the voice you started reading with.
Untick **Stop on pass/fail checks** in the window to read everything straight through.

To change a key, click it in the **Keys** list in the window, press the new key and click **OK** (or
**Cancel** to keep the old one). A key can be a letter, a digit, or Shift and a letter. On Windows, the digits on the number
pad are keys of their own (**Num 2** is not **2**; Num Lock must be on), so a mouse button that sends one works too. If the new key is
already used for something else, the two swap. The change works at once. **Restore default keys** puts
all keys back.

By default keys only work while the game window (or the MoM Narrator window) has focus, so typing
in other programs does not trigger anything. Auto read also pauses while another window is in front (the
MoM Narrator window included), so it does not read a browser or other programs. The game is recognised by its
program, `Mansions of Madness.exe`, so a browser tab named after the game does not count. You can turn this off in
the window.

### Auto read

Tick **Auto read** in the window (off by default) to have new text read without pressing a key:

- While the game window is in front and nothing is being read, the screen is checked every 0.4 s. Change this
  with **check every** under the Auto read box (0.1 to 1 s). Lower finds new text sooner but uses more processor
  time; below about 0.3 s it gains little, because reading the text on screen takes 0.3-0.8 s anyway.
- A text is read once it is new and looks the same on two checks in a row, so text that is still appearing is not
  read half-drawn. It is read in the default voice, and pass/fail checks still stop and wait for **R**, **F**
  or **Shift+R**.
- The voice starts preparing the text the first time it is seen, so it is ready by the second check. With the
  online voices, new text is usually read about 1 second after it appears; Piper voices are quicker still.
- A text is read only once, also when you read it with a key. The same text is read again only after its dialog
  has closed.
- Fewer than 4 words, such as a monster's name, does not count as a dialog.
- Game menus are skipped: the main menu and its screens, Options and Graphics Settings, the Current
  Objective menu, the Message Log, confirmations such as "Save progress and quit game?" or "Set Fire?",
  and "What type of weapon will you attack with?", Select Scenario, Select Investigators, the starting items,
  "End the Investigator Phase?", "End the Mythos Phase?", "Resolve an Evade check?", and the loading screen quote before a scenario (recognised by its **Loading...**
  or **Begin Scenario** button, or by the author line under the quote), and puzzles (their "Moves:" counters and
  "Puzzle completed"), Steam's "Access Steam features" message when the game starts, and the reminder "You may move
  1 space into the explored area."
  The keys still read all of them.
- A scenario's introduction or ending page (a page of text beside a picture) is skipped too, because the game
  narrates it itself.
- New text waits while something is being read or paused; press **C** to stop and let it read the new text. A new
  dialog does replace a pass/fail check that was left waiting.
- The text is only recognised again when the screen changes, or every 3 seconds, so auto read uses little CPU
  while the screen is still.

### Finding earlier text

**What was read**, at the bottom of the window, lists the last 2000 sentences since the app was started. Type in its
**Search** box to find one: every match is marked, starting at the newest. Press the **Up** key, **Enter** or the up button
for older matches, and the **Down** key, **Shift+Enter** or the down button for newer ones. **Esc** clears the search. **Ctrl+Backspace** removes a whole word, and
**Ctrl+A** or **Alt+A** selects all text in the box. The reading keys do nothing while you type in
the box; they work again when you click somewhere else or go back to the game. Older sessions are in `mom-narrator.log` in the
settings folder.

## Game saves

The game keeps only one saved game. The **Game saves** tab lets you keep several and pick the one the game uses:

- The list shows each save's name, scenario and the day it was last saved (like 2026-Dec-21), newest first.
  The save the game uses has a check mark.
- **Close the game first.** Then click a save in the list: the game's current progress is put back into the save it
  belongs to, and the save you clicked goes into the game. Start the game and choose Continue.
- **New save** gives the game an empty save, so a new scenario you start in the game goes into it.
- **Rename** (or double-click a save) gives it another name. **Delete** moves a save, or a single earlier version
  of it, to the Recycle Bin; the save the game uses cannot be deleted, but its versions can.
- The first time, the game's current save becomes the first entry, and a spare copy is kept in
  `original-game-save`. The saves live in `%LOCALAPPDATA%\mom-narrator\saves` (Linux: `~/.local/share/mom-narrator/saves`),
  which updating the app does not touch. **Open saves folder** opens it.
- The game's own save is the `SavedGame` folder in
  `%USERPROFILE%\AppData\LocalLow\Fantasy Flight Games\Mansions of Madness Second Edition` (on Linux, the same
  folder inside the game's Proton prefix). Steam Cloud does not sync it, so a switch stays as it is.

### Autosave

The game only saves between phases and when you quit, and each save replaces the last one. The optional autosave mod
saves every few minutes while you play and keeps the earlier versions, so you can go back after a mistake.

- **Install** (with the game closed) downloads [Unity Doorstop](https://github.com/NeighTools/UnityDoorstop), a small
  mod loader, from its official GitHub page, checks it, and adds `winhttp.dll`, `doorstop_config.ini` and the folder
  `MomNarratorAutosave` to the game's folder. None of the game's own files are changed. **Remove** takes them away again
  and keeps your autosaves. The **?** button explains this in the app.
- The game is found through Steam. If that fails, **Locate game...** lets you choose the folder with
  `Mansions of Madness.exe`.
- Choose how often it saves (5 minutes by default) and how many autosaves to keep for each save (30 by default). A change
  works at once, also while the game runs. These controls are greyed out until autosave is installed.
- It only saves when the game's own **Save and quit** is available: in the investigator phase, with no message open.
  Otherwise it waits. It does not save again until you have clicked or pressed a key, so a break does not push out useful
  versions. MoM Narrator does not have to be open.
- **To go back:** close the game, open a save in the list with its arrow, pick a version and click **Restore version** (or double-click it).
  Start the game and choose Continue. What you had before stays in the list as
  "Before restore of" and the time of the version you went back to, so a restore can be undone. Put the figures
  and cards on the table back yourself; the game does not know about those.
- The autosaves of the save in the game are in the `Autosaves` folder next to `SavedGame`. They move along when you
  choose another save. If autosaves do not appear, look at `MomNarratorAutosave\autosave.log` in the game's folder.
- **Linux (not tested):** also set the game's launch options in Steam to `WINEDLLOVERRIDES="winhttp=n,b" %command%`.

## What gets read

- The main dialog text.
- Sentences that start with "Place ..." (such as "Place a Search token as indicated.") are skipped.
  Tick **Read placement** in the window to read them. Placing an item ("Place the Knife Common Item as
  indicated.") is always read; the rules reminder after it ("An investigator can pick up an Item ...") is
  only read with **Read placement** on.
- Buttons are not read with the text. Press **T** to hear all buttons on screen, for example the choices in a conversation,
  with a short pause between them. T does nothing while something is being read. At a pass/fail check you can press it
  before you choose: the check still waits for **R** or **F** afterwards.
- Skill icons inside the text are read by name, for example "Suffer 2 Damage (Agility negates)", after a pause
  as long as a full stop. The tile-set icon after tile names is recognised and skipped. A bonus after an icon,
  as in "(Lore +1)", is read as "Lore plus 1".
- Years are read as years and number ranges with "to": "1856-1925" is read "eighteen fifty-six to nineteen
  twenty-five", and "2-3 spaces" "2 to 3 spaces".
- A semicolon gets the same pause as a full stop (not the one in a skill test such as "(Will; 2)").
- Three dots ("in his... Wait") add half a second to the voice's normal pause between sentences.
- Titles such as "Mr.", "Mrs.", "Ms." and "Dr." are read together with the name, without a pause.
- Quoted speech is read in the speaker's voice: a man's or a woman's, from the narration around it. A short
  quoted name or label that the sentence carries on after, such as a plaque marked "Library" or "W.C.", is read
  as part of the sentence instead.

## Install and run

### Windows

1. If you don't have Python 3.9 to 3.14 already, install
   [Python 3.14](https://www.python.org/downloads/release/python-31411/): choose "Windows installer (64-bit)" at the
   bottom of that page. Python 3.15 and newer do not work yet, because the text recognition does not support them. If you
   have one you can keep it: both can be installed at the same time.
2. Download the `MoM-Narrator` zip from the [latest release](https://github.com/Trymv/MansionOfMadnessNarrator/releases/latest), unzip it and
   double-click `run_windows.bat`. It copies the app to `%LOCALAPPDATA%\mom-narrator\app`, installs what it needs
   (a few minutes the first time), puts a **MoM Narrator** shortcut on your desktop and starts the app.
   If setup fails or gets interrupted, just run the file again.
3. From then on, start the app with the desktop shortcut. The downloaded folder is no longer needed.

### Updating

Download the new `MoM-Narrator` zip from the [latest release](https://github.com/Trymv/MansionOfMadnessNarrator/releases/latest), unzip it, and double-click its `run_windows.bat` (Linux: `run_linux.sh`, Mac: `run_macos.sh`, as when installing). It closes the app if it
is running, replaces the old app files, reinstalls packages only if the new version needs different ones, and
starts the new version. Your settings are kept: they are stored separately, in `%APPDATA%\mom-narrator`
(Linux: `~/.config/mom-narrator`), which the update never touches.

### Linux

Download the `MoM-Narrator` zip from the [latest release](https://github.com/Trymv/MansionOfMadnessNarrator/releases/latest), unzip it, and run this in its folder:

```sh
sudo apt install python3 python3-venv python3-tk xdotool espeak-ng   # or your distro's equivalents
sh run_linux.sh
```

This copies the app to `~/.local/share/mom-narrator/app`, installs what it needs, adds **MoM Narrator** to the
applications menu and the desktop, and starts it.

Linux notes:

- Python 3.9 to 3.14 is needed; 3.15 and newer do not work yet, because the text recognition does not support them.
  If your system's own Python is newer, install 3.14 beside it, for example with `uv python install 3.14` from
  [uv](https://docs.astral.sh/uv/).
  `run_linux.sh` finds it by itself.
- Global keys and screenshots need an **X11** session (or XWayland for the game). Pure Wayland sessions
  block programs from reading keys and the screen of other programs.
- `xdotool` lets the app find the game window; without it, keys always work and the whole monitor is read.
- `espeak-ng` is only needed for the System voices.

### Mac (experimental)

The automatic tests start the Mac version and let it read a test dialog, but nobody has tried it with the game yet. If you
have a Mac and the game, please try the [checklist](docs/mac-checklist.md) and tell how it went.

1. Install **Python 3.12** with the [macOS installer from python.org](https://www.python.org/downloads/release/python-31210/).
   On a Mac, newer versions are not supported yet.
2. Download the `MoM-Narrator` zip from the [latest release](https://github.com/Trymv/MansionOfMadnessNarrator/releases/latest) and unzip it. Open **Terminal**, type `sh` and a space, drag `run_macos.sh` from the unzipped folder
   into the Terminal window, and press Enter. The first time takes a few minutes.
3. macOS asks for two permissions: **Screen Recording**, to see the game's text, and **Input Monitoring**, so the keys work
   while you play. Turn both on for **Terminal** in *System Settings > Privacy & Security*, then close MoM Narrator and
   start it again.
4. From then on, start the app with **MoM Narrator** on your desktop. Keep the Terminal window it opens; closing that closes
   the app.

Mac notes:

- The **Game saves** tab and autosave are not there yet.
- The app, its settings and the voices are in `~/Library/Application Support/mom-narrator`.
- The System voices are the Mac's own: Samantha and Daniel, unless you choose others in the settings file.

### Manual install (any system)

Use Python 3.9 to 3.14 (3.10 to 3.12 on a Mac):

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt      # Windows: .venv\Scripts\python
.venv/bin/python -m mom_narrator
```

## Voices

- **Natural voices (online)**, the default, uses Microsoft's neural voices through
  [edge-tts](https://github.com/rany2/edge-tts). It needs an internet connection and sends the text being read to
  Microsoft's speech service. Defaults: `en-US-MichelleNeural` (woman) and `en-US-BrianNeural` (man), both
  slightly lowered for a darker storyteller sound. Speech starts playing while the rest of the sentence is still
  arriving.
- **Piper voices (offline, fast)** run on your own computer with [Piper](https://github.com/OHF-Voice/piper1-gpl),
  so they work without internet and start speaking in about 0.1 s (the online voices take about 0.9 s). They sound
  a little flatter than the online voices. There are seven men (Joe, Norman, John, a Northern English man, and
  three deep British voices: p254, p237 and ARU 02) and four women (Kristin, Linda, Alba and Cori). The three deep
  voices also keep the steadiest pitch from one sentence to the next. Each voice is downloaded once, 60-75 MB, the
  first time it is
  chosen; the status line shows the progress, and the online voice reads until the download is done. Voices are
  kept in `%LOCALAPPDATA%\mom-narrator\voices` on Windows and `~/.local/share/mom-narrator/voices` on Linux, so
  updating the app keeps them. The speed setting works for them; depth does not. Every sentence is set to the
  same loudness, close to the online voices'. Piper picks the pitch from the words, so some voices sound
  higher or lower from one sentence to the next; the deep voices, Joe and Kristin vary the least.
- **System voices (offline)** uses the voices installed on your computer: Windows speech voices, eSpeak NG on Linux, or the Mac's own voices.
  If the online voices fail, the app switches to these automatically for a minute.

In the window's **Voices** box, choose the **Voice type**. The box then shows that type's voices: pick the man's
and the woman's voice and press **Preview** to hear it. For the online voices you can also set each one's **depth**
(lower is darker). Each voice shows its accent, and "storyteller" marks the voices Microsoft
made for reading novels (all of them American). The list leaves out Microsoft's "Multilingual" voices on purpose: they
take 2 to 8 seconds to start speaking.

On Windows, add more offline voices in *Settings > Time & language > Speech > Manage voices*. If no male voice is
installed, a female voice with a lowered pitch is used for the man's voice.

## Settings

Click the heading **Keys**, **Settings** or **Voices** to fold that section up to one line, and again to open it; the window
remembers which. With all three folded up, **What was read** gets the rest of the window.

The window has the common settings. On a small screen it opens no taller than the screen, and a scroll bar
appears whenever the window is too small to show everything (the mouse wheel scrolls it too; over
**What was read**, the wheel scrolls that list instead). **Reset settings...** puts every setting except the keys back to its
default after asking you to confirm; the keys have their own **Restore default keys** button.
**Open settings folder** opens `settings.json` for the rest (close the app before editing it):

| Setting | Meaning |
| --- | --- |
| `hotkeys` | The eight keys (also in the window): a letter or digit (`"r"`, `"1"`), a number pad digit on Windows (`"num1"`) or a letter with Shift (`"shift+r"`). A letter pressed with Shift only triggers its Shift key. |
| `auto_read_new_text` | Read new text by itself, without a key press (also in the window). Off by default. |
| `auto_read_check_seconds` | How often auto read looks for new text, 0.1 to 1 (also in the window). Default 0.4. |
| `tts_engine` | The voice type (also in the window): `"edge"` (online), `"piper"` or `"system"`. |
| `piper_female_voice`, `piper_male_voice` | Piper voice names, such as `"en_US-joe-medium"` (also in the window). |
| `stop_on_pass_fail_checks` | Wait at pass/fail checks (also in the window). |
| `auto_narrator_voice` | `"male"` or `"female"`: the default read voice, used by **R** and auto read (also in the window). |
| `edge_female_voice`, `edge_male_voice` | Online voice names (also in the window). Any name from `edge-tts --list-voices` works. |
| `edge_female_pitch_hz`, `edge_male_pitch_hz` | Voice depth in Hz (also in the window). Negative is darker. |
| `volume_percent` | Reading volume, 0 to 100 (also in the window). A change is heard at once, even mid-sentence. |
| `speech_rate_percent` | Speed, -50 to +50 (also in the window). |
| `sentence_pause_seconds` | Change to the pause between sentences (also in the window). 0 is the voice's own pause, above 0 adds silence, below 0 (down to -1) trims the silence the voice leaves between sentences. |
| `system_female_voice`, `system_male_voice` | Part of an offline voice's name, such as `Zira` or `George`. Empty picks one automatically. |
| `game_window_title` | Part of the game's window title, used to find the game window when its program cannot be found out (the game is normally recognised by its program, `Mansions of Madness.exe`). |
| `is_keys_list_shown`, `is_settings_list_shown`, `is_voices_list_shown` | `false` when that section of the window is folded up to one line. |
| `autosave_enabled`, `autosave_minutes`, `autosaves_to_keep` | Autosave on or off, minutes between autosaves and how many to keep (also in the window). |
| `game_folder` | The game's folder, when chosen with **Locate game...**. Empty finds it through Steam. |
| `monitor_index` | Which monitor to read when the game window is not found (1 is the main monitor). |
| `button_pause_seconds` | Pause between the buttons that **T** reads. |

The settings folder is `%APPDATA%\mom-narrator` on Windows and `~/.config/mom-narrator` on Linux.
It also holds `mom-narrator.log`, which shows the text that was recognised. If the app ever closes by
itself, the log also records where it crashed; please include it when reporting the problem.

## Tips

- Run the game in *windowed* or *borderless fullscreen* mode. Exclusive fullscreen can make screenshots come out black.
- To check what would be read from a screenshot, without speaking:
  `python tools/read_image.py screenshot.png`

## Adding icons

The Will and Agility icons were cut from real game screenshots. The Strength, Observation, Lore and Influence
templates come from the small character-sheet picture and have not been tested against in-game text yet.
If one of those icons is not read, take a screenshot where it appears and make a better template from it:

```sh
python tools/make_icon_template.py screenshot.png LEFT TOP RIGHT BOTTOM strength__2
```

`LEFT TOP RIGHT BOTTOM` are pixel coordinates of a box around just the icon (any image editor shows them).
The name before `__` is what gets spoken. A name starting with `_` marks an icon that should be ignored.
Templates go in `assets/icons`.

## Development

```sh
python -m pip install -r requirements-dev.txt
python -m pytest tests
```

The app icon (a crow singing on a boombox under a full moon) is drawn in code by `tools/make_app_icon.py`,
which writes `assets/app_icon.png` and `assets/app_icon.ico`.

| Module | Job |
| --- | --- |
| `mom_narrator/app.py` | Wires everything together. |
| `hotkeys.py` | Global keys (pynput). |
| `read_text_panel.py` | The What was read list and its search bar. |
| `text_box_shortcuts.py` | Ctrl+Backspace, Ctrl+A and the like in every text box. |
| `scrollable_frame.py` | Lets the window's contents scroll when the window is too small. |
| `key_dialog.py` | The popup that asks for a new key when a key is clicked in the window. |
| `auto_reader.py` | Auto read: watches the screen and reads new, settled text. |
| `reader_controller.py` | Read, pause, resume and stop state machine. |
| `screen_capture.py`, `active_window.py` | Screenshot of the game window. |
| `ocr_engine.py` | Text recognition with RapidOCR (offline, installed with pip). |
| `text_layout.py` | Finds the dialog text and its buttons among everything on screen. |
| `icon_detector.py`, `row_text.py` | Finds inline skill icons and puts their names in the text. |
| `text_corrections.py` | Fixes numbers OCR read as letters, such as "suffer I Horror". |
| `speech_planner.py` | Sentences and comma clauses, placement filter, buttons, and who speaks quotes. |
| `tts_engines.py`, `audio_stream.py`, `audio_player.py` | Speech synthesis and playback, streamed as it arrives. |
| `piper_voices.py` | The Piper voices offered, and downloading them the first time. |
| `number_words.py` | Years and number ranges written as they are said. |
| `game_saves.py` | The saved-game library: keeps several saves and puts the chosen one in the game's folder. |
| `saves_tab.py`, `autosave_panel.py` | The Game saves tab, and its Autosave part. |
| `autosave_mod.py`, `steam_game.py` | Installs the autosave mod, and finds the game's folder. |
| `autosave_mod/` (C#) | The mod itself, which runs inside the game. |
| `silence_trimmer.py` | Shortens the silence between sentences. |
| `mac_window.py`, `mac_permissions.py` | On a Mac: finds the game's window, and asks for the permissions the app needs. |
| `user_folders.py` | Where settings, voices and saves are kept on each system. |
| `gui.py`, `single_instance.py` | The window; only one copy of the app runs at a time. |

Every push to `main` is tested on Windows, Linux and two kinds of Mac (`.github/workflows/tests.yml`): the unit tests, the
voices (`tools/check_voices.py`), and the real app reading a test dialog (`tools/check_app.py`).

The finished mod is in `assets/autosave_mod`. Rebuilding it needs the .NET SDK and the installed game:

```sh
dotnet build autosave_mod -c Release -p:GameFolder="C:\path\to\Mansions of Madness"
```

The mod does not use BepInEx: with it, this game crashes every time it closes.

## License

MIT, see [LICENSE](LICENSE). The autosave mod is started by
[Unity Doorstop](https://github.com/NeighTools/UnityDoorstop) (LGPL 2.1), which is not included in this repository: the app
downloads it when you install autosave.

### Credits for the Piper voices

[Piper](https://github.com/OHF-Voice/piper1-gpl) is licensed under the GPL 3.0. It is not included in this
repository: the install scripts download it with pip. The voices come from the
[Piper voice collection](https://huggingface.co/rhasspy/piper-voices) and are downloaded when first chosen.
They were made from these recordings:

| Voice | Recordings | License |
| --- | --- | --- |
| Joe | [OHF-Voice voice datasets](https://github.com/OHF-Voice/voice-datasets) | CC0 |
| Norman, John, Kristin | [LibriVox](https://librivox.org) readings | Public domain |
| Northern English man | [Crowdsourced English speech, OpenSLR 83](http://www.openslr.org/83/) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| Linda | [The LJ Speech Dataset](https://keithito.com/LJ-Speech-Dataset/) | Public domain |
| Alba | [University of Edinburgh DataShare 10283/3270](https://datashare.ed.ac.uk/handle/10283/3270) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Cori | [Hi-Fi Multi-Speaker English TTS Dataset, NVIDIA (OpenSLR 109)](https://www.openslr.org/109/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Deep man p254, Deep man p237 | [CSTR VCTK Corpus 0.92, University of Edinburgh](https://datashare.ed.ac.uk/handle/10283/3443) (speakers p254 and p237) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Deep man ARU 02 | [ARU Speech Corpus, Acoustics Research Unit, University of Liverpool](https://www.liverpool.ac.uk/architecture/research/acoustics-research-unit/speech-corpus/) (speaker 02) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

This is an unofficial fan-made helper. It is not affiliated with or endorsed by Fantasy Flight Games, the
publisher of Mansions of Madness. The small skill-icon images in `assets/icons` are cut from the game's
screen and are used only to recognise those icons.