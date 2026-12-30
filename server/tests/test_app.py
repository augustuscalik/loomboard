import json
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import auth, config, ratelimit, admin
from app.main import app

SEED = json.loads((Path(__file__).parent / "seed-tr.json").read_text(encoding="utf-8"))
ORIGIN = {"origin": config.PUBLIC_URL}
KEY, OTHER_KEY = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


@pytest.fixture(scope="module")
def server():
    with TestClient(app, base_url=config.PUBLIC_URL, follow_redirects=False) as c:
        yield c


class Env:
    def __init__(self, c):
        self.c = c

    def db(self, method, *a):
        return self.c.portal.call(getattr(app.state.db, method), *a)

    def user(self, email, admin=False):
        uid = self.db("fetchval", "INSERT INTO users (email,name,is_admin) VALUES ($1,$2,$3) RETURNING id",
                      email, email.split("@")[0].title(), admin)
        return As(self.c, uid, self.c.portal.call(auth.new_session, app.state.db, uid))

    def load(self, raw, update=False):
        async def go():
            async with app.state.db.acquire() as con:
                return await admin.import_data(con, raw, "ali@x.com", update)
        return self.c.portal.call(go)


class As:
    def __init__(self, c, uid, token):
        self.c, self.id, self.cookie = c, str(uid), f"{auth.SESSION}={token}"

    def __call__(self, method, path, body=None, origin=config.PUBLIC_URL):
        self.c.cookies.clear()
        return self.c.request(method, path, json=body, headers={"cookie": self.cookie, "origin": origin})

    def ws(self, origin=config.PUBLIC_URL):
        self.c.cookies.clear()
        return self.c.websocket_connect("wss://" + urlparse(config.PUBLIC_URL).netloc + "/ws",
                                        headers={"cookie": self.cookie, "origin": origin})


@pytest.fixture
def env(server):
    e = Env(server)
    e.db("execute", "TRUNCATE users, projects, audit, settings CASCADE")
    ratelimit._seen.clear()
    e.ali, e.veli = e.user("ali@x.com", True), e.user("veli@x.com")
    return e


def new_project(who, name="P"):
    r = who("POST", "/api/projeler", {"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def say(who, pid, text, mid=None):
    return who("POST", f"/api/projeler/{pid}/mesajlar", {"id": mid or str(uuid4()), "text": text})


# ---- Google sign-in ----
class FakeGoogle:
    """Stands in for httpx.AsyncClient; signs the token with the test key."""
    claims, key, status, sent = {}, KEY, 200, None

    def __init__(self, **_): ...
    async def __aenter__(self): return self
    async def __aexit__(self, *_): ...

    async def post(self, url, data):
        FakeGoogle.sent = data
        t = jwt.encode(self.claims, self.key, algorithm="RS256", headers={"kid": "k1"})
        return Resp(self.status, {"id_token": t} if self.status == 200 else {"error": "invalid_grant"})

    async def get(self, url):
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
        return Resp(200, {"keys": [{**jwk, "kid": "k1", "use": "sig", "alg": "RS256"}]})


class Resp:
    def __init__(self, code, body): self.status_code, self._b = code, body
    def json(self): return self._b
    def raise_for_status(self): ...


@pytest.fixture
def google(env, monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "gizli")
    monkeypatch.setattr(auth.httpx, "AsyncClient", FakeGoogle)
    monkeypatch.setitem(auth._jwks, "at", 0.0)

    def go(key=KEY, status=200, state=None, drop_cookie=False, **over):
        env.c.cookies.clear()
        q = parse_qs(urlparse(env.c.get("/auth/google/login").headers["location"]).query)
        assert q["redirect_uri"] == [config.PUBLIC_URL + "/auth/google/callback"]
        now = int(time.time())
        FakeGoogle.key, FakeGoogle.status = key, status
        FakeGoogle.claims = {"iss": "https://accounts.google.com", "aud": "cid", "sub": "g-ali", "email": "Ali@X.com",
                             "email_verified": True, "nonce": q["nonce"][0], "iat": now, "exp": now + 600, **over}
        if drop_cookie:
            env.c.cookies.clear()
        return env.c.get("/auth/google/callback", params={"code": "c", "state": state or q["state"][0]})
    return go


def test_google_ok(env, google):
    r = google()
    assert r.headers["location"] == "/"
    cookie = next(v for v in r.headers.get_list("set-cookie") if v.startswith(auth.SESSION))
    for flag in ("HttpOnly", "Secure", "Path=/", "SameSite=lax"):
        assert flag in cookie
    assert FakeGoogle.sent["code_verifier"] and FakeGoogle.sent["client_secret"] == "gizli"
    assert env.c.get("/api/ben").json()["email"] == "ali@x.com"
    token = env.c.cookies[auth.SESSION]
    assert not env.db("fetchval", "SELECT 1 FROM sessions WHERE token_hash = $1", token.encode())  # only its hash is stored
    assert env.c.post("/auth/cikis", headers=ORIGIN).status_code == 204
    assert env.c.get("/api/ben", headers={"cookie": f"{auth.SESSION}={token}"}).status_code == 401


@pytest.mark.parametrize("over,code", [
    ({"email": "baska@x.com"}, "izin"), ({"email_verified": False}, "eposta"), ({"email_verified": "true"}, "eposta"),
    ({"nonce": "x"}, "durum"), ({"aud": "baska"}, "google"), ({"iss": "https://kotu.com"}, "google"),
    ({"exp": 1000}, "google"), ({"key": OTHER_KEY}, "google"), ({"status": 400}, "google"),
    ({"state": "yanlis"}, "durum"), ({"drop_cookie": True}, "durum"),
])
def test_google_reject(env, google, over, code):
    r = google(**over)
    assert r.headers["location"] == f"/?hata={code}"
    assert auth.SESSION not in r.headers.get("set-cookie", "")


def test_google_account_is_bound(env, google):
    assert google().headers["location"] == "/"
    assert google(sub="g-baska").headers["location"] == "/?hata=izin"  # same e-mail, different account
    assert google(email="veli@x.com").headers["location"] == "/?hata=izin"  # same account, different e-mail
    env.db("execute", "UPDATE users SET active = false WHERE email = 'ali@x.com'")
    assert google().headers["location"] == "/?hata=izin"


def test_google_not_configured(env):
    assert env.c.get("/auth/google/login").headers["location"] == "/?hata=ayar"


# ---- authorisation ----
def test_every_api_route_needs_login(env):
    env.c.cookies.clear()
    seen = 0
    for route in app.routes:
        if not getattr(route, "path", "").startswith("/api/") or route.path in ("/api/saglik", "/api/ayar"):
            continue
        for m in route.methods:
            path = route.path.replace("{uid}", str(uuid4())).replace("{pid}", "p").replace("{mid}", "m")
            path = path.replace("{kind}", "parts").replace("{rid}", "r").replace("{bid}", "b")
            assert env.c.request(m, path, headers=ORIGIN).status_code == 401, (m, path)
            seen += 1
    assert seen >= 20


def test_non_member_sees_nothing(env):
    pid = new_project(env.ali)["id"]
    mid = say(env.ali, pid, "gizli").json()["id"]
    assert env.veli("GET", "/api/projeler").json() == []
    base = f"/api/projeler/{pid}"
    edit = {"name": "x", "archived": False, "version": 1}
    for m, p, b in [("GET", "/mesajlar", None), ("POST", "/mesajlar", {"id": str(uuid4()), "text": "x"}), ("PUT", "", edit),
                    ("DELETE", f"/mesajlar/{mid}", None), ("PUT", f"/mesajlar/{mid}", {"text": "x"}), ("PUT", f"/uyeler/{env.veli.id}", None),
                    ("DELETE", f"/uyeler/{env.ali.id}", None), ("GET", "/kayitlar", None), ("GET", "/cizimler", None),
                    ("GET", "/yedek", None), ("GET", "/gecmis", None), ("POST", "/parcalar/toplu", {"parts": [{"id": "p", "data": {"name": "x"}}]}), ("PUT", "/kayitlar/notes/n", {"version": 0, "data": {"title": "x"}}),
                    ("DELETE", "/kayitlar/notes/n?version=1", None), ("PUT", "/cizimler/b", {"name": "x"}),
                    ("POST", "/cizimler/b/ogeler", ops(box("a"))), ("DELETE", "/cizimler/b?version=1", None), ("POST", "/okundu", None),
                    ("GET", "/cizimler/b/surumler", None), ("POST", "/cizimler/b/surumler", {}), ("POST", "/cizimler/b/surumler/s1/geri", None),
                    ("POST", f"/mesajlar/{mid}/tepki", {"emoji": "👍"}), ("POST", f"/mesajlar/{mid}/sabit", {"on": True}), ("DELETE", "", None)]:
        assert env.veli(m, base + p, b).status_code == 404, (m, p)


def test_roles(env):
    p = new_project(env.ali)
    base = f"/api/projeler/{p['id']}"
    assert len(env.ali("PUT", f"{base}/uyeler/{env.veli.id}").json()["members"]) == 2
    a, v = say(env.ali, p["id"], "a").json(), say(env.veli, p["id"], "v").json()
    assert (a["author"], v["author"]) == ("Ali", "Veli")
    assert env.veli("DELETE", f"{base}/mesajlar/{a['id']}").status_code == 403
    assert env.veli("DELETE", f"{base}/uyeler/{env.ali.id}").status_code == 403
    assert env.veli("PUT", base, {"name": "x", "archived": True, "version": 1}).status_code == 403
    assert env.ali("DELETE", f"{base}/uyeler/{env.ali.id}").status_code == 400
    assert env.veli("DELETE", f"{base}/mesajlar/{v['id']}").status_code == 204
    assert env.ali("GET", "/api/projeler").json()[0]["last"] == "Ali: a"  # deleted text does not stay in the preview
    assert env.ali("DELETE", f"{base}/uyeler/{env.veli.id}").status_code == 200
    assert env.veli("GET", f"{base}/mesajlar").status_code == 404


def test_edit_conflict(env):
    p = new_project(env.ali)
    b = {"name": "Yeni", "archived": False, "version": p["version"]}
    assert env.ali("PUT", f"/api/projeler/{p['id']}", b).json()["name"] == "Yeni"
    assert env.ali("PUT", f"/api/projeler/{p['id']}", b).status_code == 409


def test_origin(env):
    assert env.ali("POST", "/api/projeler", {"name": "x"}, origin="https://kotu.com").status_code == 403
    with pytest.raises(WebSocketDisconnect), env.ali.ws(origin="https://kotu.com") as w:
        w.receive_text()


def test_allowlist(env):
    assert env.veli("GET", "/api/izinler").status_code == 403
    assert env.veli("POST", "/api/izinler", {"email": "k@x.com", "name": "K"}).status_code == 403
    r = env.ali("POST", "/api/izinler", {"email": " Can@X.com ", "name": "Can"})
    assert "can@x.com" in [u["email"] for u in r.json()]
    assert env.ali("DELETE", f"/api/izinler/{env.ali.id}").status_code == 400
    with env.veli.ws() as w:
        assert w.receive_json()["t"] == "hazir"
        assert env.ali("DELETE", f"/api/izinler/{env.veli.id}").status_code == 200
        with pytest.raises(WebSocketDisconnect):
            w.receive_json()
    assert env.veli("GET", "/api/ben").status_code == 401


def test_delete_project(env):
    p = new_project(env.ali, "Eski")
    base = f"/api/projeler/{p['id']}"
    env.ali("PUT", f"{base}/uyeler/{env.veli.id}")
    say(env.ali, p["id"], "selam")
    env.ali("PUT", base + "/cizimler/b1", {"name": "Ç"})
    env.ali("POST", base + "/cizimler/b1/ogeler", ops(box("a")))
    assert env.veli("DELETE", base).status_code == 403
    assert env.ali("DELETE", base).status_code == 400  # archive first
    env.ali("PUT", base, {"name": "Eski", "archived": True, "version": p["version"]})
    with env.veli.ws() as v:
        v.receive_json()
        assert env.ali("DELETE", base).status_code == 204
        assert v.receive_json() == {"t": "project_gone", "id": p["id"], "deleted": True}
    assert env.ali("GET", "/api/projeler").json() == [] and env.ali("GET", base + "/mesajlar").status_code == 404
    assert env.db("fetchval", "SELECT count(*) FROM board_elements") == 0
    row = logs(env.ali, "/api")["rows"][0]  # the project is gone, who deleted it is in the admin history
    assert (row["by"], row["action"], row["kind"], row["title"]) == ("Ali", "sil", "proje", "Eski")


def test_unread(env):
    pid = new_project(env.ali)["id"]
    env.ali("PUT", f"/api/projeler/{pid}/uyeler/{env.veli.id}")
    unread = lambda who: (lambda p: p["lastAt"] > p["readAt"])(who("GET", "/api/projeler").json()[0])
    assert not unread(env.ali) and unread(env.veli)  # a newly added person has not seen the project
    with env.veli.ws() as v:
        v.receive_json()
        at = env.veli("POST", f"/api/projeler/{pid}/okundu").json()["readAt"]
        assert v.receive_json() == {"t": "read", "pid": pid, "readAt": at}  # goes to their other devices too
    assert not unread(env.veli)
    say(env.ali, pid, "selam")
    assert not unread(env.ali) and unread(env.veli)  # read for the writer, not for the other
    env.veli("POST", f"/api/projeler/{pid}/okundu")
    assert not unread(env.veli)


# ---- chat ----
def test_live_only_to_members(env):
    common, private = new_project(env.ali, "Ortak")["id"], new_project(env.ali, "Özel")["id"]
    with env.ali.ws() as a, env.veli.ws() as v:
        assert a.receive_json()["t"] == v.receive_json()["t"] == "hazir"
        say(env.ali, private, "veli görmesin")
        env.ali("PUT", f"/api/projeler/{common}/uyeler/{env.veli.id}")
        assert v.receive_json()["project"]["id"] == common  # this is the first event to arrive: nothing leaked from the private project
        say(env.ali, common, "selam")
        e = v.receive_json()
        assert (e["t"], e["msg"]["text"], e["msg"]["author"]) == ("msg", "selam", "Ali")
        assert v.receive_json()["project"]["last"] == "Ali: selam"
        env.ali("DELETE", f"/api/projeler/{common}/uyeler/{env.veli.id}")
        assert v.receive_json() == {"t": "project_gone", "id": common}


def test_retry_does_not_duplicate(env):
    pid, mid = new_project(env.ali)["id"], str(uuid4())
    assert say(env.ali, pid, "bir", mid).json() == say(env.ali, pid, "bir", mid).json()
    assert say(env.ali, pid, "iki", mid).status_code == 409
    assert len(env.ali("GET", f"/api/projeler/{pid}/mesajlar").json()["msgs"]) == 1


def test_paging(env):
    pid = new_project(env.ali)["id"]
    env.db("execute", """INSERT INTO messages (project_id,id,role,text,at)
        SELECT $1, 'm'||n, 'user', n::text, 1000 + n/10 FROM generate_series(1,250) n""", pid)  # includes rows with the same timestamp
    got, q = [], ""
    while True:
        r = env.ali("GET", f"/api/projeler/{pid}/mesajlar{q}").json()
        got = [m["text"] for m in r["msgs"]] + got
        if not r["more"]:
            break
        q = f"?at={r['msgs'][0]['at']}&seq={r['msgs'][0]['seq']}"
    assert got == [str(n) for n in range(1, 251)]


def test_bad_messages(env):
    pid = new_project(env.ali)["id"]
    assert say(env.ali, pid, "   ").status_code == 422
    assert say(env.ali, pid, "x" * 20001).status_code == 422
    assert say(env.ali, pid, "x", "../kotu").status_code == 422


# ---- import ----
def stored(env):
    """Converts what is in the database back to the v1 format."""
    out = {}
    for p in env.db("fetch", "SELECT * FROM projects"):
        out[f"projects/{p['id']}"] = {"name": p["name"], "desc": p["descr"], "rules": p["rules"], "last": p["last_text"],
                                      "lastAt": p["last_at"], "at": p["at"]}
    for m in env.db("fetch", "SELECT * FROM messages"):
        out[f"projects/{m['project_id']}/msgs/{m['id']}"] = {"role": m["role"], "text": m["text"], "at": m["at"], **m["extra"]}
    for r in env.db("fetch", "SELECT * FROM records"):
        out[f"projects/{r['project_id']}/{r['kind']}/{r['id']}"] = {**r["data"], "at": r["at"]}
    for b in env.db("fetch", "SELECT * FROM boards"):
        els = env.db("fetch", "SELECT * FROM board_elements WHERE project_id=$1 AND board_id=$2 ORDER BY ord",
                     b["project_id"], b["id"])
        pick = lambda k: [{"id": e["id"], **e["data"]} for e in els if e["kind"] == k]
        out[f"projects/{b['project_id']}/boards/{b['id']}"] = {"name": b["name"], "at": b["at"], "items": pick("item"),
                                                               "wires": pick("wire")}
    return out


def test_import_seed_lossless(env):
    assert env.load(SEED) == {"yeni": len(SEED), "guncellenen": 0, "atlanan": 0}
    assert stored(env) == SEED
    assert env.load(SEED) == {"yeni": 0, "guncellenen": 0, "atlanan": len(SEED)}
    assert len(env.ali("GET", "/api/projeler").json()) == 2 and env.veli("GET", "/api/projeler").json() == []


def test_import_backup_format(env):
    env.load(SEED)
    pre = "projects/w124-konfor"
    rows = lambda k: [{**v, "id": p.split("/")[3]} for p, v in SEED.items() if p.startswith(f"{pre}/{k}/")]
    bak = {"proje": {**SEED[pre], "id": "w124-konfor"}, "sohbet": rows("msgs"), "parcalar": rows("parts"), "isler": rows("tasks"),
           "kararlar": rows("decisions"), "notlar": rows("notes"), "cizimler": rows("boards")}
    bak = json.loads(json.dumps(bak))
    bak["parcalar"][0]["status"] = "fitted"
    gone = bak["cizimler"][0]["items"].pop()
    env.load(bak)
    assert stored(env) == SEED  # without --guncelle it does not touch what exists
    env.load(bak, update=True)
    s = stored(env)
    assert s[f"{pre}/parts/{bak['parcalar'][0]['id']}"]["status"] == "fitted"
    board = s[f"{pre}/boards/{bak['cizimler'][0]['id']}"]
    assert gone["id"] not in [i["id"] for i in board["items"]]


def test_import_bad_file_writes_nothing(env):
    for bad in ({}, {"projects/a/parts/x": {}}, {"baska/a": {}},
                {"projects/a": {"name": "A"}, "projects/a/boards/b": {"name": "B", "items": [{"x": 1}]}}):
        with pytest.raises((ValueError, KeyError)):
            env.load(bad)
    assert env.db("fetchval", "SELECT count(*) FROM projects") == 0


def box(i, version=0, x=0, **kw):
    return {"kind": "item", "id": i, "version": version, "data": {"type": "box", "x": x, "y": 0, "pinsR": ["1"], **kw}}


def wire(i, a, b, version=0):
    return {"kind": "wire", "id": i, "version": version, "data": {"a": {"i": a, "p": "1"}, "b": {"i": b, "p": "1"}, "color": "red"}}


def rm(e):
    return {"kind": e["kind"], "id": e["id"], "version": e["version"], "data": None}


def ops(*o, src="t"):
    return {"src": src, "ops": list(o)}


@pytest.fixture
def shared(env):
    pid = new_project(env.ali)["id"]
    env.ali("PUT", f"/api/projeler/{pid}/uyeler/{env.veli.id}")
    env.base = f"/api/projeler/{pid}"
    return env


# ---- records ----
def test_record_conflicts(shared):
    ali, veli, u = shared.ali, shared.veli, shared.base + "/kayitlar/parts/p1"
    r = ali("PUT", u, {"version": 0, "data": {"name": "Röle", "status": "buy"}}).json()
    again = ali("PUT", u, {"version": 0, "data": {"name": "Röle", "status": "buy"}})
    assert again.json() == r  # retry of a request whose response was lost
    v = veli("PUT", u, {"version": r["version"], "data": {"name": "Röle", "status": "have"}}).json()
    assert v["version"] > r["version"]
    assert ali("PUT", u, {"version": r["version"], "data": {"name": "Eski"}}).status_code == 409
    assert ali("DELETE", f"{u}?version={r['version']}").status_code == 409
    assert ali("GET", shared.base + "/kayitlar").json()["parts"] == [v]
    assert ali("DELETE", f"{u}?version={v['version']}").status_code == 204
    assert ali("DELETE", f"{u}?version={v['version']}").status_code == 204
    assert ali("PUT", u, {"version": v["version"], "data": {"name": "x"}}).status_code == 409  # a deleted one does not come back
    assert ali("PUT", u, {"version": 0, "data": {"name": "x"}}).json()["version"] > v["version"]


@pytest.mark.parametrize("kind,data", [
    ("parts", {"name": " "}), ("parts", {"name": "x", "status": "yok"}), ("parts", {"name": "x", "ek": 1}),
    ("tasks", {"title": "x", "due": "yarın"}), ("notes", {"title": "x", "text": "a" * 20001}), ("baska", {"title": "x"})])
def test_record_validation(shared, kind, data):
    assert shared.ali("PUT", f"{shared.base}/kayitlar/{kind}/k1", {"version": 0, "data": data}).status_code == 422


# ---- drawing ----
def test_who_did_it(shared):
    u = shared.base + "/kayitlar/decisions/k1"
    r = shared.ali("PUT", u, {"version": 0, "data": {"title": "Röle"}}).json()
    assert (r["by"], r["editor"]) == ("Ali", None)
    r = shared.veli("PUT", u, {"version": r["version"], "data": {"title": "MOSFET"}}).json()
    assert (r["by"], r["editor"]) == ("Ali", "Veli") and r["editedAt"] >= r["at"]
    assert shared.ali("PUT", u, {"version": r["version"], "data": {"title": "x", "by": "Can"}}).status_code == 422
    b = shared.base + "/cizimler/b1"
    shared.ali("PUT", b, {"name": "Ç"})
    e = shared.ali("POST", b + "/ogeler", ops(box("a"))).json()["saved"][0]
    e = shared.veli("POST", b + "/ogeler", ops(box("a", e["version"], 10, color="red"))).json()["saved"][0]
    assert e["by"] == "Ali" and shared.veli("GET", shared.base + "/cizimler").json()[0]["els"][0]["by"] == "Ali"
    # orientation: rotation and mirror are stored
    assert shared.ali("POST", b + "/ogeler", ops(box("f", rot=90, flip=True))).json()["saved"][0]["data"]["flip"] is True
    assert shared.ali("POST", b + "/ogeler", ops(box("g", flip="belki"))).status_code == 422


def test_bulk_parts(shared):
    u = shared.base + "/parcalar/toplu"
    bad = {"parts": [{"id": "a", "data": {"name": "A"}}, {"id": "b", "data": {"name": ""}}]}
    r = shared.ali("POST", u, bad)
    assert r.status_code == 422 and "2. parça" in r.json()["detail"]
    assert shared.ali("GET", shared.base + "/kayitlar").json()["parts"] == []
    good = {"parts": [{"id": f"p{n}", "data": {"name": f"R{n}", "qty": "2", "sub": "s1"}} for n in range(300)]}
    with shared.veli.ws() as v:
        v.receive_json()
        assert len(shared.ali("POST", u, good).json()) == 300
        e = v.receive_json()
        assert e["t"] == "recs" and [r["name"] for r in e["recs"]] == [f"R{n}" for n in range(300)]
    shared.ali("POST", u, good)
    assert len(shared.ali("GET", shared.base + "/kayitlar").json()["parts"]) == 300


def logs(who, base, **q):
    return who("GET", base + "/gecmis" + ("?" + "&".join(f"{k}={v}" for k, v in q.items()) if q else "")).json()


def test_audit_per_person(shared):
    ali, veli, base = shared.ali, shared.veli, shared.base
    p = ali("PUT", base + "/kayitlar/parts/p1", {"version": 0, "data": {"name": "Röle", "status": "buy"}}).json()
    veli("PUT", base + "/kayitlar/parts/p1", {"version": p["version"], "data": {"name": "Röle", "status": "have"}})
    ali("PUT", base + "/kayitlar/parts/p1", {"version": p["version"], "data": {"name": "olmaz"}})  # a rejected change does not enter the history
    say(veli, base.split("/")[-1], "çok gizli söz")
    veli("PUT", base + "/cizimler/b1", {"name": "Ç"})
    s = veli("POST", base + "/cizimler/b1/ogeler", ops(box("a", label="Sol far"))).json()["saved"][0]
    veli("POST", base + "/cizimler/b1/ogeler", ops(box("a", s["version"], 50, label="Sol far")))
    d = logs(ali, base)
    assert {x["name"]: x["n"] for x in d["people"]} == {"Ali": 3, "Veli": 5}
    v = logs(ali, base, kisi=veli.id)["rows"]
    assert {r["by"] for r in v} == {"Veli"}
    assert [r["action"] for r in v] == ["ciz", "ciz", "ekle", "ekle", "degis"]
    assert v[0]["detail"]["degis"] == [{"t": "box", "l": "Sol far", "f": ["x"]}]
    assert v[-1]["detail"] == {"status": ["buy", "have"]}
    assert "çok gizli" not in json.dumps(d, ensure_ascii=False)
    first = logs(ali, base, limit=3)
    assert first["more"] and logs(ali, base, once=first["rows"][-1]["id"])["rows"] == d["rows"][3:]


def test_audit_cannot_be_changed(shared):
    for q in ("UPDATE audit SET user_name='x'", "DELETE FROM audit"):
        with pytest.raises(Exception, match="değiştirilemez"):
            shared.db("execute", q)


def test_system_log(env, google):
    google()
    google(email="yabanci@x.com", sub="g-2")
    env.ali("POST", "/api/izinler", {"email": "can@x.com", "name": "Can"})
    new_project(env.ali, "Gizli proje")
    assert env.veli("GET", "/api/gecmis").status_code == 403
    r = env.ali("GET", "/api/gecmis").json()["rows"]
    assert [(x["by"], x["action"], x["title"]) for x in r] == [
        ("Ali", "ekle", "Can (can@x.com)"), ("yabanci@x.com", "giris_red", ""), ("Ali", "giris", "")]


def test_firms(shared):
    ali, base = shared.ali, shared.base
    get = lambda: ali("GET", base + "/kayitlar").json()["firms"]
    p = ali("PUT", base + "/kayitlar/parts/p1", {"version": 0, "data": {"name": "Röle", "where": "Çakır Elektronik"}}).json()
    ali("PUT", base + "/kayitlar/parts/p2", {"version": 0, "data": {"name": "B", "where": " ÇAKIR ELEKTRONİK "}})
    f, = get()
    assert f["name"] == "Çakır Elektronik"
    assert ali("DELETE", f"{base}/kayitlar/firms/{f['id']}?version={f['version']}").status_code == 204
    p = ali("PUT", base + "/kayitlar/parts/p1", {"version": p["version"], "data": {"name": "Röle", "where": "Çakır Elektronik", "status": "have"}}).json()
    assert get() == [] and p["where"] == "Çakır Elektronik"  # a deleted supplier does not return just because the status changed, the text on the part stays
    ali("PUT", base + "/kayitlar/parts/p3", {"version": 0, "data": {"name": "C", "where": "Çakır Elektronik"}})
    assert len(get()) == 1  # saved again once it is typed again
    ali("POST", base + "/parcalar/toplu", {"parts": [{"id": f"t{i}", "data": {"name": "x", "where": "Direnç.net"}} for i in range(3)]})
    assert [x["name"] for x in get()] == ["Çakır Elektronik", "Direnç.net"]


def test_comments_and_links(shared):
    ali, veli, u = shared.ali, shared.veli, shared.base + "/kayitlar"
    k = ali("PUT", u + "/decisions/k1", {"version": 0, "data": {"title": "Röle"}}).json()
    ali("PUT", u + "/parts/p1", {"version": 0, "data": {"name": "Bosch"}})
    c = {"kind": "decisions", "to": "k1", "text": "Bence MOSFET"}
    r = veli("PUT", u + "/comments/c1", {"version": 0, "data": c}).json()
    assert r["by"] == "Veli" and r["byId"] == veli.id
    assert ali("PUT", u + "/comments/c1", {"version": r["version"], "data": {**c, "text": "x"}}).status_code == 403
    assert ali("PUT", u + "/comments/c2", {"version": 0, "data": {**c, "to": "yok"}}).status_code == 409
    a = ali("PUT", u + "/comments/c3", {"version": 0, "data": c}).json()
    assert veli("DELETE", f"{u}/comments/c3?version={a['version']}").status_code == 403
    ref = lambda kind, i: {"kind": kind, "id": i}
    link = lambda a, b: veli("PUT", u + "/links/l1", {"version": 0, "data": {"a": a, "b": b}}).status_code
    assert link(ref("decisions", "k1"), ref("parts", "yok")) == 409 and link(ref("parts", "p1"), ref("parts", "p1")) == 409
    assert link(ref("decisions", "k1"), ref("parts", "p1")) == 200
    again = lambda a, b: veli("PUT", u + "/links/l2", {"version": 0, "data": {"a": a, "b": b}}).status_code
    assert again(ref("parts", "p1"), ref("decisions", "k1")) == 409  # the same link from the opposite direction too
    assert ali("DELETE", f"{u}/decisions/k1?version={k['version']}").status_code == 204
    d = ali("GET", u).json()
    assert (d["comments"], d["links"], len(d["parts"])) == ([], [], 1)


def test_status_and_subs(shared):
    ali, veli, base = shared.ali, shared.veli, shared.base
    p = ali("GET", "/api/projeler").json()[0]
    assert (p["status"], p["subs"], p["tasks"]) == ("active", [], {"done": 0, "total": 0})
    b = {"name": "Yeni ad", "desc": "Yeni açıklama", "archived": False, "version": p["version"], "status": "waiting"}
    assert veli("PUT", base, b).json()["status"] == "waiting"
    assert ali("PUT", base, {**b, "status": "kotu"}).status_code == 422
    with veli.ws() as v:
        v.receive_json()
        ali("PUT", base + "/kayitlar/subs/s1", {"version": 0, "data": {"name": "Ön ECU", "status": "plan"}})
        assert v.receive_json()["t"] == "rec"
        assert v.receive_json()["project"]["subs"] == [{"id": "s1", "name": "Ön ECU", "status": "plan", "done": 0, "total": 0}]
    for i, st in enumerate(("done", "todo", "done")):
        ali("PUT", f"{base}/kayitlar/tasks/t{i}", {"version": 0, "data": {"title": "x", "status": st, "sub": "s1" if i else ""}})
    p = ali("GET", "/api/projeler").json()[0]
    assert p["tasks"] == {"done": 2, "total": 3} and (p["subs"][0]["done"], p["subs"][0]["total"]) == (1, 2)
    assert logs(ali, base, kisi=veli.id)["rows"][0]["detail"]["status"] == ["active", "waiting"]


def test_deleting_sub_moves_its_content(shared):
    ali, veli, base = shared.ali, shared.veli, shared.base
    s = ali("PUT", base + "/kayitlar/subs/s1", {"version": 0, "data": {"name": "Ön ECU"}}).json()
    ali("PUT", base + "/kayitlar/parts/p1", {"version": 0, "data": {"name": "Röle", "sub": "s1"}})
    t = ali("PUT", base + "/kayitlar/tasks/t1", {"version": 0, "data": {"title": "Lehim", "sub": "s1", "assignee": veli.id}}).json()
    ali("PUT", base + "/kayitlar/notes/n1", {"version": 0, "data": {"title": "Başka", "sub": ""}})
    ali("PUT", base + "/cizimler/b1", {"name": "Ç", "sub": "s1"})
    with veli.ws() as v:
        v.receive_json()
        assert ali("DELETE", f"{base}/kayitlar/subs/s1?version={s['version']}").status_code == 204
        got = [v.receive_json() for _ in range(5)]
    assert [e["t"] for e in got] == ["rec_del", "recs", "recs", "board", "project"]
    assert got[2]["recs"][0]["version"] > t["version"] and got[3]["board"]["sub"] == "" and got[4]["project"]["subs"] == []
    d = ali("GET", base + "/kayitlar").json()
    assert "sub" not in d["parts"][0] and "sub" not in d["tasks"][0] and d["tasks"][0]["assignee"] == veli.id
    assert ali("GET", base + "/cizimler").json()[0]["sub"] == ""


def test_assignee(shared):
    ali, veli, u = shared.ali, shared.veli, shared.base + "/kayitlar/tasks/t1"
    t = ali("PUT", u, {"version": 0, "data": {"title": "Lehim"}}).json()
    assert ali("PUT", u, {"version": t["version"], "data": {"title": "Lehim", "assignee": "<b>"}}).status_code == 422
    assert ali("PUT", u, {"version": t["version"], "data": {"title": "Lehim", "assignee": veli.id}}).json()["assignee"] == veli.id
    assert logs(ali, shared.base)["rows"][0]["detail"] == {"assignee": ["", "Veli"]}  # the history shows the name, not the id


def test_delete_board(shared):
    ali, veli, base = shared.ali, shared.veli, shared.base
    b = ali("PUT", base + "/cizimler/b1", {"name": "Eski çizim"}).json()
    ali("POST", base + "/cizimler/b1/ogeler", ops(box("a"), box("c"), wire("w", "a", "c")))
    ali("PUT", base + "/kayitlar/notes/n1", {"version": 0, "data": {"title": "Not"}})
    ali("PUT", base + "/kayitlar/links/l1", {"version": 0, "data": {"a": {"kind": "notes", "id": "n1"}, "b": {"kind": "boards", "id": "b1"}}})
    assert veli("DELETE", f"{base}/cizimler/b1?version={b['version'] + 1}").status_code == 409
    with ali.ws() as a:
        a.receive_json()
        assert veli("DELETE", f"{base}/cizimler/b1?version={b['version']}").status_code == 204
        e = a.receive_json()
        assert (e["t"], e["id"]) == ("board_del", "b1") and a.receive_json()["t"] == "rec_del"
    assert veli("DELETE", f"{base}/cizimler/b1?version={b['version']}").status_code == 204  # retry: already gone
    assert ali("GET", base + "/cizimler").json() == [] and ali("GET", base + "/kayitlar").json()["links"] == []
    assert ali("POST", base + "/cizimler/b1/ogeler", ops(box("z"))).status_code == 404
    row = logs(ali, base)["rows"][0]
    assert (row["by"], row["action"], row["title"], row["detail"]) == ("Veli", "sil", "Eski çizim", {"oge": 3})


def test_two_people_draw(shared):
    ali, veli, b = shared.ali, shared.veli, shared.base + "/cizimler/b1"
    assert ali("PUT", b, {"name": "Çizim"}).status_code == 200
    s = {e["id"]: e for e in ali("POST", b + "/ogeler", ops(wire("w", "a", "b"), box("a"), box("b"))).json()["saved"]}
    assert set(s) == {"a", "b", "w"}
    # different elements: both stay
    assert not ali("POST", b + "/ogeler", ops(box("a", s["a"]["version"], 100))).json()["conflicts"]
    r = veli("POST", b + "/ogeler", ops(box("b", s["b"]["version"], 200), box("a", s["a"]["version"], 999))).json()
    # same element: the second writer is rejected but their other change is written
    assert [e["id"] for e in r["saved"]] == ["b"]
    assert [(e["id"], e["data"]["x"]) for e in r["conflicts"]] == [("a", 100)]
    els = {e["id"]: e for e in ali("GET", shared.base + "/cizimler").json()[0]["els"]}
    assert (els["a"]["data"]["x"], els["b"]["data"]["x"]) == (100, 200)
    # a retry of a request whose response was lost is not a conflict
    assert not veli("POST", b + "/ogeler", ops(box("b", s["b"]["version"], 200))).json()["conflicts"]


def test_deleting_item_drops_wires(shared):
    ali, veli, b = shared.ali, shared.veli, shared.base + "/cizimler/b1"
    ali("PUT", b, {"name": "Ç"})
    a, c = ali("POST", b + "/ogeler", ops(box("a"), box("c"))).json()["saved"]
    veli("POST", b + "/ogeler", ops(wire("w", "a", "c")))
    r = ali("POST", b + "/ogeler", ops(rm(a))).json()  # Ali deleted the box before seeing the wire
    assert {g["id"] for g in r["gone"]} == {"a", "w"}
    r = veli("POST", b + "/ogeler", ops(wire("w2", "a", "c"), box("a", a["version"], 5))).json()
    assert {(e["id"], e["data"]) for e in r["conflicts"]} == {("a", None), ("w2", None)}
    assert [e["id"] for e in ali("GET", shared.base + "/cizimler").json()[0]["els"]] == ["c"]


def test_element_validation(shared):
    b = shared.base + "/cizimler/b1"
    shared.ali("PUT", b, {"name": "Ç"})
    for bad in (box("a", x="1' onload='x"), box("a", type="<script>"), box("a", ek=1), box("a", x=1e9), box("a b"),
                box("a", pts=[0] * 4000)):
        assert shared.ali("POST", b + "/ogeler", ops(bad)).status_code == 422, bad
    assert shared.ali("POST", shared.base + "/cizimler/yok/ogeler", ops(box("a"))).status_code == 404


def test_live_records_and_elements(shared):
    with shared.veli.ws() as v:
        v.receive_json()
        shared.ali("PUT", shared.base + "/kayitlar/notes/n1", {"version": 0, "data": {"title": "Not"}})
        e = v.receive_json()
        assert (e["t"], e["kind"], e["rec"]["title"]) == ("rec", "notes", "Not")
        shared.ali("PUT", shared.base + "/cizimler/b1", {"name": "Ç"})
        assert v.receive_json()["board"]["name"] == "Ç"
        shared.ali("POST", shared.base + "/cizimler/b1/ogeler", ops(box("a"), src="sekme"))
        e = v.receive_json()
        assert (e["t"], e["src"], e["set"][0]["id"]) == ("els", "sekme", "a")


def test_seed_elements_pass_validation(env):
    """Every record that came from v1 must be saveable again unchanged."""
    env.load(SEED)
    for pid in ("w124-konfor", "w124-motor"):
        base = f"/api/projeler/{pid}"
        for kind, rows in env.ali("GET", base + "/kayitlar").json().items():
            for r in rows:
                d = {k: v for k, v in r.items() if k not in ("id", "at", "version", "by", "byId", "editor", "editedAt")}
                assert env.ali("PUT", f"{base}/kayitlar/{kind}/{r['id']}", {"version": r["version"], "data": d}).status_code == 200
        for b in env.ali("GET", base + "/cizimler").json():
            r = env.ali("POST", f"{base}/cizimler/{b['id']}/ogeler", ops(*b["els"]))
            assert r.status_code == 200 and not r.json()["conflicts"], r.text
    assert stored(env) == SEED


def test_backup_roundtrip(env):
    env.load(SEED)
    base = "/api/projeler/w124-konfor/kayitlar"
    env.ali("PUT", base + "/subs/s1", {"version": 0, "data": {"name": "Ön ECU"}})
    env.ali("PUT", base + "/decisions/k1", {"version": 0, "data": {"title": "Karar"}})
    say(env.ali, "w124-konfor", "yeni mesaj")
    env.ali("PUT", base + "/comments/c1", {"version": 0, "data": {"kind": "decisions", "to": "k1", "text": "olur"}})
    env.ali("PUT", base + "/links/l1", {"version": 0, "data": {"a": {"kind": "decisions", "id": "k1"}, "b": {"kind": "boards", "id": "b1"}}})
    env.ali("PUT", "/api/projeler/w124-konfor/cizimler/b1", {"name": "Genel", "sub": "s1",
            "version": env.db("fetchval", "SELECT version FROM boards WHERE project_id='w124-konfor' AND id='b1'")})
    before = stored(env)
    assert before["projects/w124-konfor/comments/c1"]["text"] == "olur"
    baks = [env.ali("GET", f"/api/projeler/{p}/yedek").json() for p in ("w124-konfor", "w124-motor")]
    env.db("execute", "TRUNCATE projects CASCADE")
    for b in baks:
        env.load(b)
    assert stored(env) == before
    assert env.db("fetchval", "SELECT sub FROM boards WHERE project_id='w124-konfor' AND id='b1'") == "s1"
    assert {r["id"]: r["by"] for r in env.ali("GET", base).json()["decisions"]}["k1"] == "Ali"
    assert env.db("fetchval", "SELECT author_id::text FROM messages WHERE text='yeni mesaj'") == env.ali.id


def test_headers(env):
    h = env.c.get("/").headers
    assert "script-src 'self'" in h["content-security-policy"] and h["x-content-type-options"] == "nosniff"
    assert env.c.get("/api/ayar").headers["cache-control"] == "no-store"


# ---- Claude ----
from types import SimpleNamespace as NS  # noqa: E402

from app import claude  # noqa: E402

def until_end(ws):
    """Live events arriving until the Claude answer ends."""
    seen = []
    while not seen or seen[-1].get("state") not in ("end", "error"):
        seen.append(ws.receive_json())
    return seen


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
text_block = lambda t: NS(type="text", text=t)
tool_block = lambda name, args, i="tu1": NS(type="tool_use", id=i, name=name, input=args)


def reply(*blocks, stop=None, model="claude-opus-5-6"):
    stop = stop or ("tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn")
    return NS(content=list(blocks), stop_reason=stop, model=model,
              usage=NS(input_tokens=1000, output_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=0))


@pytest.fixture
def ai(env, monkeypatch):
    """Claude on, scripted answers in order instead of the model. calls: what went to the model."""
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "sahte")
    env.pid = new_project(env.ali, "Araba")["id"]
    env.base = f"/api/projeler/{env.pid}"
    env.ali("PUT", f"{env.base}/uyeler/{env.veli.id}")
    env.script, env.calls = [], []

    async def turn(system, messages, on_text, web=False, on_search=None):
        env.calls.append({"system": system, "web": web, "messages": json.loads(json.dumps(messages, default=lambda o: vars(o)))})
        step = env.script.pop(0)
        if isinstance(step, Exception):
            raise step
        for b in step.content:
            if b.type == "text":
                await on_text(b.text)
        return step
    monkeypatch.setattr(claude, "turn", turn)

    def ask(who, text, **more):
        r = who("POST", env.base + "/mesajlar", {"id": str(uuid4()), "text": text, "ask": True, **more})
        assert r.status_code == 201, r.text

        async def wait():
            if env.pid in claude.running:
                await claude.running[env.pid]
        env.c.portal.call(wait)
        return r.json()
    env.ask = ask
    env.msgs = lambda: env.ali("GET", env.base + "/mesajlar").json()["msgs"]
    return env


def test_claude_required(env, monkeypatch):
    """The app locks when there is no Claude API key, the model is not Claude, or the key was rejected."""
    pid = new_project(env.ali)["id"]
    assert env.ali("GET", "/api/ayar").json()["claude"] == "ok" and env.ali("GET", "/api/ben").json()["claude"] is True
    assert config.CLAUDE_API_URL == "http://closed:9" and str(claude.client().base_url).startswith("http://closed:9")  # ANTHROPIC_BASE_URL is not read

    def locked(why):
        s = env.ali("GET", "/api/ayar").json()
        assert s["claude"] == why and s["kilit"], s
        for m, p, b in [("GET", "/api/ben", None), ("GET", "/api/projeler", None), ("GET", f"/api/projeler/{pid}/mesajlar", None),
                        ("POST", f"/api/projeler/{pid}/mesajlar", {"id": str(uuid4()), "text": "x"}), ("GET", "/auth/google/login", None)]:
            r = env.ali(m, p, b)
            assert r.status_code == 503 and r.json()["kilit"] == why, (m, p, r.status_code)
        assert env.c.get("/api/saglik").status_code == 200 and env.c.get("/").status_code == 200  # so the lock screen can load
        with pytest.raises(WebSocketDisconnect), env.ali.ws() as w:
            w.receive_text()
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    locked("yok")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "sahte")
    for other in ("gpt-5", "gemini-2.5-pro", "llama3"):
        monkeypatch.setattr(config, "CLAUDE_MODEL", other)
        locked("model")
    monkeypatch.setattr(config, "CLAUDE_MODEL", "claude-opus-5-6")

    class Models:
        err = None

        async def list(self, **_):
            if self.err:
                raise self.err
    models = Models()
    monkeypatch.setattr(claude, "client", lambda: NS(models=models))
    resp = lambda code: NS(status_code=code, headers={}, request=None)
    models.err = claude.anthropic.AuthenticationError("bad key", response=resp(401), body=None)
    assert env.c.portal.call(claude.verify) == "gecersiz"
    locked("gecersiz")
    models.err = claude.anthropic.APIConnectionError(request=None)  # an outage neither opens nor closes the lock
    assert env.c.portal.call(claude.verify) == "gecersiz"
    models.err = None
    assert env.c.portal.call(claude.verify) == "ok" and env.ali("GET", "/api/ben").status_code == 200
    models.err = claude.anthropic.APIConnectionError(request=None)
    assert env.c.portal.call(claude.verify) == "ok"


def test_claude_answers_and_saves(ai):
    ali, veli, base = ai.ali, ai.veli, ai.base
    ali("PUT", base + "/kayitlar/subs/s1", {"version": 0, "data": {"name": "Ön ECU"}})
    say(veli, ai.pid, "röleyi ben alırım")
    ai.script += [reply(text_block("Ekliyorum."), tool_block("save_records", {"kind": "tasks", "records": [
        {"title": "Röle al", "status": "todo", "sub": "ön ecu", "assignee": "veli"}]})), reply(text_block("İşi Veli'ye yazdım."))]
    with veli.ws() as v:
        v.receive_json()
        assert "claudeErr" not in ai.ask(ali, "bunu iş olarak kaydet")
        seen = until_end(v)
    kinds = [e["t"] + ":" + e.get("state", "") for e in seen]
    assert kinds[:3] == ["msg:", "project:", "claude:start"] and "rec:" in kinds and "claude:tool" in kinds and kinds[-3:] == ["msg:", "project:", "claude:end"]
    last = ai.msgs()[-1]
    assert (last["role"], last["text"], last["acts"], last["asker"]) == ("claude", "Ekliyorum.\n\nİşi Veli'ye yazdım.", ["İş eklendi: Röle al"], "Ali")
    assert next(e for e in seen if e["t"] == "msg" and e["msg"]["role"] == "claude")["msg"]["id"] == last["id"]
    task = ali("GET", base + "/kayitlar").json()["tasks"][0]
    assert (task["title"], task["sub"], task["assignee"], task["by"]) == ("Röle al", "s1", veli.id, "Ali")
    row = next(r for r in logs(ali, base)["rows"] if r["kind"] == "tasks")
    assert row["by"] == "Ali" and row["detail"]["claude"] is True  # on behalf of whoever asked, with the Claude mark
    # sent to the model: project data, the asker, the conversation (with author names), the tool result
    first, second = ai.calls
    assert "PROJECT: Araba" in first["system"] and "Asker: Ali" in first["system"] and "Reply language: Turkish" in first["system"] and "s1|Ön ECU" in first["system"]
    assert first["messages"] == [{"role": "user", "content": [{"type": "text", "text": "Veli: röleyi ben alırım\n\nAli: bunu iş olarak kaydet"}]}]
    result = second["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and json.loads(result["content"])["ids"] == [task["id"]] and "is_error" not in result
    # usage record: two calls, 1000 input + 100 output = 0.006 dollars
    u = ali("GET", "/api/claude").json()
    assert u["on"] and u["used"] == 0.01 and u["people"] == [{"name": "Ali", "used": 0.01, "calls": 2}]
    assert float(ai.db("fetchval", "SELECT sum(cost_usd) FROM claude_usage")) == pytest.approx(0.012)
    assert "people" not in veli("GET", "/api/claude").json() and veli("GET", "/api/claude").json()["used"] == 0
    # update: only the given field changes; the second answer sees the previous one too
    ai.script += [reply(tool_block("save_records", {"kind": "tasks", "records": [{"id": task["id"], "status": "done"}]})), reply(text_block("Bitti."))]
    ai.ask(veli, "@claude bitti olarak işaretle")
    task = ali("GET", base + "/kayitlar").json()["tasks"][0]
    assert (task["status"], task["title"], task["assignee"]) == ("done", "Röle al", veli.id)
    assert [m["role"] for m in ai.calls[2]["messages"]] == ["user", "assistant", "user"] and ai.msgs()[-1]["acts"] == ["İş güncellendi: Röle al"]


def test_claude_mention_without_checkbox(ai):
    ai.script.append(reply(text_block("Buradayım.")))
    ai.ali("POST", ai.base + "/mesajlar", {"id": str(uuid4()), "text": "selam @Claude"})
    ai.c.portal.call(lambda: claude.running.get(ai.pid) or claude.asyncio.sleep(0))
    assert ai.msgs()[-1]["text"] == "Buradayım."
    say(ai.ali, ai.pid, "claude@x.com adresine yaz")  # the name inside an e-mail address does not summon it
    assert not ai.calls[1:] and ai.pid not in claude.running


def test_claude_tool_errors_change_nothing(ai):
    bad = [{"kind": "parts", "records": [{"name": "İyi parça"}, {"name": "Kötü", "status": "yok"}]},  # if one is invalid, none
           {"kind": "tasks", "records": [{"id": "olmayan", "status": "done"}]}, {"kind": "tasks", "records": [{"title": "x", "sub": "yok"}]},
           {"kind": "firms", "records": [{"name": "x"}]}, {"kind": "parts", "records": "x"}, "bozuk"]
    ai.script += [reply(*[tool_block("save_records", b, f"t{n}") for n, b in enumerate(bad)], tool_block("sil_hepsini", {}, "t9")),
                  reply(text_block("Kaydedemedim."))]
    ai.ask(ai.ali, "kaydet")
    results = ai.calls[1]["messages"][-1]["content"]
    assert len(results) == 7 and all(r["is_error"] for r in results) and "record 2 (Kötü)" in results[0]["content"]
    recs = ai.ali("GET", ai.base + "/kayitlar").json()
    assert recs["parts"] == recs["tasks"] == [] and ai.msgs()[-1]["acts"] == []


def drawing(who, base, bid):
    els = next(b for b in who("GET", base + "/cizimler").json() if b["id"] == bid)["els"]
    return {k + "s": [{**e["data"], "id": e["id"], "by": e["by"]} for e in els if e["kind"] == k] for k in ("item", "wire")}


def test_claude_draws(ai):
    ali, base = ai.ali, ai.base
    args = {"new_board": "Far devresi", "items": [
        {"id": "aku", "type": "battery", "x": 3, "y": 0}, {"id": "role", "type": "relay", "x": 200, "y": 0, "label": "Far rölesi"},
        {"id": "ecu", "type": "box", "x": 205, "y": 10, "label": "ECU", "pinsL": ["12V", "GND"], "pinsR": ["FAR"]}, {"id": "x y.z", "type": "uydurma", "x": 900, "y": 0}],
        "wires": [{"from": "aku.+", "to": "role.30"}, {"from": "ecu.FAR", "to": "role.86", "color": "blue", "label": "tetik"},
                  {"from": "ecu.YOK", "to": "role.85"}, {"from": "hayalet.1", "to": "role.85"}]}
    ai.script += [reply(tool_block("edit_drawing", args)), reply(text_block("Çizdim."))]
    with ai.veli.ws() as v:
        v.receive_json()
        ai.ask(ali, "far devresini çiz")
        seen = until_end(v)
    assert [e["t"] for e in seen if e["t"] in ("board", "els")] == ["board", "els"]
    out = json.loads(ai.calls[1]["messages"][-1]["content"][0]["content"])
    assert out["items"] == 4 and out["wires"] == 2 and out["board"]["name"] == "Far devresi"
    assert sorted(out["warnings"]) == ["ecu.YOK: no such pin, available: 12V, GND, FAR", "no such item: hayalet.1", "role overlaps ecu", "unknown type uydurma, used box"]
    bid = out["board"]["id"]
    d = drawing(ali, base, bid)
    items, wires = {i["id"]: i for i in d["items"]}, d["wires"]
    assert set(items) == {"aku", "role", "ecu", "x_y_z"} and items["aku"]["x"] == 0 and items["ecu"]["pinsL"] == ["12V", "GND"] and items["role"]["by"] == "Ali"
    assert sorted((w["a"]["i"], w["b"]["p"], w["color"], w.get("label")) for w in wires) == [("aku", "30", "red", None), ("ecu", "86", "blue", "tetik")]
    assert ai.msgs()[-1]["acts"] == ["Çizim güncellendi (Far devresi): 4 parça, 2 kablo"]
    rows = [r for r in logs(ali, base)["rows"] if r["kind"] == "boards"]
    assert [r["action"] for r in rows] == ["ciz", "ekle"] and all(r["detail"]["claude"] for r in rows)
    # editing the open drawing: only the given field changes, a removed item's wire goes too, the same wire is not added twice
    ai.script += [reply(tool_block("edit_drawing", {"items": [{"id": "ecu", "y": 200}], "remove": ["aku", "yok"],
                                                    "wires": [{"from": "ecu.FAR", "to": "role.86", "color": "purple"}]})), reply(text_block("Düzelttim."))]
    ai.ask(ali, "ecu'yu aşağı al, aküyü sil", board=bid)
    assert f'"id": "{bid}"' in ai.calls[2]["system"] and '"from": "aku.+"' in ai.calls[2]["system"]  # Claude sees the open drawing
    d = drawing(ali, base, bid)
    ecu = next(i for i in d["items"] if i["id"] == "ecu")
    assert (ecu["x"], ecu["y"], ecu["label"], ecu["pinsR"]) == (200, 200, "ECU", ["FAR"]) and len(d["items"]) == 3
    assert [(w["a"]["i"], w["color"]) for w in d["wires"]] == [("ecu", "purple")]
    assert json.loads(ai.calls[3]["messages"][-1]["content"][0]["content"])["warnings"] == ["no such item to remove: yok"]
    # nonexistent drawing
    ai.script += [reply(tool_block("edit_drawing", {"board": "yok", "items": []})), reply(text_block("Bulamadım."))]
    ai.ask(ali, "şuna çiz")
    assert ai.calls[5]["messages"][-1]["content"][0] == {"type": "tool_result", "tool_use_id": "tu1", "is_error": True, "content": "no such drawing: yok"}
    assert len(ali("GET", base + "/cizimler").json()) == 1


def test_claude_spending_limit(ai, monkeypatch):
    add = lambda who, usd: ai.db("execute", """INSERT INTO claude_usage (at,month,user_id,user_name,model,cost_usd)
                                              VALUES (0,$1,$2,'x','m',$3)""", claude.month(), who.id, usd)
    monkeypatch.setattr(config, "CLAUDE_USER_USD", 1.0)
    monkeypatch.setattr(config, "CLAUDE_TOTAL_USD", 1.5)
    add(ai.ali, 1)
    r = ai.ask(ai.ali, "bir şey sor")
    assert "sınırın (1 dolar) doldu" in r["claudeErr"] and not ai.calls and ai.msgs()[-1]["text"] == "bir şey sor"
    ai.script.append(reply(text_block("Buyur.")))
    assert "claudeErr" not in ai.ask(ai.veli, "ben sorayım")  # Veli's share is still there
    add(ai.veli, 0.5)
    assert "toplam Claude sınırı (1.5 dolar) doldu" in ai.ask(ai.veli, "bir daha")["claudeErr"] and len(ai.calls) == 1
    ai.db("execute", "UPDATE claude_usage SET month = '2000-01'")  # last month's spending does not count
    ai.script.append(reply(text_block("Yeni ay.")))
    assert "claudeErr" not in ai.ask(ai.ali, "şimdi?")
    # the tool loop stops when the limit is near
    monkeypatch.setattr(config, "CLAUDE_USER_USD", 0.005)
    ai.db("execute", "DELETE FROM claude_usage")
    ai.script += [reply(tool_block("save_records", {"kind": "notes", "records": [{"title": "n"}]})), reply(text_block("olmamalı"))]
    ai.ask(ai.ali, "not al")
    assert "sınır doldu" in ai.msgs()[-1]["text"] and len(ai.script) == 1
    assert claude.reserved == {} and claude.running == {}
    assert claude.cost_of("bilinmeyen-model", NS(input_tokens=1e6, output_tokens=0)) == 10  # an unknown model is priced as expensive


def test_claude_failures(ai):
    ai.script.append(RuntimeError("patladı"))
    with ai.ali.ws() as a:
        a.receive_json()
        ai.ask(ai.ali, "soru")
        seen = until_end(a)
    assert seen[-1]["state"] == "error" and "sorun oldu" in seen[-1]["text"] and "patladı" not in json.dumps(seen)
    assert [m["role"] for m in ai.msgs()] == ["user"]
    # if it breaks after a tool, the work done stays visible
    ai.script += [reply(text_block("Kaydediyorum."), tool_block("save_records", {"kind": "notes", "records": [{"title": "Not"}]})), RuntimeError("x")]
    ai.ask(ai.ali, "not al")
    last = ai.msgs()[-1]
    assert last["acts"] == ["Not eklendi: Not"] and last["text"].startswith("Kaydediyorum.") and "sorun oldu" in last["text"]
    ai.script.append(reply(text_block("yarım"), stop="refusal"))
    ai.ask(ai.ali, "soru")
    assert "cevap vermedi" in ai.msgs()[-1]["text"]
    ai.script.append(reply(tool_block("save_records", {"kind": "notes", "records": [{"title": "çalışmamalı"}]}), stop="max_tokens"))
    ai.ask(ai.ali, "soru")  # a truncated tool call is not executed
    assert len(ai.ali("GET", ai.base + "/kayitlar").json()["notes"]) == 1 and "kesildi" in ai.msgs()[-1]["text"]


def test_claude_one_answer_at_a_time(ai, monkeypatch):
    async def slow(system, messages, on_text):
        await claude.asyncio.sleep(0.3)
        await on_text("geldim")
        return reply(text_block("geldim"))
    monkeypatch.setattr(claude, "turn", slow)
    first = ai.ali("POST", ai.base + "/mesajlar", {"id": str(uuid4()), "text": "bir", "ask": True}).json()
    second = ai.ask(ai.veli, "iki")
    assert "claudeErr" not in first and "şu an bu projede cevap yazıyor" in second["claudeErr"]
    assert [m["text"] for m in ai.msgs()] == ["bir", "iki", "geldim"]


def test_claude_stays_inside_project(ai):
    other = new_project(ai.veli, "Gizli")["id"]
    ai.veli("PUT", f"/api/projeler/{other}/kayitlar/notes/n1", {"version": 0, "data": {"title": "Gizli not"}})
    ai.veli("PUT", f"/api/projeler/{other}/cizimler/gb", {"name": "Gizli çizim"})
    ai.script += [reply(tool_block("save_records", {"kind": "notes", "records": [{"id": "n1", "title": "ele geçti"}]}, "a"),
                        tool_block("edit_drawing", {"board": "gb", "items": [{"id": "z", "type": "lamp"}]}, "b")), reply(text_block("olmadı"))]
    ai.ask(ai.ali, "öbür projeyi değiştir", board="gb")
    assert "Gizli" not in ai.calls[0]["system"] and all(r["is_error"] for r in ai.calls[1]["messages"][-1]["content"])
    assert ai.veli("GET", f"/api/projeler/{other}/kayitlar").json()["notes"][0]["title"] == "Gizli not"
    stranger = Env(ai.c).user("yabanci@x.com")
    assert stranger("POST", ai.base + "/mesajlar", {"id": str(uuid4()), "text": "x", "ask": True}).status_code == 404 and len(ai.calls) == 2


# ---- photo ----
def upload(who, base, body=PNG, origin=config.PUBLIC_URL):
    who.c.cookies.clear()
    return who.c.post(base + "/dosyalar", content=body, headers={"cookie": who.cookie, "origin": origin})


def test_photos(ai):
    ali, veli, base = ai.ali, ai.veli, ai.base
    stranger = Env(ai.c).user("yabanci@x.com")
    assert upload(stranger, base).status_code == 404 and upload(ali, base, origin="https://kotu.example").status_code == 403
    assert upload(ali, base, b"<svg onload=alert(1)>").status_code == 415 and upload(ali, base, PNG + b"0" * 6_000_000).status_code == 413
    fid = upload(ali, base).json()["id"]
    r = ali("GET", f"{base}/dosyalar/{fid}")
    assert r.headers["cache-control"].startswith("private") and "immutable" in r.headers["cache-control"]
    assert r.content == PNG and r.headers["content-type"] == "image/png" and r.headers["x-content-type-options"] == "nosniff"
    assert stranger("GET", f"{base}/dosyalar/{fid}").status_code == 404
    assert stranger("GET", f"{base}/dosyalar/{fid}").headers["cache-control"] == "no-store"
    other = new_project(ali, "Başka")["id"]
    assert ali("GET", f"/api/projeler/{other}/dosyalar/{fid}").status_code == 404  # a file cannot be read from another project
    send = lambda who, **b: who("POST", base + "/mesajlar", {"id": str(uuid4()), **b})
    assert send(veli, text="", img=[fid]).status_code == 400  # someone else's upload cannot be attached
    assert send(ali, text="").status_code == 422 and send(ali, text="x", img=["../../etc/passwd"]).status_code == 422
    ai.script.append(reply(text_block("Bir röle görüyorum.")))
    m = ai.ask(ali, "", img=[fid])
    assert m["img"] == [fid] and ai.msgs()[0]["img"] == [fid]
    assert send(ali, text="yine", img=[fid]).status_code == 400  # a photo attaches to one message only
    content = ai.calls[0]["messages"][-1]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/png" and content[1]["text"] == "Ali: "
    assert ali("GET", "/api/projeler").json()[0]["last"].startswith("Claude:")
    # deleting the message removes the file too
    path = Path(config.FILES_DIR) / fid
    assert path.exists()
    assert ali("DELETE", f"{base}/mesajlar/{m['id']}").status_code == 204
    assert not path.exists() and ali("GET", f"{base}/dosyalar/{fid}").status_code == 404
    # and so does deleting the project
    fid2 = upload(ali, base).json()["id"]
    p = ali("GET", "/api/projeler").json()
    p = next(x for x in p if x["id"] == ai.pid)
    ali("PUT", base, {"name": "Araba", "archived": True, "version": p["version"]})
    assert ali("DELETE", base).status_code == 204 and not (Path(config.FILES_DIR) / fid2).exists()


# ---- message editing ----
def test_edit_message(env):
    pid = new_project(env.ali)["id"]
    base = f"/api/projeler/{pid}"
    env.ali("PUT", f"{base}/uyeler/{env.veli.id}")
    old, last = say(env.ali, pid, "ilk").json(), say(env.ali, pid, "yanlis yazdim").json()
    assert env.veli("PUT", f"{base}/mesajlar/{last['id']}", {"text": "ele geçti"}).status_code == 403
    assert env.ali("PUT", f"{base}/mesajlar/{last['id']}", {"text": "  "}).status_code == 422
    assert env.ali("PUT", f"{base}/mesajlar/yok", {"text": "x"}).status_code == 404
    with env.veli.ws() as v:
        v.receive_json()
        m = env.ali("PUT", f"{base}/mesajlar/{last['id']}", {"text": "doğrusu bu"}).json()
        e = v.receive_json()
        assert (e["t"], e["msg"]["text"], e["msg"]["id"]) == ("msg_edit", "doğrusu bu", last["id"]) and e["msg"]["edited"]
        assert v.receive_json()["project"]["last"] == "Ali: doğrusu bu"
        env.ali("PUT", f"{base}/mesajlar/{old['id']}", {"text": "ilk mesaj"})  # editing an old message does not change the list summary
        assert v.receive_json()["t"] == "msg_edit" and v.receive_json()["project"]["last"] == "Ali: doğrusu bu"
    msgs = env.ali("GET", base + "/mesajlar").json()["msgs"]
    assert [(x["text"], bool(x["edited"]), x["at"]) for x in msgs] == [("ilk mesaj", True, old["at"]), ("doğrusu bu", True, m["at"])]
    row = logs(env.ali, base)["rows"][0]
    assert (row["action"], row["kind"], row["detail"]) == ("degis", "mesaj", {})  # the text is not written to the history
    n = env.db("fetchval", "SELECT count(*) FROM audit")
    assert env.ali("PUT", f"{base}/mesajlar/{last['id']}", {"text": "doğrusu bu"}).status_code == 200  # same text: not counted as a change
    assert env.db("fetchval", "SELECT count(*) FROM audit") == n


# ---- notifications ----
from app import push as pushmod  # noqa: E402


def push_keys():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    pub = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {"p256dh": pushmod.b64(pub), "auth": pushmod.b64(b"0123456789abcdef")}


@pytest.fixture
def push(env, monkeypatch):
    env.sent = []

    def deliver(sub, payload, private):
        env.sent.append((sub["endpoint"], json.loads(payload)))
        return 410 if "olu" in sub["endpoint"] else 201
    monkeypatch.setattr(pushmod, "deliver", deliver)
    env.pid = new_project(env.ali, "Araba")["id"]
    env.ali("PUT", f"/api/projeler/{env.pid}/uyeler/{env.veli.id}")

    async def settle():
        await pushmod.asyncio.gather(*pushmod.tasks)
    env.settle = lambda: env.c.portal.call(settle)
    return env


def test_push_subscribe(push):
    ali, veli, k = push.ali, push.veli, push_keys()
    key = ali("GET", "/api/bildirim").json()["key"]
    assert len(pushmod.base64.urlsafe_b64decode(key + "=")) == 65 and veli("GET", "/api/bildirim").json()["key"] == key  # a single key, persistent
    for bad in ("http://fcm.googleapis.com/x", "https://kotu.example/x", "https://fcm.googleapis.com.kotu.example/x", "https://10.0.0.5/x",
                "https://fcm.googleapis.com:8443/x", "https://evilpush.apple.com/x"):
        assert veli("POST", "/api/bildirim", {"endpoint": bad, **k}).status_code == 400, bad
    assert veli("POST", "/api/bildirim", {"endpoint": "https://fcm.googleapis.com/fcm/send/v1", "p256dh": "<b>", "auth": k["auth"]}).status_code == 422
    for url in ("https://fcm.googleapis.com/fcm/send/v1", "https://web.push.apple.com/olu", "https://updates.push.services.mozilla.com/wpush/v2/x"):
        assert veli("POST", "/api/bildirim", {"endpoint": url, **k}).status_code == 204
    push.c.cookies.clear()
    assert push.c.get("/api/bildirim").status_code == 401
    # Ali writes: it goes to Veli, not to the writer; a dead subscription is deleted
    ali("POST", "/api/bildirim", {"endpoint": "https://fcm.googleapis.com/fcm/send/ali", **k})
    say(ali, push.pid, "röle geldi")
    push.settle()
    assert sorted(e for e, _ in push.sent) == ["https://fcm.googleapis.com/fcm/send/v1", "https://updates.push.services.mozilla.com/wpush/v2/x", "https://web.push.apple.com/olu"]
    assert push.sent[0][1] == {"title": "Araba", "body": "Ali: röle geldi", "pid": push.pid}
    assert push.db("fetchval", "SELECT count(*) FROM push_subs WHERE user_id=$1", veli.id) == 2
    # no notification while the page is being viewed; it is sent if the tab is in the background
    push.sent.clear()
    with veli.ws() as v:
        v.receive_json()
        say(ali, push.pid, "bakıyorsun")
        push.settle()
        assert not push.sent
        v.send_text("h")
        for _ in range(50):
            if app.state.hub.hidden:
                break
            time.sleep(0.02)
        say(ali, push.pid, "arkadasın")
        push.settle()
        assert len(push.sent) == 2
    # nothing goes to a non-member from another project
    push.sent.clear()
    say(ali, new_project(ali, "Özel")["id"], "gizli")
    push.settle()
    assert not push.sent
    # only the owner deletes a subscription; signing out removes the subscription too
    assert ali("DELETE", "/api/bildirim", {"endpoint": "https://fcm.googleapis.com/fcm/send/v1"}).status_code == 204
    assert push.db("fetchval", "SELECT count(*) FROM push_subs WHERE user_id=$1", veli.id) == 2
    veli.c.cookies.clear()
    assert veli.c.post("/auth/cikis", headers={"cookie": veli.cookie, **ORIGIN}).status_code == 204
    assert push.db("fetchval", "SELECT count(*) FROM push_subs WHERE user_id=$1", veli.id) == 0


def test_push_is_encrypted_and_signed(env, monkeypatch):
    """Real library: the request goes to the push service encrypted and signed (without touching the network)."""
    calls = []

    class Session:
        def post(self, url, data=None, headers=None, **_):
            calls.append((url, data, headers))
            return NS(status_code=201, text="", headers={})
    real = pushmod.webpush
    monkeypatch.setattr(pushmod, "webpush", lambda *a, **k: real(*a, requests_session=Session(), **k))
    private = env.c.portal.call(pushmod.keys, app.state.db)["private"]
    code = pushmod.deliver({"endpoint": "https://fcm.googleapis.com/fcm/send/x", **push_keys()}, '{"body":"gizli metin"}', private)
    url, data, headers = calls[0]
    low = {k.lower(): v for k, v in headers.items()}
    assert code == 201 and url.endswith("/x") and b"gizli" not in data and low["content-encoding"] == "aes128gcm" and low["authorization"].startswith("vapid ")
    assert pushmod.deliver({"endpoint": "https://fcm.googleapis.com/x", "p256dh": "bozuk", "auth": "bozuk"}, "{}", private) == 0  # a broken key does not crash it


def test_claude_web_search(ai):
    """Web search turns on only when asked; sources stay in the message, the search fee is added to spending, a paused search continues."""
    ai.script.append(reply(text_block("aramadan cevap")))
    ai.ask(ai.ali, "selam")
    assert ai.calls[-1]["web"] is False and ai.msgs()[-1]["src"] == []
    before = ai.ali("GET", "/api/claude").json()["used"]
    cite = lambda u, t: NS(type="web_search_result_location", url=u, title=t, cited_text="x", encrypted_index="e")
    paused = reply(text_block("Bakıyorum. "), NS(type="server_tool_use", id="srvtoolu_1", name="web_search", input={"query": "BTS432E2 fiyat"}), stop="pause_turn")
    done = reply(NS(type="text", text="Parça 3 dolar civarında.", citations=[cite("https://ornek.com/a", "Örnek"), cite("https://ornek.com/a", "Örnek"), cite("javascript:alert(1)", "kötü")]))
    for r in (paused, done):
        r.usage.server_tool_use = NS(web_search_requests=50)
    ai.script += [paused, done]
    r = ai.ali("POST", ai.base + "/mesajlar", {"id": str(uuid4()), "text": "fiyatı ne", "web": True})  # web alone also asks Claude
    assert r.status_code == 201

    async def wait():
        if ai.pid in claude.running:
            await claude.running[ai.pid]
    ai.c.portal.call(wait)
    assert ai.calls[-1]["web"] is True and "Web search is on" in ai.calls[-1]["system"]
    assert ai.calls[-1]["messages"][-1]["role"] == "assistant"  # the paused answer was sent back as is
    m = ai.msgs()[-1]
    assert m["role"] == "claude" and "3 dolar" in m["text"] and m["src"] == [{"url": "https://ornek.com/a", "title": "Örnek"}]
    assert ai.ali("GET", "/api/claude").json()["used"] - before >= 0.99  # 100 searches × 0.01 dollars


def test_board_versions(shared):
    """Saving a version, not saving the same state twice, restoring (reaches the other screen element by element, the previous state is kept)."""
    ali, veli, base = shared.ali, shared.veli, shared.base
    ali("PUT", base + "/cizimler/v1", {"name": "Sürümlü"})
    s = ali("POST", base + "/cizimler/v1/ogeler", ops(box("a"), box("c"), wire("w", "a", "c"))).json()["saved"]
    assert ali("GET", base + "/cizimler/v1/surumler").json() == []
    assert ali("POST", base + "/cizimler/yok/surumler", {}).status_code == 404
    v = ali("POST", base + "/cizimler/v1/surumler", {"note": "ilk hâl"}).json()
    assert len(v) == 1 and (v[0]["by"], v[0]["note"], v[0]["count"]) == ("Ali", "ilk hâl", 3)
    assert len(veli("POST", base + "/cizimler/v1/surumler", {"note": "aynısı"}).json()) == 1
    c = next(e for e in s if e["id"] == "c")
    assert veli("POST", base + "/cizimler/v1/ogeler", ops(rm(c), box("d"))).status_code == 200
    with ali.ws() as a:
        a.receive_json()
        r = veli("POST", f"{base}/cizimler/v1/surumler/{v[0]['id']}/geri")
        assert r.status_code == 200 and r.json() == {"set": 2, "del": 1}, r.text
        e = a.receive_json()
        assert e["t"] == "els" and e["src"] == "surum" and sorted(x["id"] for x in e["set"]) == ["c", "w"] and [x["id"] for x in e["del"]] == ["d"]
    after = veli("GET", base + "/cizimler/v1/surumler").json()
    assert [(x["note"], x["count"], x["by"]) for x in after] == [("Geri yüklemeden önceki hâl", 2, "Veli"), ("ilk hâl", 3, "Ali")]
    assert veli("POST", f"{base}/cizimler/v1/surumler/{v[0]['id']}/geri").json() == {"set": 0, "del": 0}  # already in that state
    assert veli("POST", f"{base}/cizimler/v1/surumler/yok/geri").status_code == 404
    acts = [r["action"] for r in logs(ali, base)["rows"] if r["title"] == "Sürümlü"]
    assert "surum" in acts and acts.count("geri") == 2
    b = next(x for x in ali("GET", base + "/cizimler").json() if x["id"] == "v1")
    assert ali("DELETE", f"{base}/cizimler/v1?version={b['version']}").status_code == 204
    assert ali("GET", base + "/cizimler/v1/surumler").json() == []  # deleted together with the drawing


def test_symbol_library(ai):
    """Shared library: a box template is stored without position, goes live to everyone, enters Claude's context, is deleted."""
    ali, veli = ai.ali, ai.veli
    assert ai.c.get("/api/semboller").status_code == 401
    body = {"name": " Nucleo F4 ", "data": {"type": "box", "label": "Nucleo", "pinsL": ["5V", "GND"], "pinsR": ["PA0"], "x": 500, "note": "gizli"}}
    with veli.ws() as v:
        v.receive_json()
        r = ali("PUT", "/api/semboller/s1", body)
        assert r.status_code == 200, r.text
        assert r.json()["name"] == "Nucleo F4" and r.json()["data"] == {"type": "box", "label": "Nucleo", "pinsL": ["5V", "GND"], "pinsR": ["PA0"]}
        e = v.receive_json()
        assert e["t"] == "sym" and e["sym"]["id"] == "s1" and e["sym"]["by"] == "Ali"
    assert ali("PUT", "/api/semboller/s2", {"name": "Lamba", "data": {"type": "lamp"}}).status_code == 422
    assert ali("PUT", "/api/semboller/s3", {"name": "Bozuk", "data": {"type": "box", "pinsL": "x"}}).status_code == 422
    assert [s["name"] for s in veli("GET", "/api/semboller").json()] == ["Nucleo F4"]
    ai.script.append(reply(text_block("tamam")))
    ai.ask(ali, "nucleo çiz")
    assert "Nucleo F4 [box, left: 5V,GND; right: PA0]" in ai.calls[-1]["system"]
    assert veli("DELETE", "/api/semboller/s1").status_code == 204 and veli("DELETE", "/api/semboller/s1").status_code == 204
    assert ali("GET", "/api/semboller").json() == []
    rows = [r for r in ali("GET", "/api/gecmis").json()["rows"] if r["kind"] == "sembol"]
    assert [(r["by"], r["action"], r["title"]) for r in rows] == [("Veli", "sil", "Nucleo F4"), ("Ali", "ekle", "Nucleo F4")]


def test_reply_react_pin(env):
    pid = new_project(env.ali)["id"]
    base = f"/api/projeler/{pid}"
    env.ali("PUT", f"{base}/uyeler/{env.veli.id}")
    first = say(env.ali, pid, "röle **hangi** pine").json()
    r = env.veli("POST", f"{base}/mesajlar", {"id": str(uuid4()), "text": "30 numaraya", "re": first["id"]}).json()
    assert r["re"] == {"id": first["id"], "who": "Ali", "text": "röle hangi pine"}
    assert env.veli("POST", f"{base}/mesajlar", {"id": str(uuid4()), "text": "x", "re": "yok-boyle"}).json()["re"] is None
    url = f"{base}/mesajlar/{first['id']}"
    assert env.veli("POST", url + "/tepki", {"emoji": "<b>"}).status_code == 422
    assert env.veli("POST", f"{base}/mesajlar/yok/tepki", {"emoji": "👍"}).status_code == 404
    with env.ali.ws() as w:
        w.receive_json()
        m = env.veli("POST", url + "/tepki", {"emoji": "👍"}).json()
        assert m["react"] == {"👍": [{"id": env.veli.id, "name": "Veli"}]}
        e = w.receive_json()
        assert (e["t"], e["msg"]["react"]) == ("msg_edit", m["react"])
    assert [x["name"] for x in env.ali("POST", url + "/tepki", {"emoji": "👍"}).json()["react"]["👍"]] == ["Veli", "Ali"]
    env.veli("POST", url + "/tepki", {"emoji": "👍"})
    assert env.ali("POST", url + "/tepki", {"emoji": "👍"}).json()["react"] == {}  # a second press undoes it
    # pin: returned separately in the list, gone once removed
    assert env.veli("POST", url + "/sabit", {"on": True}).json()["pin"]["by"] == "Veli"
    n = env.db("fetchval", "SELECT count(*) FROM audit")
    env.ali("POST", url + "/sabit", {"on": True})  # already pinned: not counted as a change
    assert env.db("fetchval", "SELECT count(*) FROM audit") == n
    d = env.ali("GET", base + "/mesajlar?limit=1").json()
    assert [x["id"] for x in d["pins"]] == [first["id"]] and len(d["msgs"]) == 1
    assert env.ali("POST", url + "/sabit", {"on": False}).json()["pin"] is None
    assert env.ali("GET", base + "/mesajlar").json()["pins"] == []
    assert env.ali("PUT", url, {"text": "düzeltildi"}).json()["text"] == "düzeltildi"  # the extras survive an edit


def test_search(env):
    pid, other = new_project(env.ali, "Işık Projesi")["id"], new_project(env.veli, "Gizli")["id"]
    base = f"/api/projeler/{pid}"
    say(env.ali, pid, "Şasi kablosu ÇEKİLDİ mi")
    say(env.veli, other, "şasi gizli")
    env.veli("PUT", f"/api/projeler/{other}/kayitlar/notes/n1", {"version": 0, "data": {"title": "şasi notu"}})
    env.ali("PUT", f"{base}/kayitlar/parts/p1", {"version": 0, "data": {"name": "Röle", "note": "ŞASİ tarafına takılacak"}})
    env.ali("PUT", f"{base}/kayitlar/tasks/t1", {"version": 0, "data": {"title": "Sasi bağlantısını temizle"}})
    env.ali("PUT", f"{base}/cizimler/b1", {"name": "Ön kutu"})
    assert env.ali("POST", f"{base}/cizimler/b1/ogeler", ops(box("k1", label="Şasi barası"))).status_code == 200
    got = env.ali("GET", "/api/ara", None).status_code
    assert got == 422
    rows = env.ali("GET", "/api/ara?q=sasi").json()
    assert {(r["t"], r["id"]) for r in rows} == {("parts", "p1"), ("tasks", "t1"), ("boards", "b1"), ("msg", rows[-1]["id"])}
    assert all(r["pid"] == pid for r in rows)  # nothing comes from a project they are not a member of
    assert [r for r in rows if r["t"] == "boards"][0]["el"] == "k1"
    assert "ŞASİ tarafına" in [r for r in rows if r["t"] == "parts"][0]["text"]
    assert env.ali("GET", "/api/ara?q=çekildi").json()[0]["t"] == "msg"
    assert env.ali("GET", "/api/ara?q=%25%25").json() == []


def test_part_and_task_extras(env):
    pid = new_project(env.ali)["id"]
    base = f"/api/projeler/{pid}/kayitlar"
    part = {"name": "Röle", "qty": "4", "code": "V23134", "price": "12,50", "url": "https://ornek.test/role.pdf"}
    assert env.ali("PUT", f"{base}/parts/p1", {"version": 0, "data": part}).json()["url"] == part["url"]
    for bad in ("javascript:alert(1)", "ftp://x/y", "https://a b"):
        assert env.ali("PUT", f"{base}/parts/p2", {"version": 0, "data": {"name": "x", "url": bad}}).status_code == 422, bad
    t = env.ali("PUT", f"{base}/tasks/t1", {"version": 0, "data": {"title": "Kablo", "prio": "high", "checks": [{"t": " soy ", "done": True}, {"t": "lehimle"}]}}).json()
    assert t["checks"] == [{"t": "soy", "done": True}, {"t": "lehimle"}] and t["prio"] == "high"
    assert env.ali("PUT", f"{base}/tasks/t2", {"version": 0, "data": {"title": "x", "prio": "acil"}}).status_code == 422
    assert env.ali("PUT", f"{base}/tasks/t2", {"version": 0, "data": {"title": "x", "checks": [{"t": ""}]}}).status_code == 422
    env.ali("PUT", f"{base}/tasks/t1", {"version": t["version"], "data": {"title": "Kablo", "prio": "", "checks": [{"t": "soy", "done": True}, {"t": "lehimle", "done": True}]}})
    d = logs(env.ali, f"/api/projeler/{pid}")["rows"][0]["detail"]
    assert d["checks"] == ["✓ soy, ○ lehimle", "✓ soy, ✓ lehimle"] and d["prio"] == ["high", ""]


def test_push_assignment_and_reminder(push):
    ali, veli, k = push.ali, push.veli, push_keys()
    base = f"/api/projeler/{push.pid}/kayitlar/tasks"
    veli("POST", "/api/bildirim", {"endpoint": "https://fcm.googleapis.com/fcm/send/veli", **k})
    ali("POST", "/api/bildirim", {"endpoint": "https://fcm.googleapis.com/fcm/send/ali", **k})
    t = ali("PUT", f"{base}/t1", {"version": 0, "data": {"title": "Röleyi tak", "assignee": veli.id, "due": "2026-01-10"}}).json()
    push.settle()
    assert push.sent == [("https://fcm.googleapis.com/fcm/send/veli", {"title": "Araba", "body": "Ali sana bir iş verdi: Röleyi tak", "pid": push.pid})]
    push.sent.clear()
    ali("PUT", f"{base}/t1", {"version": t["version"], "data": {"title": "Röleyi tak!", "assignee": veli.id, "due": "2026-01-10"}})  # the assignee did not change
    ali("PUT", f"{base}/t2", {"version": 0, "data": {"title": "Kendi işim", "assignee": ali.id}})
    ali("PUT", f"{base}/t3", {"version": 0, "data": {"title": "Sahipsiz", "due": "2026-01-10"}})
    ali("PUT", f"{base}/t4", {"version": 0, "data": {"title": "Bitmiş", "due": "2026-01-01", "status": "done"}})
    push.settle()
    assert push.sent == []
    # due day: to the task's assignee, to everyone if unassigned; once per task and date
    remind = lambda day: push.c.portal.call(pushmod.remind, app, day)
    assert remind("2026-01-09") == 0
    with veli.ws() as v:  # the reminder is sent even while they are viewing
        v.receive_json()
        assert remind("2026-01-10") == 2
    assert sorted((e.rsplit("/", 1)[1], p["body"]) for e, p in push.sent) == [("ali", "Bugün son gün: Sahipsiz"), ("veli", "Bugün son gün: Röleyi tak!"), ("veli", "Bugün son gün: Sahipsiz")]
    push.sent.clear()
    assert remind("2026-01-11") == 0
    t = [x for x in ali("GET", f"/api/projeler/{push.pid}/kayitlar").json()["tasks"] if x["id"] == "t3"][0]
    ali("PUT", f"{base}/t3", {"version": t["version"], "data": {"title": "Sahipsiz", "due": "2026-01-05", "assignee": ali.id}})  # the date changed: reminded again
    push.settle()
    assert remind("2026-01-11") == 1 and [p["body"] for _, p in push.sent] == ["Son günü geçti: Sahipsiz"]


def test_wire_gauge_and_length(env):
    pid = new_project(env.ali)["id"]
    base = f"/api/projeler/{pid}/cizimler/b"
    env.ali("PUT", base, {"name": "Tesisat"})
    w = {"kind": "wire", "id": "w", "version": 0, "data": {"a": {"i": "a", "p": "1"}, "b": {"i": "b", "p": "1"}, "gauge": "0.75", "len": "1,2 m"}}
    r = env.ali("POST", base + "/ogeler", ops(box("a"), box("b", x=300), w)).json()
    assert [e["data"].get("gauge") for e in r["saved"] if e["kind"] == "wire"] == ["0.75"]
    w["data"]["gauge"] = "x" * 21
    assert env.ali("POST", base + "/ogeler", ops(w)).status_code == 422


def test_rate_limits(env, monkeypatch):
    c = env.c
    # attempts without sign-in: 429 past the limit, a signed-in person is unaffected
    monkeypatch.setitem(ratelimit.LIMITS, "girissiz", 5)
    c.cookies.clear()
    codes = [c.get("/api/projeler").status_code for _ in range(8)]
    assert codes == [401] * 5 + [429] * 3, codes
    assert c.get("/api/saglik").status_code == 200 and env.ali("GET", "/api/projeler").status_code == 200
    # sign-in endpoints
    ratelimit._seen.clear()
    monkeypatch.setitem(ratelimit.LIMITS, "giris", 3)
    c.cookies.clear()
    codes = [c.get("/auth/google/login").status_code for _ in range(5)]
    assert codes[:3] == [303] * 3 and codes[3:] == [429, 429] and c.get("/auth/google/login").headers["retry-after"] == "60"
    # overall limit and the window filling up
    ratelimit._seen.clear()
    monkeypatch.setitem(ratelimit.LIMITS, "hepsi", 4)
    assert [ratelimit.hit("1.2.3.4", "hepsi", now=100 + n) for n in range(6)] == [True] * 4 + [False] * 2
    assert ratelimit.hit("1.2.3.4", "hepsi", now=200) and ratelimit.hit("5.6.7.8", "hepsi", now=101)
    assert ratelimit.who("2a02:ff0:1:2:aaaa:bbbb:cccc:dddd") == ratelimit.who("2a02:ff0:1:2::1") != ratelimit.who("2a02:ff0:1:3::1")  # /64 for IPv6
    # socket
    ratelimit._seen.clear()
    monkeypatch.setitem(ratelimit.LIMITS, "hepsi", 1500)
    monkeypatch.setitem(ratelimit.LIMITS, "soket", 1)
    with env.ali.ws() as w:
        assert w.receive_json()["t"] == "hazir"
    with pytest.raises(WebSocketDisconnect), env.ali.ws() as w:
        w.receive_text()


def test_hardening_headers_and_body(env):
    r = env.c.get("/")
    for k, v in [("x-frame-options", "DENY"), ("strict-transport-security", "max-age=31536000"), ("cross-origin-opener-policy", "same-origin")]:
        assert r.headers[k] == v
    env.c.cookies.clear()
    big = env.c.post("/api/projeler", content=b"x" * 10, headers={"cookie": env.ali.cookie, "origin": config.PUBLIC_URL, "content-length": str(9 * 1024 * 1024)})
    assert big.status_code == 413


def test_denied_logins_do_not_flood_history(env, google, monkeypatch):
    monkeypatch.setattr(auth, "DENIED_PER_HOUR", 2)
    for n in range(4):
        assert google(email=f"yabanci{n}@x.com", sub=f"s{n}").headers["location"] == "/?hata=izin"
    assert env.db("fetchval", "SELECT count(*) FROM audit WHERE action='giris_red'") == 2
