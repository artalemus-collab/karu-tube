"""Karu-tube on the internet (Funnel /tube/): only Karu-tube keys, Karu's own tokens refused, guessers shut out;
Alex makes codes for the others' profiles (Robin's iPhone); the Home Screen files.

    cd server && ../venv/bin/python -W error test_tube_public.py
"""
import os, tempfile, shutil, json
failed = 0
def check(name, ok, detail=""):
    global failed; failed += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"   [{detail}]" if detail and not ok else ""))

tmp = tempfile.mkdtemp()
import users; users.USERS.update(partner="Robin", home="Home")   # (as inside Karu, the house assistant)
import tube
tube.DB = os.path.join(tmp, "tube.db"); tube._conn = None
tube.users.TOKEN_FILE, tube.users.FILE = os.path.join(tmp, "token"), os.path.join(tmp, "karu_users.json")
open(tube.users.TOKEN_FILE, "w").write("master-token-for-tests")
tube.users.thread = lambda fn, *a, **k: None
tube.time.sleep = lambda s: None   # (a refusal with no address waits a second)
from fastapi import FastAPI
from fastapi.testclient import TestClient
app = FastAPI(); app.include_router(tube.router); app.include_router(tube.public)
cl = TestClient(app)
WHERE = [("100.64.1.2", False)]
tube._where = lambda request: WHERE[0]
M = {"X-Token": "master-token-for-tests"}

# from the tailnet: Karu's token works as before
check("tailnet: Karu's own token works", cl.get("/tube/v1/phones", headers=M).status_code == 200)
d = cl.get("/tube/v1/phones", headers=M).json()
check("Alex sees the others' profiles to connect", {o["id"] for o in d.get("others", [])} == {"partner", "home"}, str(d))
c = cl.post("/tube/v1/pair", headers=M, json={"for": "partner"}).json()
check("Alex makes a code for Robin, with the public address", c.get("for") == "partner" and len(c["code"]) == 6 and c["web"].endswith("/tube/"), str(c))

# from the internet
WHERE[0] = ("203.0.113.9", True)
r = cl.get("/tube/v1/home", headers=M)
check("internet: Karu's own token refused", r.status_code == 401 and "internet" in r.json()["detail"], r.text)
r = cl.post("/tube/pair", json={"code": c["code"], "name": "iPhone (Home Screen)"})
check("internet: Robin's iPhone pairs with the code", r.status_code == 200 and r.json()["id"] == "partner" and r.json()["token"].startswith("kt_"), r.text)
K = {"X-Token": r.json()["token"]}
check("internet: her key reads her profile", cl.get("/tube/v1/prefs", headers=K).status_code == 200)
check("internet: the code works only once", cl.post("/tube/pair", json={"code": c["code"]}).status_code == 404)
r = cl.post("/tube/v1/pair", headers=K, json={"for": "owner"})
check("her key can't make codes for Alex's profile", r.status_code == 403, r.text)
check("her own code is fine", cl.post("/tube/v1/pair", headers=K).json().get("for") == "partner")
d = cl.get("/tube/v1/phones", headers=K).json()
check("she sees only her own devices", "others" not in d and len(d["phones"]) == 1, str(d))
# a guesser: wrong keys -> shut out (the pairing code wrong above counted too)
for i in range(tube.FAIL_MAX): cl.get("/tube/v1/home", headers={"X-Token": f"kt_wrong{i}"})
r = cl.get("/tube/v1/prefs", headers=K)
check("internet: a guessing address is shut out, even with a good key", r.status_code == 429, r.text)
WHERE[0] = ("198.51.100.7", True)
check("another address isn't", cl.get("/tube/v1/prefs", headers=K).status_code == 200)
check("shut out from pairing too", (WHERE.__setitem__(0, ("203.0.113.9", True)) or cl.post("/tube/pair", json={"code": "123456"}).status_code) == 429)
WHERE[0] = ("100.64.1.2", False)
for i in range(tube.FAIL_MAX + 2): cl.get("/tube/v1/home", headers={"X-Token": f"kt_wrong{i}"})
check("tailnet: wrong keys don't shut anyone out", cl.get("/tube/v1/prefs", headers=K).status_code == 200)

# Alex disconnects Robin's iPhone
kid = cl.get("/tube/v1/phones", headers=M).json()["others"][0]["phones"]
kid = [o for o in cl.get("/tube/v1/phones", headers=M).json()["others"] if o["id"] == "partner"][0]["phones"][0]["id"]
cl.delete("/tube/v1/phones/" + kid, headers=M)
check("Alex disconnects her device: the key stops", cl.get("/tube/v1/prefs", headers=K).status_code == 401)

# the Home Screen files
m = cl.get("/tube/manifest.json").json()
check("manifest: standalone, scope /tube/", m["display"] == "standalone" and m["scope"] == "/tube/" and len(m["icons"]) == 2)
check("icons served", all(cl.get(f"/tube/icon-{n}.png").headers["content-type"] == "image/png" for n in (180, 192, 512)))
check("other icon sizes: 404", cl.get("/tube/icon-64.png").status_code == 404)

tube._conn.close(); shutil.rmtree(tmp, ignore_errors=True)
print("\nFAILED" if failed else "\nall passed"); raise SystemExit(failed)
