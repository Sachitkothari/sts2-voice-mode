# Jarvis: voice control for Slay the Spire 2

Play Slay the Spire 2 with your voice. Say "Jarvis, play strike on the second enemy" and it does.

## Download

**[⬇ Download JarvisSetup.exe](https://github.com/Sachitkothari/sts2-voice-mode/releases/latest/download/JarvisSetup.exe)** (Windows 10/11), open it, and follow the prompts. It sets up everything, including the game mod.

**New here? Follow the [getting started guide](GUIDE.md).** It covers installing, your first commands, and fixing problems, with no technical knowledge needed.

Prefer not to install? Get `Jarvis-portable.zip` from the [Releases page](https://github.com/Sachitkothari/sts2-voice-mode/releases/latest).

## How it works

Two pieces work together:

- **`mod/`**: a small game mod (a fork of [ndwang/sts2-ai-mod](https://github.com/ndwang/sts2-ai-mod), MIT). It reports the game state and performs actions on `localhost:57541`. It adds no content and is marked `affects_gameplay: false`, so co-op lobbies don't require friends to have it.
- **`jarvis/`**: the voice program. It waits for "hey Jarvis", transcribes your command locally with Whisper, matches it against what's on screen, and tells the mod what to do. It needs no internet and no accounts.

## Every time you play
1. Start Slay the Spire 2. The first time, enable mods if the game asks.
2. Open **Jarvis** from your desktop (from source: `start_jarvis.bat`), or set it to start automatically (see below). Wait for "Jarvis ready."
3. Say **"Jarvis"** (or "hey Jarvis"), wait for the beep, then give the command. You can also say it all in one breath: "Jarvis, end turn".

## What to say
| Screen | Examples |
|---|---|
| Combat | "play bash on jaw worm", "three on two" (card 3 on enemy 2), "strike on louse two", "defend", "end turn" |
| Co-op | "rally on Alex", "patch up on player two", "patch up on me" |
| Potions | "potion one on enemy two", "drink block potion" |
| Discard/exhaust prompts | "discard wound", "one and three", "confirm" |
| Card rewards | "pick pommel strike", "take card two", "skip" |
| Rewards | "take gold", "take everything", "take card", "proceed" |
| Map | "go left" / "right" / "middle", "node two", "go to the elite", "campfire" |
| Events | say the option name, or "option two" |
| Rest | "rest", "upgrade" (then "pick bash"), "proceed" |
| Shop | "open shop", "buy uppercut", "remove a card", "leave" |
| Menu | "continue", "start a run", "pick ironclad", "embark" |
| Questions | "read my hand", "what are the enemies doing", "how much health", "what are my options", "repeat" |

- You don't need exact wording. "play the third card on the second enemy", "bash the jaw worm", "hit the jaw worm with bash", "strike the last enemy" and "rally my second teammate" all work.
- **Several copies at once:** "play two strikes on the jaw worm", "three defends", "both strikes", "all my strikes", "strike twice", "defend 3 times". Jarvis plays them one after another on the same enemy. It stops early, and tells you why, if you run out of energy, the enemy dies, or you don't have that many.
- Cards and enemies are numbered **1, 2, 3 from left to right**. "left", "middle", "right" and "last" also work.
- If you leave out a needed target ("play bash" with 3 enemies), Jarvis asks "on which enemy?". Just answer "two" or "jaw worm"; no wake word is needed.
- **Several cards in one sentence:** "play strike, defend, and bash", "bash on jaw worm then strike and end turn", "one and three". Jarvis plays them in the order you said. A card you can't afford (or whose target died) is skipped, the rest still play, and Jarvis tells you what it skipped. A card without a target uses the enemy you named for another card in the same sentence ("bash on jaw worm, then strike"). If you named no enemy, it asks once. If you add "end turn", say it last.
- **"play all cards"** (or "play everything", "play my hand", "play all on jaw worm") plays every card you can, left to right, until you're out of energy. X-cost cards go last. With several enemies and no target said, it asks which enemy once. It stops if the game asks you to choose a card.
- **"end turn"** ends the turn right away, even with energy left.
- **Automatic end turn:** when a card you play brings your energy to 0 and you have no playable 0-cost card left, Jarvis ends the turn for you and says "Out of energy. Turn ended." To turn this off, set `"auto_end_turn": false` in config.json.
- **"Jarvis, combat mode"**: no wake word needed during fights, including the reward screens after them. Elsewhere you say "Jarvis" as normal, and it turns back on by itself at the next fight. Turn it off with "combat mode off".
- **"Jarvis, always listen"**: no wake word needed on any screen. Turn it off with "always listen off".
- "Jarvis, stop listening" turns both modes off. Without the wake word, Jarvis only acts on short sentences that clearly match something on screen, so it ignores ordinary conversation. Saying "Jarvis" still works in both modes. To start a mode automatically, set `combat_mode_default` or `always_listen_default` to `true` in `config.json`.
- "cancel" drops a pending question.

## Discord
Discord and Jarvis can share the laptop mic. **Use earbuds or headphones for Discord audio.** Otherwise a friend saying "Jarvis, end turn" through your speakers could trigger it. If you have no headphones, put the Discord call on your phone.

## Microphone setup
On first start, Jarvis asks you to say "Jarvis, play strike on the jaw worm". It uses that to set a mic boost (`mic_gain`) for your laptop mic, which is very quiet. If you move, change mics, or it stops hearing you well, run **Redo microphone setup** from the Start menu (from source: `calibrate.bat`). If it still mishears words, set `"whisper_model": "small.en"` in `config.json`. That is more accurate but takes about 1.7 s per command instead of 0.6 s.

## Settings (`config.json`, created on first run)
The installed app keeps this file in `%LOCALAPPDATA%\JarvisSTS2`. Open it with **Settings file** in the Start menu.

- `ally_nicknames`: maps what you say to Steam names, e.g. `{"alex": "xX_AlexTheGreat_Xx"}`
- `wake_engine`: `"openwakeword"` ("hey Jarvis", light on CPU) or `"whisper"` (plain "Jarvis ...", heavier)
- `wake_threshold`: raise it (e.g. 0.7) if Jarvis wakes by accident, lower it (0.3) if it misses you
- `min_speech_rms`: raise it if background noise counts as speech
- `whisper_model`: `tiny.en` (fastest), `base.en` (default), `small.en` (most accurate)
- `speak_actions`: `true` makes Jarvis say "Bash on Jaw Worm" after each action
- `combat_mode_default`, `always_listen_default`

## Your progress with mods on
With any mod enabled, the game uses a separate "modded" save slot. To bring your normal progress into it, close the game and run **Copy my normal progress to the modded game** from the Start menu (from source: `restore_progress.bat`) once. It backs up all saves to `save_backups\` and copies your unlocks and run history into the modded slot, both locally and in Steam Cloud. The game's own first-time copy gets undone by its cloud sync. Progress you make while modded stays in the modded slot.

## Menus the mod doesn't cover (multiplayer lobby, settings)
Use **Windows Voice Access** (Settings → Accessibility → Speech → Voice access): say "show numbers" or "show grid", then "click 5", and so on. This also launches Steam and the game hands-free ("open Steam").

## Start automatically with Windows
Press Win+R, type `shell:startup`, and copy the Jarvis desktop shortcut (from source: a shortcut to `start_jarvis.bat`) into that folder.

## Developer notes
- Run from source (needs Python 3.13, the .NET 9 SDK and the game):
  ```
  python -m venv .venv
  .venv\Scripts\pip install -r requirements.txt
  powershell -ExecutionPolicy Bypass -File install_mod.ps1 -GameDir "C:\path\to\Slay the Spire 2"
  calibrate.bat
  ```
  After that, use `start_jarvis.bat`.
- Build the downloadable app: see `packaging/build.ps1`. Publish a release by pushing a version tag (`git tag v1.0.1`, then `git push origin v1.0.1`); GitHub Actions tests, builds and uploads it.
- Check a mod build against a game version without running the game: `tools/apicheck`.
- Rebuild/reinstall the mod after a game update: `powershell -ExecutionPolicy Bypass -File install_mod.ps1`
- Parser tests: `.venv\Scripts\python -m pytest tests`
- Test without a mic: `.venv\Scripts\python -m jarvis.main --text` (type commands)
- Everything Jarvis hears and does is logged to `jarvis.log`; the mod logs to `%USERPROFILE%\sts2agent.log`.
- Decompile the game for API changes: `ilspycmd -p -o <dir> "<game>\data_sts2_windows_x86_64\sts2.dll"`

## Credits
The mod is based on [ndwang/sts2-ai-mod](https://github.com/ndwang/sts2-ai-mod) (MIT). Everything else included in the download is listed in [THIRD_PARTY.txt](packaging/THIRD_PARTY.txt). This is a fan project, not affiliated with Mega Crit.
