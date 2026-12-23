# Trying MoM Narrator on a Mac

Thank you for testing! Install it as the [README](../README.md#mac-experimental) says, then go through this list. It takes
about 15 minutes. If a step fails, carry on with the next one: every answer helps.

Please note first: your macOS version, and whether your Mac has an Apple or an Intel processor (*Apple menu > About This Mac*).

1. **Starting.** Does the window open? Did macOS ask for Screen Recording and Input Monitoring, and does the app start
   normally after you allowed both and restarted it?
2. **Voices.** Press **Preview** for the man's and the woman's voice. Do you hear both? Then choose **Piper** as the voice
   type, wait for the download, and try again.
3. **Reading.** Start the game and open any dialog with story text. Press **R**. Is all of the text read?
4. **Keys.** While it reads, press **P** (pause), **P** again (go on) and **C** (stop). Do they work with the game in front?
5. **Full screen and window.** Repeat step 3 with the game in full screen and in a window. Does it work both ways?
6. **Other programs.** Go to a browser and type an R. Nothing should be read.
7. **Auto read.** Tick **Auto read**, go back to the game and open a new dialog. Is it read by itself?

## What to send back

- What worked and what did not, by step number.
- For text that was read wrong or not at all: a screenshot of the game (Shift+Cmd+3).
- The log: click **Open settings folder** in the app and send `mom-narrator.log`. It holds the texts the app read and any
  errors. Look through it first, in case it read something private from another program.
- **Where the game keeps its save**, so the Game saves tab can be added. Paste this into Terminal and send what it prints:

  ```sh
  find ~/Library -name "MoM_SaveGame*" 2>/dev/null
  ls ~/Library/Application\ Support/Steam/steamapps/common/Mansions\ of\ Madness
  ```

  The first line shows your user name in the path. Replace it with something else if you want.
