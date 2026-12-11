"""Steps 11 to 13: Kiosk Satellite. Install the newest release (verified), grant
what it needs, make it device owner, then walk the person through its setup
on the clock.

The app's settings file is never edited: rewriting it drops its SELinux
categories and the app falls back to its setup wizard. Settings go through the
app's remote admin instead, with a token signed the way Casting Helper's step
signs one (lck/plugin.py), so no admin password is asked or read. The file is
only read with root, for the mic gain and that signing secret, and its
contents are never logged.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import shlex
import time
from pathlib import Path

import requests

from lck import clock, doc
from lck.runner import stop
from lck.apkcert import check as check_cert
from lck.clock import adb, shell
from lck.steps import Step
from lck.ui import choose

PKG = "me.jxl.kiosk_satellite"
ADMIN = f"{PKG}/.KioskAdminReceiver"
# Signing certificate of jxlarrea's releases (also pinned by echo-dot-assist).
KS_CERT_SHA256 = "2a77134ce11f65ba9d08bed669fdcb742a25633c5665a6135aeca30040b068fc"
RELEASES = "https://api.github.com/repos/jxlarrea/kiosk-satellite/releases/latest"
PREFS = f"/data/data/{PKG}/shared_prefs/FlutterSharedPreferences.xml"
# The clock's mic chip (a TI ADC on I2C bus 1) runs at 0 dB, and Google's own processing is gone. At Kiosk
# Satellite's default people had to stand a foot away and raise their voice; +24 dB hears normal speech
# across a room, peaking near -20 dB (2026-11-23).
MIC_GAIN_DB = 24
GRANTS = [
    ["appops", "set", PKG, "REQUEST_INSTALL_PACKAGES", "allow"],
    ["appops", "set", PKG, "WRITE_SETTINGS", "allow"],
    ["appops", "set", PKG, "SYSTEM_ALERT_WINDOW", "allow"],
    ["appops", "set", PKG, "GET_USAGE_STATS", "allow"],
    ["dumpsys", "deviceidle", "whitelist", f"+{PKG}"],
    ["cmd", "notification", "allow_listener", f"{PKG}/.MediaSessionListener"],
    ["dpm", "set-active-admin", ADMIN],
]


class KioskError(Exception):
    pass


def _rate_limited(r) -> None:
    headers = getattr(r, "headers", None) or {}
    if getattr(r, "status_code", 200) in (403, 429) and headers.get("X-RateLimit-Remaining") == "0":
        when = ""
        if str(headers.get("X-RateLimit-Reset", "")).isdigit():
            when = " after " + datetime.datetime.fromtimestamp(int(headers["X-RateLimit-Reset"])).strftime("%H:%M")
        raise KioskError("GitHub is limiting lookups from your internet connection right now. It allows "
                         "60 an hour, shared by every device on your network. Run the same command "
                         f"again{when}. Or reach GitHub from another address: turn a VPN on or off, or "
                         "change its location (a shared VPN address often has the 60 used up already). Or set "
                         "GITHUB_TOKEN to a GitHub token: " + doc("docs/LINUX.md", "If GitHub limits lookups") + ".")


def _headers() -> dict:
    """GitHub allows 60 anonymous lookups an hour, shared by everyone on the network (e2e run 2
    hit it). A token in GITHUB_TOKEN lifts that; it's only sent to GitHub's API."""
    import os
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def latest_release(http) -> tuple[str, str, str]:
    r = http.get(RELEASES, timeout=30, headers=_headers())
    _rate_limited(r)
    r.raise_for_status()
    for a in r.json().get("assets", []):
        if "armeabi-v7a" in a["name"] and a["name"].endswith(".apk"):
            digest = a.get("digest") or ""
            if not digest.startswith("sha256:"):
                raise KioskError("The Kiosk Satellite release has no published checksum.")
            return a["browser_download_url"], digest.split(":", 1)[1], a["name"]
    raise KioskError("The newest Kiosk Satellite release has no armeabi-v7a APK.")


def verify_apk(path: Path, sha256: str, cert: str) -> None:
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != sha256:
        raise KioskError("The Kiosk Satellite download doesn't match its published checksum.")
    check_cert(str(path), cert)


def _http(ctx):
    return ctx.state.get("http") or requests


def fetch_apk(ctx) -> Path:
    """The newest Kiosk Satellite APK, checked. The release lookup is saved in
    the workdir, so a rerun doesn't ask GitHub again."""
    folder = ctx.paths.cache / "kiosk"
    folder.mkdir(parents=True, exist_ok=True)
    saved = folder / "release.json"
    cert = ctx.state.get("ks_cert", KS_CERT_SHA256)
    if saved.exists():
        rel = json.loads(saved.read_text(encoding="utf-8"))
        dest = folder / rel["name"]
        if dest.exists():
            try:
                verify_apk(dest, rel["sha256"], cert)
                return dest
            except Exception:
                dest.unlink(missing_ok=True)
    http = _http(ctx)
    url, sha, name = latest_release(http)
    saved.write_text(json.dumps({"url": url, "sha256": sha, "name": name}), encoding="utf-8", newline="\n")
    dest = folder / name
    with http.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    try:
        verify_apk(dest, sha, cert)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return dest


REMOTE_APK = "/data/local/tmp/kiosk-satellite.apk"


def push_with_progress(ctx, local: Path, remote: str, text: str, sleep=time.sleep) -> None:
    """adb push in the background, with a bar from the file's size on the clock (e2e run 4: the
    ~100 MB copy over Wi-Fi is the slow part, and showed only a time)."""
    total = Path(local).stat().st_size
    log = ctx.paths.root / "work" / "push-output.txt"
    log.parent.mkdir(parents=True, exist_ok=True)
    proc = ctx.runner.spawn([ctx.state["tools"].adb, "-s", clock.address(ctx), "push", local, remote],
                            out_file=log)
    try:
        with ctx.ui.busy(text) as job:
            while proc.poll() is None:
                got = shell(ctx, "stat", "-c", "%s", remote, check=False, timeout=15).strip()
                if got.isdigit():
                    done = min(int(got), total)
                    job.note(f"{done >> 20} of {total >> 20} MB", done, total)
                sleep(2)
    except BaseException:
        stop(proc)
        ctx.runner.finished(proc)
        raise
    out = ctx.runner.finished(proc)
    if proc.returncode != 0:
        raise KioskError("Copying Kiosk Satellite to the clock stopped: " + (out.strip().splitlines() or ["?"])[-1])


class InstallStep(Step):
    name = "kiosk-install"
    title = "Install Kiosk Satellite"
    recover = staticmethod(clock.recover_if_lost)   # lost the clock: wait, then start again

    def done(self, ctx) -> bool:
        return "package:" in shell(ctx, "pm", "path", PKG, check=False)

    def run(self, ctx) -> None:
        clock.require_clock(ctx)
        dest = fetch_apk(ctx)
        push_with_progress(ctx, dest, REMOTE_APK, "Copying Kiosk Satellite to the clock over Wi-Fi")
        with ctx.ui.busy("Installing Kiosk Satellite"):
            r = shell(ctx, "pm", "install", "-r", "-g", REMOTE_APK, check=False, timeout=600)
            shell(ctx, "rm", "-f", REMOTE_APK, check=False)
        if "Success" not in r and not self.done(ctx):
            raise KioskError("Kiosk Satellite didn't install. The log has Android's reason.")
        if not self.done(ctx):
            raise KioskError("Kiosk Satellite didn't install. The log has Android's reason.")


def is_device_owner(ctx) -> bool:
    """Device owner implies an active device admin: it's what lets Kiosk
    Satellite update itself silently and keep the home screen."""
    out = shell(ctx, "dumpsys", "device_policy", check=False)
    return "Device Owner" in out and PKG in out.split("Device Owner", 1)[1][:400]


class GrantsStep(Step):
    name = "kiosk-grants"
    title = "Give Kiosk Satellite its permissions and make it device owner"
    recover = staticmethod(clock.recover_if_lost)   # lost the clock: wait, then start again

    def done(self, ctx) -> bool:
        return is_device_owner(ctx) and "allow" in shell(
            ctx, "appops", "get", PKG, "REQUEST_INSTALL_PACKAGES", check=False)

    def run(self, ctx) -> None:
        clock.require_clock(ctx)
        for g in GRANTS:
            shell(ctx, *g)
        if not is_device_owner(ctx):
            shell(ctx, "dpm", "set-device-owner", ADMIN)
        if not self.done(ctx):
            raise KioskError("Kiosk Satellite isn't device owner. That needs a clock with no Google account "
                             "on it; please report this, with the log.")


def home_app(ctx) -> str:
    out = shell(ctx, "cmd", "package", "resolve-activity", "--brief", "-a", "android.intent.action.MAIN",
                "-c", "android.intent.category.HOME", check=False)
    lines = [l.strip() for l in out.splitlines() if "/" in l]
    return lines[-1] if lines else ""


def _prefs(ctx) -> str:
    # Holds the Home Assistant token and the remote admin secrets: read with root, its output never logged.
    return adb(ctx, "shell", "su", "-c", shlex.quote(f"cat {PREFS}"), check=False, log_output=False).out


def _mic_gain(xml: str) -> int | None:
    m = re.search(r'name="flutter\.ks\.audio\.mic_gain_db" value="(-?\d+)"', xml)
    return int(m.group(1)) if m else None


def set_mic_gain(ctx) -> None:
    """Kiosk Satellite's mic gain, through its remote admin on the clock's Wi-Fi address."""
    from lck import plugin
    secret = plugin._secret(ctx)
    if not secret:
        raise KioskError("Couldn't sign in to Kiosk Satellite to set its mic gain. Please report this, with "
                         "the log.")
    ip = clock.wifi_ip(ctx) or ctx.state.get("ip")
    r = _http(ctx).patch(f"http://{ip}:{plugin.PORT}/api/settings", json={"audio.mic_gain_db": MIC_GAIN_DB},
                         headers={"Authorization": "Bearer " + plugin.token(secret)}, timeout=30)
    r.raise_for_status()
    rejected = r.json().get("rejected") or []
    if rejected:
        raise KioskError(f"Kiosk Satellite rejected settings: {', '.join(rejected)}")
    if _mic_gain(_prefs(ctx)) != MIC_GAIN_DB:
        raise KioskError("Kiosk Satellite accepted the mic gain but it didn't stick. Please report this, "
                         "with the log.")
    ctx.ui.say(f"Kiosk Satellite's mic gain is +{MIC_GAIN_DB} dB.")


class SettingsStep(Step):
    name = "kiosk-settings"
    title = "Set up Kiosk Satellite on the clock"
    recover = staticmethod(clock.recover_if_lost)   # lost the clock: wait, then start again

    def done(self, ctx) -> bool:
        if ctx.state.get("keep_google"):
            from lck import google
            return self._home(ctx) and google.kiosk_voice(ctx).get(google.VOICE_KEY) is False
        return self._home(ctx) and _mic_gain(_prefs(ctx)) == MIC_GAIN_DB

    @staticmethod
    def _home(ctx) -> bool:
        return home_app(ctx).startswith(PKG + "/")

    def run(self, ctx) -> None:
        clock.require_clock(ctx)
        if not self._home(ctx):       # a clock set up before the mic gain only needs the gain
            self._wizard(ctx)
        if ctx.state.get("keep_google"):
            from lck import google
            google.set_kiosk_voice(ctx, False)    # the mic is Google's: one recorder at a time on Android 8.1
        else:
            set_mic_gain(ctx)

    def _wizard(self, ctx) -> None:
        shell(ctx, "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1", check=False)
        ctx.ui.physical("Kiosk Satellite is open on the clock. Go through its setup pages: a name and an "
                        "admin password, your Home Assistant address and sign-in, the dashboard to show, "
                        "and the voice options. If you have a Kiosk Satellite settings export from another "
                        "device, you can import it instead of filling these in. Permissions are already done by this tool, so on the last "
                        "page just press Finish. Then, in its settings:\n"
                        "  1. Turn on \"Act as the home screen\"\n"
                        "  2. Turn on forced landscape, if the screen is sideways")
        ip = clock.wifi_ip(ctx) or ctx.state.get("ip")
        if ip:
            # The address on a line of its own, so terminals make it clickable.
            ctx.ui.say("Easier in a browser, for typing your Home Assistant address and token:\n"
                       f"  http://{ip}:2324")
        ctx.ui.alert("NOT DONE YET! After you press FINISH and turn on \"Act as the home screen\", come back "
                     "here and press Enter.")
        while True:
            if choose(ctx.ui, "Press Enter here once that's done, or type stop: ", "stop"):
                raise KioskError("Stopped before Kiosk Satellite's setup was finished. Finish it on the "
                                 "clock, then run the same command again.")
            if self._home(ctx):
                break
            ctx.ui.say("Kiosk Satellite isn't the home screen yet. In its settings, turn on \"Act as the home "
                       "screen\", then press Enter here.")
        ctx.ui.say("Kiosk Satellite is the clock's home screen.")
