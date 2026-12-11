"""Setup with Google Assistant kept (the owner's design, 2026-12-11): ask before the clock is touched; when kept,
Cast is never hidden, so its data, and with it the Google Home pairing carried over from the backup, survives."""
from __future__ import annotations

import json

import pytest

from lck import clock, google, kiosk, plugin, system
from lck.runner import Result
from lck.steps import _load, _save
from tests.fakes import FakeRunner, FakeUI
from tests.test_clock_tool import ctx_for
from tests.test_google import BASE, FakeHttp, _prefs, _restrictions, _runner


def test_the_question_takes_keep_or_off_and_explains_the_pairing(tmp_path):
    ui = FakeUI(["maybe", "keep", "yes"])
    assert system.ask_keep_google(ctx_for(tmp_path, ui=ui)) is True
    text = " ".join(ui.lines)
    assert "Google Home" in text and "Hey Google" in text and "Secure DNS" in text
    assert system.ask_keep_google(ctx_for(tmp_path, ui=FakeUI(["off"]))) is False


def test_keeping_google_on_a_clock_not_paired_yet_stops_before_anything_changes(tmp_path):
    with pytest.raises(clock.SetupFailed, match="Google Home"):
        system.ask_keep_google(ctx_for(tmp_path, ui=FakeUI(["keep", "no"])))


def test_the_answer_is_saved_with_the_progress(tmp_path):
    c = ctx_for(tmp_path, keep_google=True)
    _save(c, ["prerequisites"])
    assert json.loads((c.paths.progress / "clock.json").read_text())["keep_google"] is True
    c2 = ctx_for(tmp_path)
    _load(c2)
    assert c2.state["keep_google"] is True


def _keep_runner(installed, disabled):
    return _runner(_prefs(False), _restrictions([]), installed=installed, disabled=disabled)


def test_kept_google_is_never_switched_off_and_cast_never_hidden(tmp_path, monkeypatch):
    reboots = []
    monkeypatch.setattr(clock, "reboot", lambda ctx, why="": reboots.append(why))
    runner = _keep_runner(installed=[*google.ASSISTANT, system.CAST], disabled=[])
    step = system.DegoogleStep()
    ctx = ctx_for(tmp_path, runner=runner, ip="10.0.0.7", keep_google=True)
    assert step.done(ctx)
    step.run(ctx)
    calls = [" ".join(c) for c in runner.calls]
    assert not any("disable-user" in c or "hide-cast" in c and "cp " in c for c in calls)
    assert reboots == []                               # nothing to change, no restart


def test_kept_google_turns_back_on_what_an_earlier_run_switched_off(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "reboot", lambda ctx, why="": None)
    monkeypatch.setattr(google, "_sleep", lambda s: None)
    runner = _keep_runner(installed=[*google.ASSISTANT, system.CAST], disabled=[google.ASSISTANT, google.ASSISTANT, []])
    ctx = ctx_for(tmp_path, runner=runner, ip="10.0.0.7", keep_google=True)
    assert not system.DegoogleStep().done(ctx)
    system.DegoogleStep().run(ctx)
    assert [c[-1] for c in runner.calls if c[-2:-1] == ["enable"]] == google.ASSISTANT


def test_casting_helper_is_skipped_when_the_real_cast_stays(tmp_path):
    runner = FakeRunner()
    plugin.PluginStep().run(ctx_for(tmp_path, runner=runner, ip="10.0.0.7", keep_google=True))
    assert runner.calls == []


def test_kiosk_settings_switch_its_voice_off_instead_of_the_mic_gain(tmp_path):
    runner = _runner(_prefs(False), _restrictions([]), installed=[], disabled=[])
    runner.responses[BASE + ("shell", "cmd", "package", "resolve-activity")] = Result(
        0, "me.jxl.kiosk_satellite/.MainActivity\n")
    http = FakeHttp(voice=True)
    ctx = ctx_for(tmp_path, runner=runner, ip="10.0.0.7", http=http, keep_google=True)
    step = kiosk.SettingsStep()
    assert not step.done(ctx)
    step.run(ctx)
    assert [p[1] for p in http.patches] == [{"voice.enabled": False}]
    assert step.done(ctx)


def test_with_google_kept_the_volume_helper_is_skipped_and_switched_off(tmp_path, monkeypatch):
    # Assistant handles the buttons again: VolKeys on top made every press two steps (2026-12-11).
    from lck import volkeys
    runner = FakeRunner()
    ctx = ctx_for(tmp_path, runner=runner, ip="10.0.0.7", keep_google=True)
    assert volkeys.VolumeKeysStep().done(ctx)
    volkeys.VolumeKeysStep().run(ctx)
    assert runner.calls == []
    runner = _keep_runner(installed=[*google.ASSISTANT, system.CAST], disabled=[])
    google.keep(ctx_for(tmp_path, runner=runner, ip="10.0.0.7"))
    off = [c[-1] for c in runner.calls if google.VOLKEYS_OFF in c[-1]]
    assert off and "VolKey[s]" in off[0]
