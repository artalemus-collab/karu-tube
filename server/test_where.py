"""Tests for who counts as home (address.where): the internet must never pass for the house, whatever it writes.

    cd server && ../venv/bin/python test_where.py
"""
import types
import config, address

failed = 0
def ask(client, forwarded=None, public=""):
    config.C["server"]["public_url"] = public
    headers = {} if forwarded is None else {"x-forwarded-for": forwarded}
    return address.where(types.SimpleNamespace(client=types.SimpleNamespace(host=client), headers=headers))[1]
def check(name, got, want):
    global failed
    failed += got != want
    print(("PASS " if got == want else "FAIL ") + name)

PUB = "https://karu.example.ts.net"
check("this machine, nothing public: home", ask("127.0.0.1"), False)
check("the home network: home", ask("192.168.1.20"), False)
check("the tailnet through the proxy: home", ask("127.0.0.1", "100.101.102.103", PUB), False)
check("the internet through the proxy", ask("127.0.0.1", "203.0.113.9", PUB), True)
check("...also with no public address set", ask("127.0.0.1", "8.8.8.8"), True)
check("a home address written by the asker, the proxy's last", ask("127.0.0.1", "192.168.1.20, 8.8.8.8", PUB), True)
check("the proxy without an address: the internet, to be safe", ask("127.0.0.1", None, PUB), True)
check("a server that rewrote the address (uvicorn --proxy-headers)", ask("8.8.8.8", "8.8.8.8", PUB), True)
check("nonsense for an address", ask("not-an-address"), True)
print("\nALL PASS" if not failed else f"\nFAILED: {failed}")
raise SystemExit(bool(failed))
