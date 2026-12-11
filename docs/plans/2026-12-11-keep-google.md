# Lenovo Smart Clock fork: Home Assistant kiosk *and* Google Assistant voice

Upstream: https://github.com/TRusselo/lenovo-clock-ha-kiosk (cloned read-only in `upstream/`, at 2731374).
Our clock: CD-24501F, on the home network, converted with v0.1.8.

## Goal

Keep everything the mod gives (root, Kiosk Satellite showing the HA dashboard, Wi-Fi adb, blocked OTA,
tzdata, keyboard). Also keep **"Hey Google"**: the clock hears it, answers by voice and carries out the
request (lights, timers, questions).

## How upstream removes Google (`lck/system.py`, step 13 `degoogle`)

| What | How | Effect on voice |
|---|---|---|
| `com.google.assistant.core` | `pm disable-user` | **This is Google Assistant** (hotword, speech, actions). It is the main reason voice is lost |
| `com.google.assistant.launcher` | `pm disable-user` | Google's clock-face home screen. Assistant may need it to show answers on the screen |
| `com.google.android.things.checkin` and `customcheckin` | `pm disable-user` | Device check-in. Assistant's device login probably depends on it (**guess**) |
| `com.google.android.apps.mediashell` (Cast) | Magisk `post-fs-data.d/hide-cast.sh` bind-mounts an empty folder over `/oem/app/...mediashell` | Unknown whether Assistant needs it. It used about 594 MB of the 1 GB RAM when it crash-looped on unlinked clocks |

Other steps that only exist because Google is gone:
- **Step 10, VolKeys:** `sparrow.oem` (Lenovo's Things app) passes the volume-button presses *only to assistant.core*. With
  Assistant back, the buttons should work natively, and VolKeys would then give double steps.
- **Step 17, mic gain +24 dB:** Kiosk Satellite's wake word needed it once "Google's own processing is gone".
- **Step 18, Casting Helper:** a Cast receiver inside Kiosk Satellite. It would clash with the real Cast if we keep mediashell.

## The hard constraints

1. **The mic: only one app can record at a time on Android 8.1.** Concurrent capture arrived in Android 10.
   If Kiosk Satellite's wake word, its ambient-noise sensor or its Assist pipeline holds the mic, Google's
   hotword hears nothing (or the reverse). **Google gets the mic. Kiosk Satellite's voice is switched off.**
   HA voice then goes through Google ("Hey Google, turn on the kitchen light"), with HA exposed to Google Home.
2. **RAM: 1 GB.** Stock Google (Assistant and maybe Cast) plus Kiosk Satellite's WebView dashboard has never
   been measured together. Upstream saw WebView, then Kiosk Satellite, killed when Cast bloated.
3. **The screen: Kiosk Satellite is device owner and the HOME app.** Google's answer cards may not show over it.
   A voice-only answer is acceptable; cards are a bonus.
4. **Updates must stay blocked** (`none-channel` in misc). Re-enabling check-in must not bring OTA back.
   Watch `update_engine_client --show_channel`. **Never** change the channel without `--nopowerwash`.
5. **Never** disable `sparrow.oem`, factory reset, or flash lk/preloader/seccfg/nvram (from upstream AGENTS.md).

## Phase 0: get the clock back (needs you)

- [ ] Why is the clock offline since 10 Dec 16:38? (Unplugged? Moved to another network? Restored to stock?)
- [ ] Where is the backup zip (`backup/clock.zip`) and the `lck` folder on the laptop? It is the only way back.
- [ ] Is Home Assistant linked to Google Home (Nabu Casa, Google Assistant on)? Is the clock still in your
      Google Home app? Assistant can only control HA devices through that link.
- [ ] Give this box adb access: from the laptop (its key is already on the clock), append the other computer's
      `~/.android/adbkey.pub` to `/data/misc/adb/adb_keys` with `su`.

## Phase 1: experiment by hand on the converted clock (no flashing, each step reversible)

Before starting: a fresh `lck backup --name clock-before-google` from the laptop (about 35 min, BROM).
Record before and after every step: `dumpsys meminfo` (total/free), `pidof` for each Google package, the
update channel, and a screenshot.

1. **Free the mic:** in Kiosk Satellite (`http://<clock-ip>:2324`), turn off its wake word, its voice
   satellite and its ambient-noise sensor. Read the exact settings keys from `GET /api/settings`, then set them over
   the remote admin, like upstream's `set_mic_gain`.
2. **Profile A, Cast stays hidden:** `pm enable` for assistant.core, assistant.launcher, checkin and
   customcheckin. Restart. Test: "Hey Google, what time is it", "...set a timer for 1 minute", "...turn
   on <an HA light>". Also test the volume keys (one step per press?) and the mute slider.
3. **If Assistant is silent or broken in A, try profile B, with Cast back:** move `hide-cast.sh` aside, `pm enable mediashell`, restart.
   Watch whether Cast's setup or "Updating 0%" screens pop over Kiosk Satellite, and check RAM.
4. **The launcher:** try A or B with `assistant.launcher` disabled again. Does Assistant still answer, and
   does Kiosk Satellite stay in front more reliably?
5. **VolKeys:** if the native keys work, remove the `lck-volkeys` Magisk module and recheck.
6. **Soak for 48 h:** Kiosk Satellite never killed, dashboard alive, "Hey Google" works after 24 h (when
   its login renews), channel still `none-channel`, free RAM over about 80 MB.

**Decision gate:** pick the smallest working set (A or B, launcher on or off, check-in on or off). Write each result into
`NOTES.md`, marked **Observed** or **Guess** as upstream does.

Undo everything in Phase 1: put back `hide-cast.sh`, `pm disable-user` the same packages, and restore the
Kiosk Satellite settings. The worst case is `lck restore`.

## Phase 2: the fork (code)

Fork `TRusselo/lenovo-clock-ha-kiosk` to `appriocoles/lenovo-clock-ha-kiosk`, branch `keep-google`.
Repo rules: TDD (`python -m pytest -q`), every command through `ctx.runner`, no hardware in tests.

- `lck setup --keep-google` (saved in progress state, so reruns remember it):
  - `system.py`: a `KEEP_GOOGLE` set with the winning profile. `DegoogleStep` disables only what that profile
    allows. `done()` and the restart checks change to match. The Cast hide script only goes in for profile A.
  - `plan.py`: skip VolumeKeysStep and Casting Helper when native keys and Cast work.
  - `kiosk.py`: `SettingsStep` turns Kiosk Satellite's voice and mic off instead of setting +24 dB.
  - `verify`: assistant.core running, `sparrow.oem` running, Kiosk Satellite HOME and device owner, KS mic off,
    `none-channel`.
- **`lck google on|off`** for clocks already converted (ours): it switches between the two states over
  Wi-Fi adb with root, with no flashing. This is the main thing we use.
- Docs: a README row, a manual step "13b keep Google", and NOTES findings.
- Release builds: upstream's `.github/workflows/release.yml` builds the Windows zip, so the laptop can run it.
- Optional later: offer the change upstream as a PR (ask TRusselo first in issue #5).

## Phase 3: apply and document

- Run `lck google on` (or the setup steps) on our clock. Then a final backup.
- HA: remove or disable the clock's now-unused Assist satellite entities (`select.clock_wake_word*`,
  `assist_satellite`). Keep the `esphome.ks_clock_*` actions, which the flash and alert automations use.
- Log the change in `docs/home-assistant.md` and a memory note.

## Risks

- Assistant may refuse to work on a "tampered" device: unlocked bootloader, Magisk, Cast hidden. Not seen
  reported either way. Phase 1 tells us cheaply.
- Google keeps removing features from these clocks; Assistant on it can be switched off server-side at any time.
- RAM: if profile B is needed, the dashboard may get killed. Mitigations: a lighter dashboard, Kiosk Satellite's
  own watchdog, and a Magisk `service.sh` that kills the Cast preload loop.
