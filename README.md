# lenovo-clock-ha-kiosk

<img width="500" alt="A Lenovo Smart Clock showing its Home Assistant dashboard: the time, the date, the weather, and buttons for the room's lights, its music player and the screensaver" src="assets/images/clock-with-dashboard.jpg" />

[<img src="https://github.com/user-attachments/assets/2d889b1b-d810-42e5-834c-73a92b9e0966" width="25%">](https://buymeacoffee.com/hfaumogyb)   

**Turn a stock Lenovo Smart Clock (gen 1) into a degoogled Home Assistant kiosk: your dashboard on its 4" screen,
with Music Assistant, and root.**

Lenovo's Smart Clock stopped getting updates, and Google keeps removing its features. Its clock also drifts wrong
whenever a region changes its daylight saving rules. The hardware is still good: a 4" touchscreen, two mics, a
speaker, a light sensor and Wi-Fi.

This tool keeps the clock's own Android Things 8.1 and adds
[Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite), which runs your
[Home Assistant](https://www.home-assistant.io/) dashboard and plays music from
[Music Assistant](https://music-assistant.io/). Google Assistant, Cast, the phone-home check-ins and Google's
updates are switched off. It's the clock's sibling of
[lenovo-display-ha-kiosk](https://github.com/TRusselo/lenovo-display-ha-kiosk), which does the same for the
Smart Display 8, and it looks and works the same way.

> [!CAUTION]
> **Vibecoded, unaudited, your risk, and early.** The code, notes and docs were written by an AI (Claude) in
> conversation with the author. It was built and tested on Linux, on the author's clock, and testers have since
> converted their own clocks with it on Windows, macOS and Linux. It unlocks the bootloader and rewrites partitions, so
> **it can brick the clock.** The tool makes a full backup first and won't go on without one. No warranty, no
> support.

## Fork: keep Google Assistant ("Hey Google")

This fork (branch `keep-google`) can keep Google Assistant next to the Home Assistant dashboard.

- **Setup asks first:** `lck setup` asks KEEP or OFF before it touches the clock (or pass `--keep-google` /
  `--no-google`). With KEEP, the clock must be set up in the Google Home app, and answer "Hey Google", **before
  the backup**: the pairing comes from the backup, and Cast is never hidden, so it survives.
- **Already converted clock:** `lck google on --ip <clock>` (and `lck google off` to undo; `lck google status` only
  reads). If Cast was hidden before, its data is gone: set the clock up again in Google Home.
- **Pairing tip:** switch the phone's Secure DNS (Private DNS) off while setting the clock up in Google Home.
- **What changes with KEEP:** Cast and Assistant stay on (about 190 MB of the 1 GB); Kiosk Satellite's own voice is
  off (Android 8.1 lets one app use the mic); Casting Helper isn't added (the real Cast receives casts); a Magisk
  module, **Assistant screen (lck)**, brings Google's listening screen and answers over the dashboard while
  Assistant talks, then returns to Kiosk Satellite. The volume-button helper (VolKeys) is switched off:
  Assistant handles the buttons again, and with both every press moved two steps.

## Clocks

|    | Clock | Model | Status |
|----|-------|-------|--------|
| ✅ | Lenovo Smart Clock (gen 1) | CD-24501F | **Early.** Stock to kiosk dozens of times on the author's clock; testers have converted theirs on Windows, macOS and Linux. [Device notes](devices/cube/README.md) |
| ❌ | Lenovo Smart Clock 2 | CD-24502F | **Not supported.** Android 10, different firmware. Kiosk Satellite has its own notes for it |
| ❌ | Lenovo Smart Clock Essential | CD-24503F | **Not supported.** No touchscreen |

The tool checks the model over Wi-Fi before it changes anything there, and refuses anything but the gen 1.

## What you get

| | Stock | After |
|---|---|---|
| Screen | Google's clock face | Your Home Assistant dashboard, with [one made for this screen](https://github.com/TRusselo/lenovo-clock-dashboard) (HACS) |
| Assistant | Google, in the cloud | Home Assistant voice, through Kiosk Satellite. Google's is off |
| Music | Cast | Music Assistant (Sendspin), volume buttons work; cast to it with [Casting Helper](#extra-casting-to-the-clock) |
| Clock | Wrong after DST rule changes | Current time zone data installed; dashboards: a fixed-offset zone ([how](docs/TIMEZONES.md)) |
| Brightness | Automatic | Automatic (light sensor) |
| Gestures | — | Taps, slams, shakes, cover and tilts run actions, with [Lenovo Clock Touch](#extra-touch-and-motion-gestures) |
| Keyboard | None | Simple Keyboard, for typing on the screen |
| Root | No | Magisk |
| Updates | Google's | Blocked; Kiosk Satellite updates itself |
| Google | Everything | Off: Assistant, Cast, check-ins |

## What you need

- The clock, and its round barrel-plug power supply: the clock runs on that, not on USB
- A **USB A-to-A cable**: a plug like the computer end of a normal USB cable at *both* ends, wired straight
  through, with no chip in the middle (not a "data transfer" or "bridge" cable). USB 2 or USB 3 both work
  ([what it looks like](docs/GUIDE.md#the-usb-cable))
- A Windows, macOS or Linux computer with about 20 GB free
- Your Wi-Fi: the clock booted and connected to it (set it up with the Google Home app), or your Wi-Fi name
  and password to type into the tool. The first thing it asks is which
- Home Assistant
- About an hour and a quarter; most of it is waiting (the backup alone is about 35 minutes)

## Quick start

You don't need a GitHub account, and you don't need to know any code. You'll type one command.

**1. Download the program for your computer.** One click; it's always the newest version.

| Your computer | Download |
|---|---|
| Windows 10 or 11 | [lck-windows-x86_64.zip](https://github.com/TRusselo/lenovo-clock-ha-kiosk/releases/latest/download/lck-windows-x86_64.zip) |
| Mac with an M1 chip or newer | [lck-macos-arm64.zip](https://github.com/TRusselo/lenovo-clock-ha-kiosk/releases/latest/download/lck-macos-arm64.zip) |
| Linux PC | [lck-linux-x86_64.zip](https://github.com/TRusselo/lenovo-clock-ha-kiosk/releases/latest/download/lck-linux-x86_64.zip) |

**2. Unzip it** into a folder of its own. Your downloads and the clock's backup will be saved there too.

**3. Open a terminal in that folder.** A terminal is the text window where you type commands:
- **Windows:** open the folder, click the address bar at the top, type `cmd`, press Enter.
- **Mac:** open Terminal, type `cd ` (with a space), drag the folder onto the window, press Return.
- **Linux:** right-click in the folder and choose **Open Terminal Here**.

**4. Type the command** and press Enter:
- Windows: `lck\lck setup`
- Mac: `xattr -dr com.apple.quarantine lck` first, then `sudo ./lck/lck setup`. The first command stops macOS
  blocking the program ([more](docs/MACOS.md#if-macos-blocks-the-program)). A Mac needs `sudo` for every `lck`
  command: it asks for the Mac's password ([why](docs/MACOS.md#4-run-it)).
- Linux: `./lck/lck setup`

**5. Do what it says.** It tells you each time it needs you: which buttons to hold on the clock, what to set up on
its screen, and when to press Enter. That's it. If it stops for any reason, type the same command again and it
carries on where it left off.

<img width="600" alt="The setup screen: every step listed, the current one highlighted, and a yellow box saying what to do on the clock" src="assets/images/setup-screen.png" />

Yellow means it's your turn: something to do on the clock, or a question to answer. Red only shows when something
went wrong.

Each system has a one-time extra step: USB drivers on Windows, Homebrew's libusb on a Mac, a USB permission on
Linux. Everything else comes in the zip. The full guides walk you through it:
[Windows](docs/WINDOWS.md) · [Mac](docs/MACOS.md) · [Linux](docs/LINUX.md). Every page, in the order you'll need
them: [the guide](docs/GUIDE.md).

> [!NOTE]
> Built and tested end to end on **Linux**, on the author's clock. Testers have since converted clocks on
> **Windows 11**, **macOS** and **Linux** ([their reports](https://github.com/TRusselo/lenovo-clock-ha-kiosk/issues?q=is%3Aissue)). USB differs from one computer
> to the next, so your mileage may vary: if you try it, please say how it went, whether it worked or not.

### Words you'll see

- **Terminal:** the text window where you type the command.
- **BROM mode and fastboot mode:** special ways the clock can start, for backing up and installing. You get to them
  by holding volume buttons while plugging in the power; the tool tells you which ones. **The screen stays dark in
  both**, which is normal. If you see the clock face, it started normally instead: unplug and try again.
- **Slot A and slot B:** the clock has two copies of its system. The tool puts the clock's own stock software on
  slot A and leaves slot B alone, as a fallback.
- **adb over Wi-Fi:** how the tool talks to the clock once Android is running. The clock's USB port can't do it.
- **The backup:** a copy of the clock's whole disk, saved as one zip file. The setup is built from it, and it's
  the only way back, so keep it safe.

### Questions, problems, or it worked?

[Open an issue](../../issues), or ask in the Smart Display project's
[Home Assistant Community thread](https://community.home-assistant.io/t/lenovo-smart-display-8-as-a-de-googled-ha-dashboard-running-kiosk-satellite-w-assist-working-testers-wanted/1033810).
Say how far it got, and copy the last few lines the tool printed.

### For tinkerers

Run it from source with your own Python 3.10+: [docs/PYTHON.md](docs/PYTHON.md). Do every step by hand, or point an AI agent at it: [devices/cube/README.md](devices/cube/README.md) has each step
with the check that proves it worked (agents: start with [AGENTS.md](AGENTS.md)). What was learned about the clock,
observed versus guessed: [docs/findings/NOTES.md](docs/findings/NOTES.md).

## Extra: a dashboard made for the clock

[Lenovo Clock Dashboard](https://github.com/TRusselo/lenovo-clock-dashboard) is a Home Assistant dashboard sized for the clock's 4" screen: a big clock with
the next alarm and weather, your rooms, the clock's music player, and screen controls. It finds the clock by
itself and uses built-in cards only. It's optional: the clock shows any dashboard you pick.

<img width="400" alt="The dashboard's Home view on the clock: the time, the date, the weather, the room's light and fan, the clock's player and the screensaver" src="assets/images/dashboard-home.jpg" />

More views and screenshots: [the dashboard's repository](https://github.com/TRusselo/lenovo-clock-dashboard).

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=TRusselo&repository=lenovo-clock-dashboard&category=plugin)

**Quick start:**
1. Click the button above. It opens the dashboard in the Marketplace (Home Assistant 2026.11 and later) or HACS
   (older versions). Choose **Download**, then reload your browser.
2. In Home Assistant, go to **Settings > Dashboards > Add dashboard** and pick **Kiosk Clock**. If it isn't
   offered, make an empty dashboard, open **⋮ > Edit dashboard > ⋮ > Raw configuration editor**, and replace
   everything with:

   ```yaml
   strategy:
     type: custom:kiosk-clock
   ```

3. In Kiosk Satellite on the clock, pick the new dashboard.

Options, installing by hand, and questions about the dashboard: [its own repository](https://github.com/TRusselo/lenovo-clock-dashboard).

## Extra: casting to the clock

[Casting Helper](https://github.com/TRusselo/kiosk-satellite-casting-helper) is a Kiosk Satellite plugin: phones
and computers on the same network see the clock in their apps' cast button, and video and music play full screen
over the dashboard. Setup installs it.

**Clock set up before setup installed it from GitHub?** Install it with this button, from a browser on the same
network as the clock, and choose **Trust and install**. Installed this way, Kiosk Satellite offers each new
version by itself. A copy that setup installed as a ZIP gets no updates, and Kiosk Satellite can't replace it from
the button: uninstall it in Plugin Manager first (that deletes its settings).

[![Install in Kiosk Satellite](https://kiosksatellite.com/img/badges/plugin-add.svg)](https://kiosksatellite.com/redirect/plugin/?repository=TRusselo/kiosk-satellite-casting-helper)

Link: <https://kiosksatellite.com/redirect/plugin/?repository=TRusselo/kiosk-satellite-casting-helper>

More: [Casting Helper in the guide](docs/GUIDE.md#casting-helper).

## Extra: touch and motion gestures

[Lenovo Clock Touch](https://github.com/TRusselo/lenovo-clock-touch) is a Kiosk Satellite plugin that reads the
clock's accelerometer: single, double and triple taps on the top, a slam, a shake, and laying the clock face
down or on a side become Kiosk Satellite gesture triggers, and it can turn the screen when the clock is stood on
a side. Setup installs it, and allows Kiosk Satellite root in Magisk, which the plugin needs.

**Clock set up before setup added it?** Install it with this button, from a browser on the same network as the
clock. It opens the plugin in your clock's Kiosk Satellite: choose **Trust and install**, then switch it on in
Plugin Manager. Installed this way, Kiosk Satellite offers each new version by itself.

[![Install in Kiosk Satellite](https://kiosksatellite.com/img/badges/plugin-add.svg)](https://kiosksatellite.com/redirect/plugin/?repository=TRusselo/lenovo-clock-touch)

Link: <https://kiosksatellite.com/redirect/plugin/?repository=TRusselo/lenovo-clock-touch>

Then allow Kiosk Satellite in Magisk (Magisk, Superuser, + (add), Kiosk Satellite): without it, only plain taps
work. [The plugin's page](https://github.com/TRusselo/lenovo-clock-touch#enabling-root-su) shows how to reach
Magisk from Kiosk Satellite. Give the gestures actions in Kiosk Satellite: **Settings > Gestures > Add Gesture >
Plugin Trigger**.

## How it works

Unlike the Smart Display, there's no leaked debug build for the clock, and its USB port can't do adb under
Android. So the tool:
- **downloads everything it needs from the original sources** and checks each file against a pinned checksum;
- **backs up the whole clock first**, in BROM mode, with [mtkclient](https://github.com/bkerler/mtkclient);
- **unlocks the bootloader and verified boot**, which wipes the clock's user data;
- **rebuilds slot A from the backup:** the clock's own stock software, and its own user data, edited on the
  computer so adb over Wi-Fi comes up with your computer's key, and Google's updates pointed nowhere;
- **finishes over Wi-Fi:** root with Magisk, then Google off (hiding Cast for good needs root), a keyboard, and
  Kiosk Satellite;
- **tells you exactly which buttons to hold, and when to let go.** The screen stays dark in those modes, so the
  tool shows which mode the clock is in;
- **waits as long as you need,** and when the clock drops out during a step over Wi-Fi, waits for it and does that
  step again;
- **can stop and pick up again.** Run the same command again to continue where it stopped.

Your Wi-Fi comes back from the backup (or the tool adds the one you type, which it never logs), and the Home
Assistant sign-in is done **on the clock itself** or in a browser at an address the tool shows you.

**To make another backup** at any time, in the same folder: `lck\lck backup --name clock-later` on Windows, or
`./lck/lck backup --name clock-later` on Linux (`sudo ./lck/lck …` on a Mac).
**To change the clock's Wi-Fi** (a new network or password): `lck wifi`, explained in the
[guide](docs/GUIDE.md#changing-the-clocks-wi-fi).
**To go back** to a backup: `lck\lck restore backup\clock.zip` on Windows, or `./lck/lck restore backup/clock.zip`
on Linux (with `sudo` in front on a Mac). It checks the
backup is from this clock, then writes it back in BROM mode. It takes about 20 minutes. A backup only restores to
the clock it came from. The bootloader stays unlocked; stock starts fine that way. **Never use the clock's own
factory reset to go back:** done while online, it unlinks the clock from your Google account, which no restore can
undo.

## Credits

> [!IMPORTANT]
> **This is built on other people's work.**
> - **kortregt:** [lenovo-smart-clock-linux](https://github.com/kortregt/lenovo-smart-clock-linux): the unlock and
>   backup procedure, and the hardware notes.
> - **joserodpt:** [lenovo-cd24501f-research](https://github.com/joserodpt/lenovo-cd24501f-research): offline
>   userdata provisioning with `debugfs`.
> - **deadman96385:** the AVB unlock credentials, kernel source and firmware dump.
> - **untocodes:** [lenovo-cube-hacking](https://github.com/untocodes/lenovo-cube-hacking) notes (UART, USB, AVB).
> - **S7ruc7ureV01d:** [lenovo-smart-clock-lineage](https://github.com/S7ruc7ureV01d/lenovo-smart-clock-lineage):
>   the LK fastboot workaround (`fbmulti.py`, `sparsesplit.py`) and the boot-chain findings.
> - **bkerler:** [mtkclient](https://github.com/bkerler/mtkclient).
> - **topjohnwu:** [Magisk](https://github.com/topjohnwu/Magisk).
> - **rkkr:** [Simple Keyboard](https://github.com/rkkr/simple-keyboard).
> - **jxlarrea:** [Kiosk Satellite](https://github.com/jxlarrea/kiosk-satellite).
>
> This repo doesn't host firmware, credentials or third-party tools. The tool downloads them at run time from their
> own sources; [`manifest.json`](manifest.json) pins each one.

## Licence

MIT, for this repository's own code and docs ([LICENSE](LICENSE)). Downloaded components keep their own terms.
