"""lck google on|off: Google Assistant back on a converted clock, with the HA kiosk kept.

On Android 8.1 only one app can record at a time, so Kiosk Satellite's voice goes off whenever Google's is on."""
from __future__ import annotations

import base64
import hashlib
import hmac

import pytest

from lck import clock, google, system
from lck.runner import Result
from tests.fakes import FakeRunner, FakeUI
from tests.test_clock_tool import ctx_for

BASE = ("-s", "10.0.0.7:5555")
SECRET = "signing-secret"
PASSWORD = "hunter2-admin"


def _prefs(voice: bool) -> Result:
    return Result(0, '<map>\n<string name="flutter.ks.remote.password">' + PASSWORD + "</string>\n"
                     '<string name="flutter.ks.secret.remote_auth">' + SECRET + "</string>\n"
                     f'<boolean name="flutter.ks.voice.enabled" value="{str(voice).lower()}" />\n</map>\n')


def _restrictions(disabled) -> Result:
    return Result(0, "".join(f'<pkg name="{p}" enabled="{3 if p in disabled else 1}" />'
                             for p in [*google.ASSISTANT, system.CAST]))


class FakeHttp:
    """Kiosk Satellite's settings API: PATCH stores, GET lists every setting as {key, value}."""
    def __init__(self, voice=True, sticks=True):
        self.patches, self.sticks = [], sticks
        self.values = {k: voice for k in google.VOICE_KEYS}

    def patch(self, url, json=None, headers=None, timeout=None):
        self.patches.append((url, json, headers))
        if self.sticks:
            self.values.update(json)
        return _Resp({"rejected": []})

    def get(self, url, headers=None, timeout=None):
        return _Resp({"settings": [{"key": "audio.mic_gain_db", "value": 24},
                                   *({"key": k, "value": v} for k, v in self.values.items())]})


class _Resp:
    status_code = 200

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body

    def raise_for_status(self):
        pass


def _runner(prefs, restrictions, installed, disabled, channel="none-channel", root=True, hidden=False):
    """disabled: the packages switched off, or a list of such lists, one per look (before, after a restart)."""
    pk = lambda names: Result(0, "".join(f"package:{p}\n" for p in names))
    looks = [pk(d) for d in disabled] if disabled and isinstance(disabled[0], list) else pk(disabled)
    return FakeRunner({
        BASE + ("shell", "su", "-c", f"'test -e {system.HIDE_SCRIPT} && echo present'"):
            Result(0, "present\n" if hidden else ""),
        BASE + ("shell", "su", "-c", f"'grep -q {google.SCREEN_MODULE}/service.sh "
                                     f"/proc/$(cat {google.SCREEN_PID})/cmdline && echo running'"):
            Result(0, "running\n"),
        BASE + ("get-state",): Result(0, "device\n"),
        BASE + ("shell", "getprop", "ro.product.device"): Result(0, "mt8167s_som\n"),
        BASE + ("shell", "su", "-c", "id"): Result(0, "uid=0(root)\n") if root else Result(127, "su: not found\n"),
        BASE + ("shell", "su", "-c", f"'cat {system.RESTRICTIONS}'"): restrictions,
        BASE + ("shell", "su", "-c", f"'cat {google.kiosk.PREFS}'"): prefs,
        BASE + ("shell", "pm", "list", "packages", "--user", "0"): pk(installed),
        BASE + ("shell", "pm", "list", "packages", "-d", "--user", "0"): looks,
        BASE + ("shell", "update_engine_client", "--show_channel"): Result(0, f"Target Channel: {channel}\n"),
        BASE + ("shell", "pidof"): Result(0, "842\n"),
        BASE + ("shell", "ip", "-4", "addr", "show", "wlan0"): Result(0, "inet 10.0.0.7/24\n"),
    })


@pytest.fixture
def reboots(monkeypatch):
    seen = []
    monkeypatch.setattr(clock, "reboot", lambda ctx, why="": seen.append(why))
    monkeypatch.setattr(google, "_sleep", lambda s: None)
    return seen


def test_on_frees_the_mic_then_enables_assistant_and_restarts_once(tmp_path, reboots):
    runner = _runner([_prefs(True), _prefs(False)],
                     [_restrictions(google.ASSISTANT), _restrictions([])],
                     installed=google.ASSISTANT, disabled=[google.ASSISTANT, []])
    http, ui = FakeHttp(), FakeUI()
    google.turn_on(ctx_for(tmp_path, runner=runner, ui=ui, ip="10.0.0.7", http=http))
    (url, body, headers), = http.patches
    assert (url, body) == ("http://10.0.0.7:2324/api/settings", {"voice.enabled": False})
    payload, sig = headers["Authorization"].removeprefix("Bearer ").split(".")
    assert base64.urlsafe_b64decode(sig) == hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).digest()
    enabled = [c[-1] for c in runner.calls if c[-2:-1] == ["enable"]]
    assert enabled == google.ASSISTANT
    # The mic is freed before Google wakes up.
    first_enable = next(i for i, c in enumerate(runner.calls) if "enable" in c)
    assert any("voice.enabled" in str(p) for p in http.patches) and first_enable > 0
    assert len(reboots) == 1
    assert not any("pm enable com.google.android.apps.mediashell" in " ".join(c) for c in runner.calls)


def test_on_never_touches_lenovos_things_app():
    assert system.THINGS_APP not in google.ASSISTANT


def test_on_needs_root_and_changes_nothing_without_it(tmp_path, reboots):
    runner = _runner(_prefs(True), _restrictions(google.ASSISTANT), installed=google.ASSISTANT,
                     disabled=google.ASSISTANT, root=False)
    http = FakeHttp()
    with pytest.raises(clock.SetupFailed, match="root"):
        google.turn_on(ctx_for(tmp_path, runner=runner, ip="10.0.0.7", http=http))
    assert http.patches == [] and reboots == []
    assert not any("enable" in c for c in runner.calls)


def test_on_stops_if_updates_are_no_longer_blocked(tmp_path, reboots):
    # Check-in comes back on with Assistant: it must not point the clock at Google's updates again.
    runner = _runner([_prefs(True), _prefs(False)], [_restrictions(google.ASSISTANT), _restrictions([])],
                     installed=google.ASSISTANT, disabled=[], channel="stable-channel")
    with pytest.raises(clock.SetupFailed, match="none-channel"):
        google.turn_on(ctx_for(tmp_path, runner=runner, ip="10.0.0.7", http=FakeHttp()))


def test_on_brings_a_hidden_cast_back_assistant_runs_inside_it(tmp_path, reboots):
    # 2026-12-11: with Cast hidden, assistant.core logged "Cast APK was not found" every 5 s and never listened.
    runner = _runner([_prefs(True), _prefs(False)], [_restrictions(google.ASSISTANT), _restrictions([])],
                     installed=[*google.ASSISTANT, system.CAST], disabled=[google.ASSISTANT, [system.CAST]],
                     hidden=True)
    ui = FakeUI()
    google.turn_on(ctx_for(tmp_path, runner=runner, ui=ui, ip="10.0.0.7", http=FakeHttp()))
    assert any("Google Home" in l for l in ui.lines)       # Cast's data went with the hiding: pair again
    moved = [c[-1] for c in runner.calls if c[-3:-1] == ["su", "-c"] and "mv " in c[-1]]
    assert moved == [f"'mv {system.HIDE_SCRIPT} {google.HIDE_OFF}'"]
    assert ["enable", system.CAST] == [c for c in runner.calls if c[-1] == system.CAST][-1][-2:]
    assert len(reboots) == 1


def test_off_puts_back_what_the_setup_left(tmp_path, reboots):
    runner = _runner([_prefs(False), _prefs(True)], [_restrictions([]), _restrictions(google.ASSISTANT)],
                     installed=google.ASSISTANT, disabled=google.ASSISTANT)
    runner.responses[BASE + ("shell", "su", "-c", f"'test -e {google.HIDE_OFF} && echo present'")] = \
        Result(0, "present\n")
    http = FakeHttp(voice=False)
    google.turn_off(ctx_for(tmp_path, runner=runner, ip="10.0.0.7", http=http))
    disabled = [c[-1] for c in runner.calls if "disable-user" in c]
    assert disabled == google.ASSISTANT
    assert any(c[-1] == f"'mv {google.HIDE_OFF} {system.HIDE_SCRIPT}'" for c in runner.calls)
    assert http.patches[0][1] == {"voice.enabled": True}
    assert len(reboots) == 1


def test_secrets_never_reach_a_command_line_or_the_screen(tmp_path, reboots):
    runner = _runner([_prefs(True), _prefs(False)], [_restrictions(google.ASSISTANT), _restrictions([])],
                     installed=google.ASSISTANT, disabled=[google.ASSISTANT, []])
    ui = FakeUI()
    google.turn_on(ctx_for(tmp_path, runner=runner, ui=ui, ip="10.0.0.7", http=FakeHttp()))
    for secret in (SECRET, PASSWORD):
        assert not any(secret in " ".join(c) for c in runner.calls)
        assert not any(secret in l for l in ui.lines)
    reads = [i for i, c in enumerate(runner.calls) if any(google.kiosk.PREFS in a for a in c)]
    assert reads and all(runner.log_flags[i] is False for i in reads)


def test_the_command_line_takes_on_and_off():
    from lck.cli import _parser
    a = _parser().parse_args(["google", "on", "--ip", "10.0.0.7", "--with-cast"])
    assert (a.command, a.state, a.ip, a.with_cast) == ("google", "on", "10.0.0.7", True)
    assert _parser().parse_args(["google", "off"]).state == "off"
    with pytest.raises(SystemExit):
        _parser().parse_args(["google", "maybe"])


def test_status_reads_only(tmp_path):
    runner = _runner(_prefs(False), _restrictions([]), installed=google.ASSISTANT, disabled=[])
    runner.responses[BASE + ("shell", "cat", "/proc/meminfo")] = Result(0, "MemAvailable:     516116 kB\n")
    ui = FakeUI()
    r = google.status(ctx_for(tmp_path, runner=runner, ui=ui, ip="10.0.0.7", http=FakeHttp(voice=False)))
    assert r["update channel"] == "none-channel" and r["free RAM"] == "504 MB"
    assert r["Kiosk Satellite voice.enabled"] == "off" and r["Kiosk Satellite wake_word.enabled"] == "off"
    assert r["com.google.assistant.core"] == "on, running"
    assert r[system.CAST] == "not installed, running" or r[system.CAST].startswith("not installed")
    changing = ("enable", "disable-user", "reboot", "mv", "settings")
    assert not any(w in c for c in runner.calls for w in changing)
    assert not any(SECRET in l for l in ui.lines)


def test_on_stops_before_touching_google_if_kiosk_satellite_keeps_its_mic(tmp_path, reboots):
    runner = _runner(_prefs(True), _restrictions(google.ASSISTANT), installed=google.ASSISTANT,
                     disabled=google.ASSISTANT)
    with pytest.raises(clock.SetupFailed, match="didn't stick"):
        google.turn_on(ctx_for(tmp_path, runner=runner, ip="10.0.0.7", http=FakeHttp(sticks=False)))
    assert not any("enable" in c for c in runner.calls) and reboots == []


def test_the_parked_hide_script_is_outside_magisks_boot_folder():
    # Magisk runs every executable file in post-fs-data.d, whatever its name.
    folder = system.HIDE_SCRIPT.rsplit("/", 1)[0]
    assert not google.HIDE_OFF.startswith(folder + "/")


def test_the_screen_helper_script_reaches_the_clock_byte_for_byte_and_names_both_apps(tmp_path, reboots):
    runner = _runner(_prefs(False), _restrictions([]), installed=google.ASSISTANT, disabled=[])
    google.install_screen_helper(ctx_for(tmp_path, runner=runner, ip="10.0.0.7"))
    script = (tmp_path / "work" / "lck-assistant-screen" / "service.sh").read_bytes()
    assert script == google.SCREEN_SERVICE.encode() and b"\r" not in script
    assert google.LAUNCHER in google.SCREEN_SERVICE and "me.jxl.kiosk_satellite/.HomeAlias" in google.SCREEN_SERVICE
    assert "Conversation turn started" in google.SCREEN_SERVICE


def test_off_removes_the_screen_helper(tmp_path, reboots):
    runner = _runner([_prefs(False), _prefs(True)], [_restrictions([]), _restrictions(google.ASSISTANT)],
                     installed=google.ASSISTANT, disabled=google.ASSISTANT)
    google.turn_off(ctx_for(tmp_path, runner=runner, ip="10.0.0.7", http=FakeHttp(voice=False)))
    assert any(f"rm -rf {google.SCREEN_MODULE}" in c[-1] for c in runner.calls)


def test_after_a_restart_the_helper_puts_kiosk_satellite_in_front_of_googles_clock_face():
    # Android Things opened AssistantLauncherActivity over the HOME app at boot (2026-12-11).
    boot = google.SCREEN_SERVICE.split("LINGER=")[0]
    assert "sys.boot_completed" in boot and "am start -n me.jxl.kiosk_satellite/.HomeAlias" in boot


def test_silent_background_turns_dont_flip_the_screen():
    # "Ignoring conversation turn with closed mic" came with active/inactive every few minutes, no wake word.
    s = google.SCREEN_SERVICE
    assert "OnVoiceInteractionChange active" not in s
    assert "Ignoring conversation turn" not in s.split("loop()")[1].split("esac")[0]
    assert '[ "$(cat $SHOWN)" = 1 ] || continue' in s     # back to Kiosk Satellite only if the helper left it
