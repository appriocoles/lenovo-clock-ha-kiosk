"""lck google on|off: Google Assistant back on a converted clock, the Home Assistant kiosk kept.

Android 8.1 lets only one app record at a time (shared capture came in Android 10). So Google's voice and
Kiosk Satellite's voice can't both listen: `on` switches Kiosk Satellite's voice off first, then lets
Google's apps run again; `off` undoes it. Kiosk Satellite stays device owner and home screen either way.

Cast stays hidden unless asked for (--with-cast): whether Assistant needs it on this clock is still
being found out (see the keep-google plan under docs, plans).
"""
from __future__ import annotations

import re
import time

from lck import clock, kiosk, plugin, system
from lck.clock import SetupFailed, shell, su

# The four the degoogle step switches off. Never Lenovo's Things app (system.THINGS_APP).
ASSISTANT = list(system.DISABLE)
# Out of post-fs-data.d: Magisk runs every executable file there, whatever its name (a ".off" copy
# left there still hid Cast, 2026-12-11).
HIDE_OFF = "/data/adb/hide-cast.sh.off"
# Kiosk Satellite's Voice Satellite opens the mic; off while Google has it. Its wake word setting is shown too, but
# not switched: Kiosk Satellite accepts wake_word.enabled=false and still reports true, and with the Voice Satellite
# off only Cast records (dumpsys media.audio_policy, 2026-12-11). Read back through the API, not the prefs file: a
# setting left at its default isn't in that file at all.
VOICE_KEY = "voice.enabled"
VOICE_KEYS = (VOICE_KEY, "wake_word.enabled")
_sleep = time.sleep


def _api(ctx):
    secret = plugin._secret(ctx)
    if not secret:
        raise SetupFailed("Couldn't sign in to Kiosk Satellite's remote admin. Nothing was changed.")
    ip = clock.wifi_ip(ctx) or ctx.state.get("ip")
    return (f"http://{ip}:{plugin.PORT}/api/settings",
            {"Authorization": "Bearer " + plugin.token(secret)})


def kiosk_voice(ctx) -> dict:
    """The current value of each VOICE_KEYS setting."""
    url, headers = _api(ctx)
    r = kiosk._http(ctx).get(url, headers=headers, timeout=30)
    r.raise_for_status()
    return {s["key"]: s.get("value") for s in r.json().get("settings", []) if s.get("key") in VOICE_KEYS}


def set_kiosk_voice(ctx, on: bool) -> None:
    """Kiosk Satellite's voice and wake word, through its remote admin, as kiosk.set_mic_gain does."""
    url, headers = _api(ctx)
    r = kiosk._http(ctx).patch(url, json={VOICE_KEY: on}, headers=headers, timeout=30)
    r.raise_for_status()
    rejected = r.json().get("rejected") or []
    if rejected:
        raise SetupFailed(f"Kiosk Satellite rejected settings: {', '.join(rejected)}")
    if kiosk_voice(ctx).get(VOICE_KEY) is not on:
        raise SetupFailed("Kiosk Satellite accepted the voice setting but it didn't stick.")
    ctx.ui.say(f"Kiosk Satellite's voice is {'on' if on else 'off'}.")


def _wait_saved(ctx, packages, disabled: bool, timeout=45) -> bool:
    """Android writes package states to storage 5 to 10 s after `pm` answers; a restart before that loses
    them (e2e run 4). Same wait as system.wait_saved, either way round."""
    end = time.monotonic() + timeout
    with ctx.ui.busy("Waiting for Android to save the changes"):
        while True:
            xml = clock.su(ctx, f"cat {system.RESTRICTIONS}", check=False)
            off = {p for p in packages if re.search(rf'<pkg name="{re.escape(p)}"[^>]*enabled="3"', xml)}
            if (off == set(packages)) if disabled else not off:
                return True
            if time.monotonic() > end:
                return False
            _sleep(2)


def _require_root(ctx) -> None:
    clock.require_clock(ctx)
    if not clock.has_root(ctx):
        raise SetupFailed("This needs root (Magisk), and adb doesn't have it. Nothing was changed.")


# With Assistant back, Lenovo's Things app hands the volume buttons to it again, and the VolKeys module (step 10)
# made every press two steps (the owner, 2026-12-11). Magisk's own switch: a "disable" file in the module folder.
# The [s] keeps pkill's pattern from matching the shell that runs it (it killed its own su shell).
VOLKEYS_OFF = "/data/adb/modules/lck-volkeys/disable"


def volkeys_off(ctx) -> None:
    su(ctx, f"[ -d /data/adb/modules/lck-volkeys ] && touch {VOLKEYS_OFF}; "
            "pkill -f 'lck-volkey[s]/service.sh'; pkill -f 'ks.VolKey[s]'", check=False)


def volkeys_on(ctx) -> None:
    su(ctx, f"rm -f {VOLKEYS_OFF}; [ -f /data/adb/modules/lck-volkeys/service.sh ] && "
            "setsid sh /data/adb/modules/lck-volkeys/service.sh </dev/null >/dev/null 2>&1 &", check=False)


def keep(ctx) -> None:
    """Google's apps on and Cast not hidden (a clock set up with Google kept needs nothing changed), then the
    Assistant screen helper. Restarts only if something had been switched off."""
    disabled = system._packages(ctx, "-d")
    off = [p for p in ASSISTANT if p in disabled]
    hidden = "present" in su(ctx, f"test -e {system.HIDE_SCRIPT} && echo present", check=False)
    for p in off:
        shell(ctx, "pm", "enable", p, check=False)
    if hidden:
        # Out of post-fs-data.d: Magisk runs every executable file there, whatever its name.
        su(ctx, f"mv {system.HIDE_SCRIPT} {HIDE_OFF}", check=False)
    if off or hidden:
        if not _wait_saved(ctx, off, disabled=False):
            ctx.ui.say("Android hasn't saved every change yet; restarting anyway, and checking after.")
        clock.reboot(ctx, why="the clock to restart with Google Assistant on")
        if system.CAST in system._packages(ctx, "-d") or hidden:
            shell(ctx, "pm", "enable", system.CAST, check=False)
        if hidden:
            ctx.ui.say("Cast was hidden, and Android deleted its data then: the clock has to be set up again in "
                       "the Google Home app (switch the phone's Secure DNS off while doing it).")
    if "none-channel" not in system.channel(ctx):
        raise SetupFailed("Google's updates aren't blocked any more (the update channel isn't none-channel). "
                          "Run lck google off now, and report this with the log.")
    volkeys_off(ctx)
    install_screen_helper(ctx)


def turn_on(ctx, cast: bool = True) -> None:
    """cast is kept for the --with-cast flag: Assistant runs inside Cast, so Cast always comes back now."""
    _require_root(ctx)
    set_kiosk_voice(ctx, False)          # the mic is Google's from here
    keep(ctx)
    if "none-channel" not in system.channel(ctx):
        raise SetupFailed("Google's updates aren't blocked any more (the update channel isn't none-channel). "
                          "Run lck google off now, and report this with the log.")
    if "com.google.assistant.core" in system._packages(ctx, "-d"):
        raise SetupFailed("Google Assistant is still switched off after the restart.")
    ctx.ui.say("Google Assistant is on. Try \"Hey Google, what time is it?\". Kiosk Satellite still shows "
               "the dashboard, with its own voice off.")


def turn_off(ctx) -> None:
    _require_root(ctx)
    remove_screen_helper(ctx)
    volkeys_on(ctx)
    installed = system._packages(ctx)
    for p in [*ASSISTANT, system.CAST]:
        if p in installed:
            shell(ctx, "pm", "disable-user", "--user", "0", p, check=False)
    if "present" in su(ctx, f"test -e {HIDE_OFF} && echo present", check=False):
        su(ctx, f"mv {HIDE_OFF} {system.HIDE_SCRIPT}")
    if not _wait_saved(ctx, [p for p in ASSISTANT if p in installed], disabled=True):
        ctx.ui.say("Android hasn't saved every change yet; restarting anyway, and checking after.")
    set_kiosk_voice(ctx, True)
    clock.reboot(ctx, why="the clock to restart with Google Assistant off")
    back = [p for p in ASSISTANT if p in system._packages(ctx) and p not in system._packages(ctx, "-d")]
    if back:
        raise SetupFailed(f"{', '.join(back)} came back on after the restart.")
    ctx.ui.say("Google Assistant is off, and Kiosk Satellite's voice is back on.")


def status(ctx) -> dict:
    """Read-only: what's on, what's running, free RAM, the update channel. Changes nothing."""
    clock.require_clock(ctx)
    installed, disabled = system._packages(ctx), system._packages(ctx, "-d")
    apps = {}
    for p in [*ASSISTANT, system.CAST, system.THINGS_APP, kiosk.PKG]:
        state = "not installed" if p not in installed else ("off" if p in disabled else "on")
        running = bool(shell(ctx, "pidof", p, check=False).strip())
        apps[p] = state + (", running" if running else "")
    mem = shell(ctx, "cat", "/proc/meminfo", check=False)
    m = re.search(r"MemAvailable:\s+(\d+)", mem)
    report = {
        "update channel": system.channel(ctx).rsplit(" ", 1)[-1] or "?",
        "free RAM": f"{int(m.group(1)) // 1024} MB" if m else "?",
        **{f"Kiosk Satellite {k}": {True: "on", False: "off"}.get(v, "?") for k, v in kiosk_voice(ctx).items()},
        "Kiosk Satellite home screen": "yes" if kiosk.home_app(ctx).startswith(kiosk.PKG + "/") else "no",
        **apps,
    }
    for k, v in report.items():
        ctx.ui.say(f"{k}: {v}")
    return report


# Google's listening screen (the black screen and coloured bars) and its answer cards are drawn only in its own
# clock face (assistant.launcher). Behind Kiosk Satellite, Assistant answered by voice with no screen, and Cast
# crashed on each "Hey Google" ("Can not perform this action after onSaveInstanceState", 2026-12-11). This Magisk
# module watches Assistant's log: when a real turn starts (mic open) it brings the clock face forward, and LINGER
# seconds after the last "inactive" (follow-up questions cancel the wait) it brings Kiosk Satellite back.
SCREEN_MODULE = "/data/adb/modules/lck-assistant-screen"
SCREEN_TMP = "/data/local/tmp/lck-assistant-screen"
LAUNCHER = "com.google.assistant.launcher/com.google.assistant.surfaces.clock.launcher.AssistantLauncherActivity"
SCREEN_PROP = ("id=lck-assistant-screen\nname=Assistant screen (lck)\nversion=3\nversionCode=3\nauthor=lck\n"
               "description=Shows Google Assistant's screen over Kiosk Satellite while it listens and answers.\n")
SCREEN_PID = "/dev/lck-assistant-screen.pid"
SCREEN_SERVICE = f"""#!/system/bin/sh
# lck: Google Assistant's screen over Kiosk Satellite (lck/google.py). Magisk runs this at every start.
PIDF={SCREEN_PID}
if [ -f $PIDF ] && grep -q lck-assistant-screen /proc/$(cat $PIDF)/cmdline 2>/dev/null; then exit 0; fi
echo $$ > $PIDF
until [ "$(getprop sys.boot_completed)" = "1" ]; do sleep 2; done
# At boot Android Things opens Google's clock face (IOT_LAUNCHER) in front of the HOME app (2026-12-11): put
# Kiosk Satellite in front once Assistant has settled, and again a little later in case Google's screen won.
( for d in 15 30; do sleep $d; am start -n {kiosk.PKG}/.HomeAlias >/dev/null 2>&1; done ) &
LINGER=6
GEN=/dev/lck-assistant-screen.gen
SHOWN=/dev/lck-assistant-screen.shown
echo 0 > $GEN; echo 0 > $SHOWN
# Real turns only: Assistant also runs silent turns every few minutes ("Ignoring conversation turn with closed mic",
# then active/inactive within a second), which flipped the screen with no wake word (2026-12-11).
loop() {{
  logcat -T 1 -s chromium:I | while read -r l; do
    case "$l" in
      *"OnConversationTurnStarted] Conversation turn started"*)
        echo $(( $(cat $GEN) + 1 )) > $GEN
        [ "$(cat $SHOWN)" = 1 ] || {{ echo 1 > $SHOWN; am start -n {LAUNCHER} >/dev/null 2>&1; }} ;;
      *"OnVoiceInteractionChange inactive"*)
        [ "$(cat $SHOWN)" = 1 ] || continue
        g=$(( $(cat $GEN) + 1 )); echo $g > $GEN
        ( sleep $LINGER; [ "$(cat $GEN)" = "$g" ] && echo 0 > $SHOWN &&
          am start -n {kiosk.PKG}/.HomeAlias >/dev/null 2>&1 ) & ;;
    esac
  done
}}
while true; do
  loop
  sleep 5
done
"""


def screen_helper_running(ctx) -> bool:
    """From the helper's own pid file, not ps: right after the install, Magisk's log of the install command
    (which names the module) was still in ps, and a ps match said "running" for a helper never started."""
    out = su(ctx, f"grep -q {SCREEN_MODULE}/service.sh /proc/$(cat {SCREEN_PID})/cmdline && echo running",
             check=False)
    return "running" in out


def install_screen_helper(ctx, sleep=time.sleep) -> None:
    from pathlib import Path
    folder = ctx.paths.root / "work" / "lck-assistant-screen"
    folder.mkdir(parents=True, exist_ok=True)
    # As bytes: LF line ends whatever the computer (a CRLF script fails on Android).
    (folder / "service.sh").write_bytes(SCREEN_SERVICE.encode())
    (folder / "module.prop").write_bytes(SCREEN_PROP.encode())
    clock.adb(ctx, "push", folder / "service.sh", SCREEN_TMP + ".sh", timeout=60)
    clock.adb(ctx, "push", folder / "module.prop", SCREEN_TMP + ".prop", timeout=60)
    su(ctx, f"mkdir -p {SCREEN_MODULE} && cp {SCREEN_TMP}.sh {SCREEN_MODULE}/service.sh && "
            f"cp {SCREEN_TMP}.prop {SCREEN_MODULE}/module.prop && chmod 755 {SCREEN_MODULE}/service.sh && "
            f"chmod 644 {SCREEN_MODULE}/module.prop && rm {SCREEN_TMP}.sh {SCREEN_TMP}.prop")
    if not screen_helper_running(ctx):
        su(ctx, f"setsid sh {SCREEN_MODULE}/service.sh </dev/null >/dev/null 2>&1 &", check=False)
        for _ in range(10):
            if screen_helper_running(ctx):
                break
            sleep(2)
        else:
            raise SetupFailed("The Assistant screen helper didn't start.")
    ctx.ui.say("Google's listening screen now shows over Kiosk Satellite while Assistant talks.")


def remove_screen_helper(ctx) -> None:
    su(ctx, f"pkill -f {SCREEN_MODULE}/service.sh; rm -rf {SCREEN_MODULE}", check=False)
