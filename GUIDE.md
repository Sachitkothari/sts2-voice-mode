# Getting started with Jarvis

Jarvis lets you play Slay the Spire 2 by talking. This guide takes you from nothing to playing. You don't need any technical knowledge.

**You need:** a Windows 10 or 11 PC (64-bit), Slay the Spire 2 on Steam, and a microphone (a laptop's built-in one is fine). Commands are in English.

## 1. Install

1. Close Slay the Spire 2 if it's open.
2. Download **[JarvisSetup.exe](https://github.com/Sachitkothari/sts2-voice-mode/releases/latest/download/JarvisSetup.exe)**.
3. Open the downloaded file. Windows may show a blue box saying **"Windows protected your PC"**. That appears because this is a small free project without a paid signing certificate. Click **More info**, then **Run anyway**.
4. Click through the installer and leave **Start Jarvis now** ticked.

Jarvis finds your game and adds the small mod it needs. If it can't find the game, it opens a window where you choose the *Slay the Spire 2* folder. (In Steam: right-click the game → Manage → Browse local files shows you where it is.)

## 2. Set up your microphone (first time only)

Jarvis asks you, out loud, to say: **"Jarvis, play strike on the jaw worm."** Wait for the beep, then say it in your normal voice. When you hear **"Jarvis ready"**, you're set.

Keep the Jarvis window open while you play. You can minimize it.

## 3. Start the game

Start Slay the Spire 2 from Steam. If it asks whether to load mods, say yes. The mod is called **Voice Control Bridge**.

**Don't panic if your unlocks look different.** The game keeps a separate save for playing with mods, and your normal save is untouched. The game normally copies your progress across the first time. If it doesn't, see [My progress is missing](#my-progress-is-missing).

## 4. Try it

Say **"Jarvis"**, wait for the beep, then say what you want. Or say it all at once: "Jarvis, end turn".

| When you're... | Try saying |
|---|---|
| on the main menu | "start a run", "pick ironclad", "embark", "continue" |
| in a fight | "play bash on jaw worm", "defend", "two strikes on the second enemy", "end turn" |
| using a potion | "drink block potion", "potion one on enemy two" |
| choosing rewards | "take gold", "take card two", "skip", "proceed" |
| on the map | "go left", "go to the elite", "campfire" |
| at a rest site | "rest", "upgrade" |
| in a shop | "open shop", "buy uppercut", "leave" |
| unsure | "read my hand", "what are the enemies doing", "what are my options" |

Good to know:

- Cards and enemies are numbered 1, 2, 3 from **left to right**.
- If Jarvis asks you something ("on which enemy?"), just answer. No need to say "Jarvis" again.
- Tired of saying "Jarvis"? Say **"Jarvis, combat mode"** and you won't need it during fights. "Jarvis, stop listening" turns that off.
- When you run out of energy and have nothing free left to play, Jarvis **ends your turn for you**. You can [turn that off](#changing-settings).
- Your mouse and keyboard still work as normal.

The [full list of commands](README.md#what-to-say) has much more.

## Next time you play

Double-click **Jarvis (Slay the Spire 2)** on your desktop, start the game, and play.

## If something goes wrong

Jarvis has a folder in the **Start menu** called *Jarvis for Slay the Spire 2*. The tools mentioned below are in there.

### Jarvis says "I can't reach the game"
- The game has to be started *after* Jarvis was installed. Close the game and open it again.
- Check in the game's mod menu that **Voice Control Bridge** is on.
- Jarvis needs game version 0.111 or newer. Let Steam update the game.
- If it broke right after a game update, the mod may need an update too. Look for a [newer version of Jarvis](https://github.com/Sachitkothari/sts2-voice-mode/releases/latest).

### It doesn't hear me, or mishears me
- In Windows **Settings → System → Sound → Input**, check that the right microphone is chosen.
- In **Settings → Privacy & security → Microphone**, make sure desktop apps are allowed to use it.
- Open **Redo microphone setup** from the Start menu folder. Do this whenever you change microphones.
- The Jarvis window shows what it heard, which helps you see what went wrong.

### It reacts to my friends or the TV
Use headphones, so voices from your speakers don't reach the microphone.

### My progress is missing
Close the game, open **Copy my normal progress to the modded game** from the Start menu folder, and follow the instructions. It replaces the progress in the modded save and makes a backup of all your saves first.

### Changing settings
Close Jarvis, open **Settings file** from the Start menu folder, change a value, save, and start Jarvis again. For example, change `"auto_end_turn": true` to `false` to end every turn yourself. [All settings are explained here](README.md#settings-configjson-created-on-first-run).

### Something else
[Open an issue](https://github.com/Sachitkothari/sts2-voice-mode/issues) and describe what happened. The file `jarvis.log` helps a lot: press Win+R, type `%LOCALAPPDATA%\JarvisSTS2`, and press Enter to find it. It contains the commands Jarvis heard, so have a look before you share it.

## Updating and uninstalling

- **Update:** close the game and Jarvis, then download and run the newest JarvisSetup.exe. Your settings are kept.
- **Uninstall:** close the game and Jarvis, then Windows **Settings → Apps → Installed apps → Jarvis for Slay the Spire 2 → Uninstall**. This also removes the mod from the game.

## Is it private?

Yes. Your voice is processed on your own PC and never sent anywhere. Jarvis needs no account, and it works offline.
