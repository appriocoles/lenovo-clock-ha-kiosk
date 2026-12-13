# Findings: Lenovo Smart Clock gen 1 (CD-24501F, "cube")

Evidence labels: **Observed** (read on a real clock or its backup), **Reported** (someone else's write-up),
**Guess** (not yet checked).

## The device

- MediaTek MT8167S (LK reports MT8167A), 4× Cortex-A35, 1 GB RAM, 8 GB eMMC (Hynix H8G4a2), 480×800 panel
  shown landscape. Android Things 8.1, **32-bit userspace** on a 64-bit 4.4.95 kernel. **Observed.**
- `ro.treble.enabled=false`, no VNDK, monolithic sepolicy: **no GSIs.** **Observed.**
- The USB-A port's data uses the USB 2 pins; the extra USB 3 pins carry the SoC's UART console. **Reported**
  (untocodes: 1.8 V, 921600 baud) and from the person; the voltage has to be checked before connecting anything.
- USB-A port is host-only under Android (OTG ID pulled low): **no USB adb.** Since observed (e2e run 2, with
  root): with the cable that carried fastboot minutes earlier, Android's device controller reports `not attached`
  and the kernel logs `usb_state<DISCONNECTED>` every 5 s, while `sys.usb.config=adb`. Fastboot, BROM and the preloader
  switch it to device mode. **Reported** (joserodpt, kortregt), consistent with what we saw.
- Lenovo's Things app (`com.google.android.things.sparrow.oem`, in `/oem/app`) drives the amp, mic ADC, volume
  keys, mute slider and light sensor through the Things peripheral API. **Reported** (S7ruc7ureV01d).

## Partitions and slots

- A/B, system-as-root, no recovery partition. `system` 512 MiB, `vendor` 64 MiB, `oem` 500 MiB per slot.
  `userdata` is the last partition: **0x13fe56e00 bytes, not a multiple of 4 KiB** (1,310,294 whole blocks).
  img2simg rounds up, which would write 512 bytes into the backup GPT. Truncate first. **Observed.**
- `lk`, `tee` and `oem_bootloader` are identical on both slots. **Observed** on one clock.
- Stock slots on one clock: A = `OIMJ.201212.001`, B = `OIMK.211005.001`. **Observed.**
- **The unlock wipes userdata** (it read back all zeros). Stock fstab has no `formattable`, so a zeroed
  userdata isn't reformatted on boot. **Observed** (zeros); the boot behaviour is a **Guess**, not tested.

## misc

- `0x800`: libavb `AvbABData` (`\0AB0`, big-endian CRC32 over 28 bytes). **Observed.**
- `0x820`: `update_channel[128]` of `bootloader_message_ab`. Android Things' `update_engine` reads its target
  channel here; empty means `ro.update.default_channel` (`stable-channel`). Writing `none-channel` there
  offline: `update_engine` logged "Running from channel none-channel". **Observed.**
- After the first good boot, `update_engine` logged "Marking booted slot as good". **Observed.**

## OTA

- Google's update server was still answering the clock on 2026-11-06 (`update_engine` prefs). An A/B update
  installs to the **other** slot. **Observed.** Block it before the clock ever gets network.

## userdata provisioning

- Stock userdata is plaintext ext4 and needs `e2fsck -fy` (journal replay) before `debugfs` reads it.
  **Observed.**
- Injected, with owners and SELinux labels copied from stock (labels are NUL-terminated):
  `adb_enabled=1` in `system/users/0/settings_global.xml`, `property/persist.adb.tcp.port=5555`,
  `property/persist.sys.usb.config=adb`, `property/persist.sys.disable_rescue=true`, `misc/adb/adb_keys`.
  adb over Wi-Fi came up with the injected key, no prompt. **Observed.**
- `persist.sys.disable_rescue`: Cast (`mediashell`) crash-loops on unlocked clocks (**Reported**, joserodpt).
  On a user build, RescueParty would reset settings (adb off) and then ask for a wipe. The property disables it
  (`RescueParty.isDisabled`, AOSP). **Guess** that it was needed; harmless either way.
- The saved Wi-Fi network in the backup's userdata reconnected on first boot. **Observed.**

## Software on stock

- WebView `com.android.webview` 87.0.4280.101, the only provider allowed by `config_webview_packages`, with no
  signature check. **Observed.** Renders HA fine on the Smart Display (**Reported**, lhk).
- No Google account on the clock, so `dpm set-device-owner` works. **Observed.**
- Disabled with `pm disable-user --user 0`: `com.google.android.apps.mediashell`, `com.google.assistant.launcher`,
  `com.google.assistant.core`, `com.google.android.things.checkin`, `com.google.android.things.customcheckin`.
  `sparrow.oem` kept running afterwards. **Observed.**
- **Disabled persistent apps still start at boot.** `mediashell` and `assistant.core` came back after a reboot
  with `enabled=3`, and `am force-stop` can't stop them as `shell`. `mediashell` grew to ~594 MB PSS
  (Cast preloading app `2DB7CC49` in a loop), leaving ~118 MB; WebView renderers and then Kiosk Satellite were
  killed. `pm uninstall -k --user 0` works as `shell` (installed=false). `pm hide` needs `MANAGE_USERS`
  (refused). **Observed.**
- **Correction (e2e run 2, 2026-11-16): the user-0 uninstall of Cast alone doesn't last.** It answers `Success`,
  but after every restart Cast is installed for user 0 again (`installed=true`, read before and after two
  restarts). **The order seems to matter:** on the first clock Cast was `disable-user`'d first (04:17), the clock
  restarted, then it was uninstalled for user 0 (05:00), and it stayed gone through every restart after
  (`cast-gone` at 06:23, after the Magisk flashes). **But e2e run 3 (2026-11-16) did exactly that order on the
  same clock** (disable, restart, uninstall, restart) and Cast was back after the last restart. So the order isn't
  what kept it off on the first clock; what did is unknown. **Observed.** Android Things seems to reinstall the `/oem` apps
  for user 0 at boot (**Guess**: the log doesn't say why). `pm disable` as root doesn't stop it either
  (persistent: started at boot anyway). **What works, observed:** a Magisk `post-fs-data.d` script that
  bind-mounts an empty folder over `/oem/app/com.google.android.apps.mediashell`. After a restart Cast isn't
  listed or running, `sparrow.oem` runs, about 257 MB RAM free. Again in run 3. It's the only thing seen to keep
  Cast off on every try, so the tool uses it directly, and root comes before the degoogle step.
- Light sensor works under Kiosk Satellite with `sparrow.oem` running: no bootfix needed. Kiosk Satellite comes
  up rotated wrong; its forced-landscape setting fixes it. **Observed** (by the person).
- **Correction ([issue 2](https://github.com/TRusselo/lenovo-clock-ha-kiosk/issues/2), 2026-11-22): the volume
  keys don't work on a converted clock.** The earlier "volume keys work" was the manual setup of 2026-11-13, before
  Cast was hidden; the end-to-end runs never pressed them. `sparrow.oem` reads the two GPIOs but only hands the
  presses to registered Google listeners, and the one that registers (`com.google.assistant.core`) is disabled.
  **Observed** (decompiled `sparrow.oem`, and a tester's clock). The tool now installs the Smart Display's VolKeys
  helper as a Magisk module (step 10 of the [manual](../../devices/cube/README.md)). Tested on several clocks.

## Time zones

- Stock `persist.sys.timezone` on one clock was `Etc/GMT+6` (fixed UTC−6). WebView carries its own ICU time-zone
  data, so a named zone whose rules changed after the WebView build stays wrong in dashboards. A fixed-offset
  zone (`Etc/GMT+6`, `America/Regina`) avoids stale DST rules in both Android and WebView. **Guess** for the
  clock; same reasoning as the Smart Display's finding.

## Keyboard

- Stock clock has no input method (`ime list -a` empty; the Smart Display's Things build ships one). Simple
  Keyboard 149 installs and `ime enable`/`ime set` work as `shell`. **Observed.**

## Root

- Magisk v31.1 (32-bit, minSdk 24) on the stock OIMK boot image, patched with `LEGACYSAR` (kernel
  `skip_initramfs` → `want_initramfs`) and `KEEPVERITY`: boots, `magiskd` runs as root, `magisk -v` →
  `31.1:MAGISK:R`. No fstab in the boot DTB. System untouched; Kiosk Satellite and `sparrow.oem` unaffected.
  **Observed.**
- `pm hide` needs `MANAGE_USERS` and `am force-stop` can't stop persistent apps as `shell`: root is what makes
  those possible. **Observed.**

## Mic (2026-11-23)

- Two digital mics feed a TI ADC (register map of the TLV320ADC3101) on I2C bus 1, address 0x1b. Lenovo's
  Things app resets and sets it up at boot ("Initializing microphone. ADC hardware reset complete.").
  **Observed.**
- Its digital volume is 0 dB on both channels (regs 0x53/0x54 = 0; up to +20 dB) and its AGC is off. The
  capture path (`pcm1c`, TDM in, 2 ch, 32-bit, 48 kHz) has no gain in `mixer_paths_0.xml`. Kiosk Satellite
  reports the platform's echo cancellation, noise suppression and AGC as unsupported. **Observed.**
- At Kiosk Satellite's +8 dB the wake word needed the person a foot away, speaking up. Adding 12 dB in the ADC or
  12 dB in Kiosk Satellite gave the same signal and noise (a 1 kHz tone at 10 ft), so the tool sets Kiosk
  Satellite's gain to +24 dB and leaves the ADC alone. At +24, speech from across the room peaks around −20 dB.
  **Observed.**
- The mute slider is GPIO 410 (1 = muted). **Observed.**

## Open

- Mute slider under Kiosk Satellite: untested.
- Whether LK falls back to slot B after three failed slot-A boots: untested.

## USB modes, seen from the computer

- When the clock leaves BROM or fastboot (it starts normally, or is unplugged), its device file under
  `/dev/bus/usb` goes at once. A scan that lists it and then checks its permissions can find it gone in between,
  which reads like a permission problem. Seen 2 of 3 times in e2e run 3. **Observed.**
- Holding VOLUME UP passes through BROM at 3 to 5 seconds and reaches fastboot at about 8 to 10. Letting go in
  between lets the clock start normally, and then its USB shows nothing. **Observed.**

## Settings writes

- `pm disable-user` answers at once, but `/data/system/users/0/package-restrictions.xml` gets `enabled="3"` 5 to
  10 s later (0 of 4 at +0 and +5 s, 4 of 4 at +10 s). `adb reboot` inside that window lost all four disables
  (e2e run 4). **Observed.** The tool waits for the file before restarting.

## Relocking

- Not tried. Lenovo's own unlock zip has a `Lock_batch.bat` (`fastboot oem at-lock-vboot`). The stock backup's
  `vbmeta_a`/`_b` are signed (SHA512_RSA4096) with flags 0, and its `boot_a`/`_b` are unpatched: the Smart
  Display's relock gate would pass. Left out because a failed re-unlock may not be undoable by `lck restore` if
  LK keeps the lock state where BROM writes can't reach (RPMB: **Guess**).

## From e2e run 6 (2026-11-18)

- **VOLUME UP alone reaches BROM** with mtkclient already waiting: every catch that day used it. **Observed.**
- A clock left held by a stopped mtkclient session shows `0e8d:2001`; a new session attaches to that leftover
  download agent, reads "flash size 0x0" and 0-byte files, and exits 0. Only unplugging the power frees it.
  **Observed** (twice).
- On a clock not linked to a Google account, Cast's setup screen (`CastWebContentsActivity`) opens over other apps
  within seconds; `am force-stop com.google.android.apps.mediashell` before opening an app keeps it away.
  **Observed.**
- On one person's clock (issue 10, Windows), Cast showed "Updating 0%" instead, and came back over Magisk within
  a second of every force-stop (the tool's watcher retried every few seconds for minutes). `pm disable-user --user 0
  com.google.android.apps.mediashell`, then a force-stop, kept it away until the next restart. **Observed** by the
  person; the "Updating 0%" screen was not seen on the clocks tested here, and why it showed there is a **guess**
  (Google's updates are blocked before root, so a Cast setup that wants an update first never gets one).
- `settings put system accelerometer_rotation 0` and `user_rotation 1` (adb, no root) turn the whole system to
  landscape, the right way up: Magisk came up landscape for the first time. **Observed.**
- Google's setup screen shows a line at the top, "Build=…, IP=…, Channel=…", and "Can't connect to Wi-Fi" when the
  saved network won't join. **Observed.**
- A factory reset while online unlinks the clock from Google on Google's side; a restore can't relink it.
  **Observed.**

## Keeping Google Assistant (fork, 2026-12-11)

- **Assistant needs Cast.** With `assistant.core`, `assistant.launcher`, `checkin` and `customcheckin` enabled
  again and Cast still hidden by `hide-cast.sh`, `assistant.core` logs every 5 s: `CastManagerHelper: Starting
  cast with MaxOutputVolume: 80, … AudioInputMicSensitivity: -35 …`, then `Cast APK was not found`, and retries.
  No app opens the mic (`dumpsys media.audio_flinger` lists no input thread) and "Hey Google" gets no answer.
  The voice pipeline (mic, hotword) lives in Cast's engine, so Cast must run for Assistant. **Observed.**
- With the check-ins enabled again, the update channel stayed `none-channel` after the restart. **Observed.**
- Kiosk Satellite's settings API lists `voice.enabled` (Voice Satellite) and `wake_word.enabled` (wake word,
  "keep listening in the background"); a setting at its default isn't in the prefs file. With Voice Satellite
  off, no input thread was open. **Observed.**
- Magisk runs **every executable file** in `post-fs-data.d`, not only `*.sh`: renaming `hide-cast.sh` to
  `hide-cast.sh.off` in place still hid Cast after the restart (`/proc/mounts` showed the bind mount). Park it
  outside the folder (`/data/adb/hide-cast.sh.off`). **Observed.**
- While Cast was hidden its data folder (`/data/data/com.google.android.apps.mediashell`) was gone: Android
  treats a vanished system app as removed. The Google Home link (device credentials) is likely lost with it, so
  the clock has to be set up again in the Google Home app. **Observed** (folder gone); the lost link is a **Guess**.
- **Linking again (2026-12-11):** with Cast back, the clock showed Google's setup screen (`chrome://home/home.html?setup_screen_only`, a 4-letter code, `LenovoSmartClock6917`). Google Home's setup kept failing with "connected to Ethernet" / "lost connection": the app fell back to plain HTTP on 8008, the clock stripped the Wi-Fi fields from `eureka_info` and refused `set_eureka_info` (`Access denied … (Unencrypted)`, 403). The clock side was fine throughout: 8443 answered, the device certificate chain (Lenovo → Android Things Cast Intermediate CA → Cast Root CA) is valid to 2037–2039, the device-auth signature verifies, and it isn't in the Cast CRL. It linked once the phone's **Secure DNS (Android Private DNS) was switched off** (phone on the clock's Wi-Fi, network DNS filtering also off): `linked status: LINKED`, setup state 60. So the unlocked bootloader and Magisk don't stop linking. **Observed.** Which of the two DNS changes mattered is a **Guess**: Private DNS is the likelier one (the earlier failed run already had the network filter off).
- Linked, with Kiosk Satellite as HOME: Kiosk Satellite stays in front; about 420 MB free with Cast, Assistant and the dashboard; channel still `none-channel`. **Observed.**
- **Assistant's screen:** behind Kiosk Satellite (as HOME), Assistant heard "Hey Google" and recognised the words,
  but logged `UiEventCallbackManager: RPC onDisplayEvent failed. No attached client` and ended turns with
  `FINISHED_WITHOUT_RESPONDING`: its UI client is Google's clock face, `assistant.launcher`
  (`AssistantLauncherActivity`). With the clock face opened once and Kiosk Satellite on top, it answered by voice
  but showed nothing, and Cast crashed on the next "Hey Google" (`IllegalStateException: Can not perform this action
  after onSaveInstanceState`), then said "something went wrong". A root script that brings the clock face forward on
  `OnVoiceInteractionChange active` (tag `chromium`) and Kiosk Satellite back 6 s after the last `inactive` shows
  the listening bars and answers, with no crash since. **Observed** (the owner: "working perfect").
- No start chime on "Hey Google": Google's displays play none unless "Play start sound" is on (Google Home, the
  device, Settings, Accessibility). **Reported.**
- Kiosk Satellite accepts `wake_word.enabled=false` over its API and still reports `true`; with `voice.enabled`
  false only Cast records (`dumpsys media.audio_policy`: uid of mediashell only). **Observed.**
- With Assistant back, the volume buttons work through Lenovo's Things app again, and the VolKeys module on top
  made every press two steps (the owner). The keep path switches the module off with Magisk's `disable` file.
  `pkill -f lck-volkeys/...` inside `su -c` killed its own shell (the pattern is in its command line): match
  with `lck-volkey[s]`. **Observed.**
- After a restart with Assistant kept, Android Things opened Google's clock face (`AssistantLauncherActivity`,
  `IOT_LAUNCHER`) in front of Kiosk Satellite (HOME). The screen helper now brings Kiosk Satellite forward 15 s
  and 45 s after boot: in front about 25 s after boot, and stayed. Screen helper and VolKeys-off survived the
  restart. **Observed.**
- Assistant runs silent background turns every few minutes (`Ignoring conversation turn with closed mic`, then
  `OnVoiceInteractionChange active` and `inactive` within a second), which made the first screen helper flip to
  Google's clock face and back with no wake word (the owner). The helper now starts on `Conversation turn started.`
  (only real, mic-open turns) and returns to Kiosk Satellite only if it left it. **Observed.**
- **Soak, 2026-12-11 13:13 to 12-13 13:17 (readings every 30 min, 97 rows):** while online (41 readings, 20 h,
  to 12-12 09:14) every value held: the same Kiosk Satellite, Cast and Assistant processes (no restarts), 0
  `am_crash`, screen helper running, `none-channel`, Kiosk Satellite in front, Cast setup state 60 (paired). Free
  RAM 314 MB after the restart, about 270 MB in the afternoon, a drop to 188–200 MB around 22:00 (nightly Google
  maintenance is a **Guess**), then steady at about 200–210 MB. **Observed.** From 12-12 09:44 the clock was off the
  network (56 rows offline; Home Assistant lost it at 09:38; no ARP entry, no port answering on the LAN). Cause not
  known yet: a freeze, power or Wi-Fi. **Open.**
