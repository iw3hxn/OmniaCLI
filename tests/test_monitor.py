# Copyright (C) 2026 OmniaSolutions S.n.c di Boscolo Matteo & C
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Monitoring with notices: an instance down after 3 failed checks while its
service runs, told when it goes and when it comes back; one stopped on
purpose is not down; a full disk told once a day; who is told."""

import datetime
import time

import httpx
import pytest

from omniacli import monitor as monitor_module
from omniacli.config import ConfigError, Options, Workspace, parse_notify

from .test_app import AUTH, POST, client, wait_job  # noqa: F401 - the client fixture
from .test_workspaces import post_as


class _Jobs:
    def is_busy(self, key):
        return False


@pytest.fixture
def watched(env, tmp_path, monkeypatch):
    settings = env["settings"]
    settings.options = Options(monitor_notify=["ops@acme.it"])
    settings.workspaces["acme"] = Workspace("acme", servers=["srv"], notify=["https://hooks.example.com/x"])
    states = {"srv/test": "running", "srv/production": "running"}

    async def run_state(inst):
        return states[inst.key]
    told = []

    async def send(options, recipients, subject, text, event=None, language=""):
        told.append((tuple(recipients), subject))
        return []
    monkeypatch.setattr(monitor_module.notify, "send", send)
    monkeypatch.setattr(type(settings.servers["srv"].test.plugin), "web_port", lambda self, inst: 8069)
    mon = monitor_module.Monitor(settings, _Jobs(), run_state, tmp_path / "monitor.json")
    return {"monitor": mon, "states": states, "told": told, "settings": settings}


async def test_down_and_up_again(watched, monkeypatch):
    mon, told = watched["monitor"], watched["told"]
    inst = watched["settings"].servers["srv"].test
    answers = {"ok": True}
    # a sample each check: 10 minutes apart, within the day
    clock = {"now": time.time() - 3 * 3600}

    def tick():
        clock["now"] += 600
        return clock["now"]
    monkeypatch.setattr(monitor_module.time, "time", tick)

    def handler(request):
        if not answers["ok"]:
            raise httpx.ConnectError("refused")
        return httpx.Response(200)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await mon.check_instance(client, inst)
        assert mon.view(inst.key)["state"] == "up" and mon.view(inst.key)["uptime_24h"] == 100.0
        answers["ok"] = False
        for _ in range(2):
            await mon.check_instance(client, inst)
        assert mon.view(inst.key)["state"] == "up" and told == []
        await mon.check_instance(client, inst)
        assert mon.view(inst.key)["state"] == "down"
        # the machine's and the workspace's told, once
        assert told == [(("ops@acme.it", "https://hooks.example.com/x"), "OmniaCLI " + told[0][1].split(": ", 1)[0]
                         .removeprefix("OmniaCLI ") + ": [critical] srv/test is down")]
        await mon.check_instance(client, inst)
        assert len(told) == 1
        answers["ok"] = True
        await mon.check_instance(client, inst)
        assert mon.view(inst.key)["state"] == "up" and told[-1][1].endswith("srv/test is up again")
        assert mon.view(inst.key)["uptime_24h"] == pytest.approx(100 * 2 / 6, abs=0.01)
    # kept across a restart of OmniaCLI
    mon.save()
    again = monitor_module.Monitor(watched["settings"], _Jobs(), None, mon.path)
    assert again.view(inst.key)["checks_24h"] == 6


async def test_stopped_on_purpose_is_not_down(watched):
    mon, told = watched["monitor"], watched["told"]
    inst = watched["settings"].servers["srv"].production
    watched["states"]["srv/production"] = "stopped"
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(502))) as client:
        for _ in range(4):
            await mon.check_instance(client, inst)
    assert mon.view(inst.key)["state"] == "stopped" and told == []


async def test_a_full_disk_told_once_a_day(watched, monkeypatch):
    mon, told = watched["monitor"], watched["told"]
    usage = type("U", (), {"total": 100 << 30, "free": 5 << 30, "used": 95 << 30})
    monkeypatch.setattr(monitor_module.shutil, "disk_usage", lambda path: usage)
    await mon.check_disks()
    first = len(told)
    await mon.check_disks()
    # each disk once (the backups', each storage's), not again the same day
    assert first >= 1 and len(told) == first and all("5 GB free of 100" in t[1] for t in told) and mon.problems()
    usage.free = 50 << 30
    await mon.check_disks()
    assert not mon.problems()


def test_whom_to_tell():
    assert parse_notify("a@b.it, https://x.example/h", "n") == ["a@b.it", "https://x.example/h"]
    with pytest.raises(ConfigError, match="neither"):
        parse_notify(["http://plain"], "n")
    assert monitor_module.certificate_days("nothing.invalid", port=1) is None


async def test_the_pages(client, env):
    data = (await client.get("/api/servers/srv/test/uptime", headers={"Authorization": AUTH})).json()
    assert data["state"] == "unknown"
    env["settings"].workspaces["acme"] = Workspace("acme", servers=["srv"], members={"dev": "admin"})
    # a list (a text, which a page never sends, is refused: AD-017 slice 5, the review)
    resp = await client.post("/api/workspaces/acme/notify", headers=POST, json={"notify": ["ops@acme.it"]})
    assert resp.status_code == 200 and env["settings"].workspaces["acme"].notify == ["ops@acme.it"]
    assert (await client.post("/api/workspaces/acme/notify", headers=POST, json={"notify": ["nope"]})).status_code == 400
    assert (await client.post("/api/workspaces/acme/notify", headers=POST, json={"notify": "ops@acme.it"})).status_code == 400
    body = {"shell": {"font_size": 14}, "tunnel": {"idle_hours": 4, "bind": "127.0.0.1", "ports": "18000-18099"},
            "monitor": {"notify": ["ops@acme.it"]}}
    assert (await client.post("/api/options/save", headers=POST, json=body)).status_code == 200
    assert env["settings"].options.monitor_notify == ["ops@acme.it"]
    # saved again without it: kept
    del body["monitor"]
    assert (await client.post("/api/options/save", headers=POST, json=body)).status_code == 200
    assert env["settings"].options.monitor_notify == ["ops@acme.it"]


async def test_an_instance_that_answers_asked_every_ten_minutes(watched, monkeypatch):
    """Carlo, 12/12/2026: «portalo meno spesso, ogni 10 minuti». One that answers is asked again after PROBE_EVERY;
    one that did not answer is asked at each round (a minute), so a fall is still told within minutes; one stopped on
    purpose waits PROBE_EVERY too."""
    mon = watched["monitor"]
    inst = watched["settings"].servers["srv"].test
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(monitor_module.time, "time", lambda: clock["now"])
    answers = {"ok": True}

    def handler(request):
        if not answers["ok"]:
            raise httpx.ConnectError("refused")
        return httpx.Response(200)
    assert monitor_module.PROBE_EVERY == 600 and monitor_module.EVERY == 60
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert mon.due(inst, clock["now"])  # never asked
        await mon.check_instance(client, inst)
        clock["now"] += 540
        assert not mon.due(inst, clock["now"])
        clock["now"] += 60
        assert mon.due(inst, clock["now"])
        answers["ok"] = False
        await mon.check_instance(client, inst)
        clock["now"] += 60
        assert mon.due(inst, clock["now"])  # no answer: asked again at the next round
    watched["states"]["srv/test"] = "stopped"
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        for _ in range(3):
            await mon.check_instance(client, inst)
            clock["now"] += 60
    assert mon.view(inst.key)["state"] == "stopped"
    assert not mon.due(inst, clock["now"])
    clock["now"] += 600
    assert mon.due(inst, clock["now"])


async def test_the_round_asks_only_the_instances_due(watched, monkeypatch):
    mon = watched["monitor"]
    asked = []

    async def check_instance(client, inst):
        asked.append(inst.key)
    monkeypatch.setattr(mon, "check_instance", check_instance)
    monkeypatch.setattr(mon, "due", lambda inst, now: inst.key == "srv/production")
    for name in ("check_load", "check_relays", "check_disks", "check_certificates"):
        async def nothing():
            return None
        monkeypatch.setattr(mon, name, nothing)
    monkeypatch.setattr(mon, "save", lambda: None)
    await mon.round()
    assert asked == ["srv/production"]


async def test_odoos_health_route_asked_first_the_login_page_when_it_has_none(watched, monkeypatch):
    """Carlo, 12/12/2026: «non c'è un endpoint che usa odoo per alive?». /web/health (Odoo 15 and later, no session,
    no database) with db_server_status=1; an Odoo of 14 answers 404 there: its login page, marked, and its health route
    again only after a day; a 500 of the health route (PostgreSQL not reached) is no answer."""
    mon = watched["monitor"]
    inst = watched["settings"].servers["srv"].test
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(monitor_module.time, "time", lambda: clock["now"])
    asked, answers = [], {"/web/health": 200}

    def handler(request):
        asked.append(str(request.url).removeprefix("http://127.0.0.1:8069"))
        return httpx.Response(answers.get(request.url.path, 200))
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert (await mon.probe(client, inst))[0] and asked == ["/web/health?db_server_status=1"]
        # a 500 of db_server_status (the database postgres refused to the instance's role): the login page decides
        answers["/web/health"] = 500
        asked.clear()
        assert (await mon.probe(client, inst))[0]
        assert asked == ["/web/health?db_server_status=1", f"/web/login?{monitor_module.PROBE}=1"]
        answers["/web/login"] = 500
        assert (await mon.probe(client, inst))[::2] == (False, "HTTP 500")
        answers.pop("/web/login")
        answers["/web/health"] = 404
        asked.clear()
        assert (await mon.probe(client, inst))[0]
        assert asked == ["/web/health?db_server_status=1", f"/web/login?{monitor_module.PROBE}=1"]
        asked.clear()
        clock["now"] += 3600
        await mon.probe(client, inst)
        assert asked == [f"/web/login?{monitor_module.PROBE}=1"]
        asked.clear()
        clock["now"] += 24 * 3600
        answers["/web/health"] = 200
        await mon.probe(client, inst)
        assert asked == ["/web/health?db_server_status=1"]
    # the page a template names is asked as it is (OpenERP 6.1: /web/webclient/home)
    monkeypatch.setattr(monitor_module, "probe_path", lambda inst: "/web/webclient/home")
    asked.clear()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await mon.probe(client, inst)
    assert asked == [f"/web/webclient/home?{monitor_module.PROBE}=1"]



async def test_the_checks_asked_while_it_does_not_answer_are_no_samples(watched, monkeypatch):
    """Review, 12/12/2026: the uptime and the tile «Answers» count one sample each PROBE_EVERY; the checks asked every
    minute while it does not answer move its state, never its counts. Down, then restarted (fails 0): asked again at
    the next round, not 10 minutes later."""
    mon, told = watched["monitor"], watched["told"]
    inst = watched["settings"].servers["srv"].test
    clock = {"now": time.time() - 6 * 3600}
    monkeypatch.setattr(monitor_module.time, "time", lambda: clock["now"])
    answers = {"ok": True}

    def handler(request):
        if not answers["ok"]:
            raise httpx.ConnectError("refused")
        return httpx.Response(200)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        for _ in range(5):  # 5 samples answered, 10 minutes apart
            await mon.check_instance(client, inst)
            clock["now"] += 600
        answers["ok"] = False
        for _ in range(4):  # a sample, then 3 checks a minute apart: down
            await mon.check_instance(client, inst)
            clock["now"] += 60
        assert mon.view(inst.key)["state"] == "down" and told[-1][1].endswith("srv/test is down")
        view = mon.view(inst.key)
        assert view["checks_24h"] == 6 and view["uptime_24h"] == pytest.approx(100 * 5 / 6, abs=0.01)
        # the last check is said, a sample or not
        assert view["last_check"] == datetime.datetime.fromtimestamp(int(clock["now"] - 60)).isoformat()
        # an automatic restart sets fails to 0: still down, so asked at the next round
        mon.instances[inst.key]["fails"] = 0
        assert mon.due(inst, clock["now"])
        answers["ok"] = True
        await mon.check_instance(client, inst)
        assert mon.view(inst.key)["state"] == "up" and told[-1][1].endswith("srv/test is up again")
        assert mon.view(inst.key)["checks_24h"] == 6
