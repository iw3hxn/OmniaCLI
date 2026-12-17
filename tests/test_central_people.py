# Copyright (C) 2026 OmniaSolutions S.n.c di Boscolo Matteo & C
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The people of a machine's workspaces that log in on the central panel (AD-018 slice 2), before their machine passes:
their invitation opens on the central panel, at its address and not at the one the central reaches the machine by; they
change their password on their Account there, the machine checking and keeping it; and the machine's Users page says
where they log in, not that a portal is missing (17/12/2026: the invitation of a customer's person said
http://127.0.0.1:8090/invite/…, the Account was read only, the page still said «no address yet»)."""

import re

import httpx

from omniacli import placement
from omniacli.auth import verify_password

from .conftest import PASSWORD
from .test_remote_home import ADMIN, CENTRAL_LINK_TOKEN, SECRET, home, switch  # noqa: F401

ADDRESS = "https://cli.example.it"
NEW = "a-password-of-hers"


def at(c) -> httpx.AsyncClient:
    """A browser at the central panel's https address."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=c.app), base_url=ADDRESS)


def admin_headers() -> dict:
    return {**ADMIN, "Origin": ADDRESS}


async def served(c) -> None:
    """The people of lab4 served, switched on at the https address."""
    resp = await c.post(f"{ADDRESS}/api/identities/lab4/home", headers=admin_headers(), json={"confirm": "lab4", "on": True})
    assert resp.status_code == 200, resp.text


async def invited(c, name: str = "nina", workspace: str = "acme") -> dict:
    resp = await c.post(f"{ADDRESS}/links/lab4/api/workspaces/{workspace}/members/save", headers=admin_headers(),
                        json={"name": name, "role": "user", "new": True, "invite": True})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def login(c, name: str, password: str) -> tuple[httpx.AsyncClient, httpx.Response]:
    browser = at(c)
    return browser, await browser.post("/login", data={"username": name, "password": password, "next": "/"},
                                       headers={"Origin": ADDRESS})


async def test_an_invitation_opens_on_the_central_where_the_person_then_is(home):  # noqa: F811
    await served(home)
    made = await invited(home)
    assert made["invite_url"].startswith(f"{ADDRESS}/invite/acme.") and made["portal"] is True
    browser = at(home)
    page = await browser.get(made["invite_url"])
    assert page.status_code == 200 and "nina" in page.text and "lab4" not in page.text
    # the rules of its page: too short, not the same
    short = await browser.post(made["invite_url"], data={"password": "x", "again": "x"}, headers={"Origin": ADDRESS})
    assert short.status_code == 400 and "at least 8 characters" in short.text
    apart = await browser.post(made["invite_url"], data={"password": NEW, "again": NEW + "x"}, headers={"Origin": ADDRESS})
    assert apart.status_code == 400
    other = await browser.post(made["invite_url"], data={"password": NEW, "again": NEW},
                               headers={"Origin": "https://evil.example"})
    assert other.status_code == 403
    done = await browser.post(made["invite_url"], data={"password": NEW, "again": NEW}, headers={"Origin": ADDRESS})
    assert done.status_code == 303 and done.headers["location"] == "/"
    # in, with her workspace only
    assert [r["name"] for r in (await browser.get("/api/servers")).json()] == ["srv"]
    assert verify_password(NEW, home.m.users["nina"]) and "nina" not in home.central.users
    # the link works once
    again = await at(home).get(made["invite_url"])
    assert again.status_code == 410 and "was used on" in again.text
    assert (await login(home, "nina", NEW))[1].status_code == 303


async def test_the_invitation_sent_again_and_the_users_page_one_carry_the_central_address(home):  # noqa: F811
    await served(home)
    first = await invited(home)
    again = await home.post(f"{ADDRESS}/links/lab4/api/access/invitations/resend", headers=admin_headers(), json={"name": "nina"})
    assert again.status_code == 200 and again.json()["invite_url"].startswith(f"{ADDRESS}/invite/acme.")
    assert (await at(home).get(first["invite_url"])).status_code == 410
    # «New user» of the central's Users page, for the workspace of a linked machine
    resp = await home.post(f"{ADDRESS}/api/access/workspace-users/save", headers=admin_headers(), json={
        "machine": "lab4", "workspace": "beta", "name": "otto", "role": "user", "invite": True})
    assert resp.status_code == 200 and resp.json()["invite_url"].startswith(f"{ADDRESS}/invite/beta.")
    # the machine's own people, from a page of its own: the address given when it was switched on
    own = await home.on_machine.post("/api/workspaces/beta/members/invitation/resend", json={"name": "otto"},
                                     headers={**ADMIN_OF_MACHINE, "Origin": "http://lab4.test"})
    assert own.status_code == 200 and own.json()["invite_url"].startswith(f"{ADDRESS}/invite/beta.")
    # and it opens on the machine too
    assert (await home.on_machine.get(own.json()["invite_path"])).status_code == 200


ADMIN_OF_MACHINE = {"Authorization": "Basic " + __import__("base64").b64encode(f"staff:{PASSWORD}".encode()).decode()}


async def test_not_served_the_invitation_is_the_machines_as_before(home):  # noqa: F811
    made = await invited(home)
    assert ADDRESS not in made["invite_url"] and made["invite_path"].startswith("/invite/") and "." not in made["invite_path"]
    token = made["invite_path"].rsplit("/", 1)[1]
    assert (await at(home).get(f"/invite/acme.{token}")).status_code == 410
    asked = [p for _, p, _ in home.machine.asked if p.endswith("/identity/v1/invitation")]
    assert asked == []
    # nor does the machine say it to a link that does not serve the workspace
    resp = await home.on_machine.post("/api/identity/v1/invitation", json={"token": token, "password": NEW},
                                      headers={"Authorization": f"Bearer {CENTRAL_LINK_TOKEN}"})
    assert resp.json() == {"state": "unknown"} and not verify_password(NEW, home.m.users["nina"])


async def test_the_invitations_not_valid_are_counted_and_a_machine_down_is_said(home):  # noqa: F811
    await served(home)
    made = await invited(home)
    home.machine.down = True
    later = await at(home).get(made["invite_url"])
    assert later.status_code == 503 and "cannot be checked now" in later.text and "lab4" not in later.text
    home.machine.down = False
    for _ in range(30):
        assert (await at(home).get("/invite/acme." + "x" * 43)).status_code == 410
    asked = [p for _, p, _ in home.machine.asked if p.endswith("/identity/v1/invitation")]
    assert len(asked) < 30


async def test_a_person_changes_its_password_on_its_account(home):  # noqa: F811
    await served(home)
    browser, resp = await login(home, "elena", PASSWORD)
    assert resp.status_code == 303
    other, _ = await login(home, "elena", PASSWORD)
    page = await browser.get("/account", headers={"Accept": "text/html"})
    assert 'id="password-form"' in page.text and page.text.count('id="error"') == 1
    wrong = await browser.post("/api/account/password", json={"current": "nope", "password": NEW}, headers={"Origin": ADDRESS})
    assert wrong.status_code == 400 and "current password is wrong" in wrong.json()["error"]
    short = await browser.post("/api/account/password", json={"current": PASSWORD, "password": "x"}, headers={"Origin": ADDRESS})
    assert short.status_code == 400
    assert verify_password(PASSWORD, home.m.users["elena"])
    done = await browser.post("/api/account/password", json={"current": PASSWORD, "password": NEW}, headers={"Origin": ADDRESS})
    assert done.status_code == 200 and done.json() == {"ok": True}, done.text
    assert verify_password(NEW, home.m.users["elena"])
    # this browser stays in, the other is out; the next login asks the new one, here and on the machine
    assert (await browser.get("/api/servers")).status_code == 200
    assert (await other.get("/api/servers")).status_code == 401
    assert (await login(home, "elena", PASSWORD))[1].status_code == 401
    assert (await login(home, "elena", NEW))[1].status_code == 303
    # the rest of the account still where it was
    refused = await browser.post("/api/account/second-factor/start", headers={"Origin": ADDRESS})
    assert refused.status_code == 409
    # in both access logs, the passwords in none
    for app in (home.app, home.machine_app):
        text = "".join(p.read_text() for p in app.state.settings.logs_dir.glob("access*.jsonl"))
        assert "password changed (Account)" in text and NEW not in text and f'"{PASSWORD}"' not in text


async def test_the_password_is_changed_by_the_central_link_for_its_own_people_only(home):  # noqa: F811
    headers = {"Authorization": f"Bearer {CENTRAL_LINK_TOKEN}"}
    body = {"person": "elena", "current": PASSWORD, "password": NEW}
    # not served: refused
    assert (await home.on_machine.post("/api/identity/v1/password", json=body, headers=headers)).status_code == 403
    await served(home)
    # the machine's staff, through it: never
    staff = await home.on_machine.post("/api/identity/v1/password", json={**body, "person": "staff"}, headers=headers)
    assert staff.status_code == 403
    person = await home.on_machine.post("/api/identity/v1/password", json=body,
                                        headers={**ADMIN_OF_MACHINE, "Origin": "http://lab4.test"})
    assert person.status_code == 403
    # the tries share the window of the failed logins
    codes = [(await home.on_machine.post("/api/identity/v1/password", json={**body, "current": "nope"},
                                         headers=headers)).status_code for _ in range(30)]
    assert codes[0] == 400 and codes[-1] == 429
    assert verify_password(PASSWORD, home.m.users["elena"])


async def test_an_older_machine_says_where_the_password_is_changed(home):  # noqa: F811
    await served(home)
    browser, _ = await login(home, "elena", PASSWORD)
    home.machine.answer["/api/identity/v1/password"] = lambda request: httpx.Response(404, json={"detail": "Not Found"})
    resp = await browser.post("/api/account/password", json={"current": PASSWORD, "password": NEW}, headers={"Origin": ADDRESS})
    assert resp.status_code == 409 and "where you logged in before" in resp.json()["error"]


async def test_the_users_page_says_where_the_people_log_in(home, tmp_path):  # noqa: F811
    home.m.storage_roots["default"] = tmp_path
    page = (await home.get(f"{ADDRESS}/links/lab4/users", headers={**admin_headers(), "Accept": "text/html"})).text
    assert 'id="portal-where"' in page and 'id="central-where"' not in page
    await served(home)
    page = (await home.get(f"{ADDRESS}/links/lab4/users", headers={**admin_headers(), "Accept": "text/html"})).text
    assert 'id="portal-where"' not in page
    said = re.search(r'id="central-where">(.*?)</div>', page, re.S)[1]
    assert "acme, beta" in said and f'href="{ADDRESS}"' in said
    page = (await home.get(f"{ADDRESS}/links/lab4/options", headers={**admin_headers(), "Accept": "text/html"})).text
    assert "The portal has no address yet" not in page and ADDRESS in page
    # a workspace whose people nobody serves: both are said
    home.m.workspaces["gamma"] = __import__("dataclasses").replace(home.m.workspaces["beta"], name="gamma", servers=[])
    page = (await home.get(f"{ADDRESS}/links/lab4/users", headers={**admin_headers(), "Accept": "text/html"})).text
    assert 'id="portal-where"' in page and 'id="central-where"' in page


async def test_a_home_switched_on_before_takes_the_address_from_the_request(home, tmp_path):  # noqa: F811
    """The machine of the 17/12/2026: its record has no address."""
    home.m.storage_roots["default"] = tmp_path
    assert (await switch(home, True)).status_code == 200
    assert "address" not in (home.m.jobs_dir.parent / placement.CENTRAL_HOME).read_text()
    assert (await invited(home))["invite_url"].startswith(f"{ADDRESS}/invite/acme.")
    page = (await home.on_machine.get("/users", headers={**ADMIN_OF_MACHINE, "Accept": "text/html"})).text
    assert 'id="central-where"' in page and 'id="portal-where"' not in page and SECRET not in page
