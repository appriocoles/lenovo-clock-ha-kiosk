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
HIDE_OFF = system.HIDE_SCRIPT + ".off"
VOICE_KEY = "voice.enabled"
_sleep = time.sleep


def _voice(xml: str) -> bool | None:
    m = re.search(r'name="flutter\.ks\.voice\.enabled" value="(true|false)"', xml)
    return None if not m else m.group(1) == "true"


def set_kiosk_voice(ctx, on: bool) -> None:
    """Kiosk Satellite's voice (wake word and Assist), through its remote admin, as kiosk.set_mic_gain does."""
    secret = plugin._secret(ctx)
    if not secret:
        raise SetupFailed("Couldn't sign in to Kiosk Satellite to change its voice setting. Nothing else was "
                          "changed.")
    ip = clock.wifi_ip(ctx) or ctx.state.get("ip")
    r = kiosk._http(ctx).patch(f"http://{ip}:{plugin.PORT}/api/settings", json={VOICE_KEY: on},
                               headers={"Authorization": "Bearer " + plugin.token(secret)}, timeout=30)
    r.raise_for_status()
    rejected = r.json().get("rejected") or []
    if rejected:
        raise SetupFailed(f"Kiosk Satellite rejected settings: {', '.join(rejected)}")
    if _voice(kiosk._prefs(ctx)) is not on:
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


def turn_on(ctx, cast: bool = False) -> None:
    _require_root(ctx)
    set_kiosk_voice(ctx, False)          # the mic is Google's from here
    for p in ASSISTANT:
        shell(ctx, "pm", "enable", p, check=False)
    if cast:
        su(ctx, f"mv {system.HIDE_SCRIPT} {HIDE_OFF}", check=False)
    if not _wait_saved(ctx, ASSISTANT, disabled=False):
        ctx.ui.say("Android hasn't saved every change yet; restarting anyway, and checking after.")
    clock.reboot(ctx, why="the clock to restart with Google Assistant on")
    if cast:
        shell(ctx, "pm", "enable", system.CAST, check=False)
    if "none-channel" not in system.channel(ctx):
        raise SetupFailed("Google's updates aren't blocked any more (the update channel isn't none-channel). "
                          "Run lck google off now, and report this with the log.")
    if "com.google.assistant.core" in system._packages(ctx, "-d"):
        raise SetupFailed("Google Assistant is still switched off after the restart.")
    ctx.ui.say("Google Assistant is on. Try \"Hey Google, what time is it?\". Kiosk Satellite still shows "
               "the dashboard, with its own voice off.")


def turn_off(ctx) -> None:
    _require_root(ctx)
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
        "Kiosk Satellite voice": {True: "on", False: "off", None: "?"}[_voice(kiosk._prefs(ctx))],
        "Kiosk Satellite home screen": "yes" if kiosk.home_app(ctx).startswith(kiosk.PKG + "/") else "no",
        **apps,
    }
    for k, v in report.items():
        ctx.ui.say(f"{k}: {v}")
    return report
