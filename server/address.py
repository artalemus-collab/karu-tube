"""Where a request comes from: the house, or the internet. (The same file in Karu, Karu Music and Karu-tube.)

    where(request) -> (address, from the internet?)
"""
import ipaddress
import config

_HOME_NETS = [ipaddress.ip_network(n) for n in config.C["server"]["home_networks"]]   # Tailscale's, unless you add yours


def is_home(a):
    """An address on this machine, the home network or the tailnet (anything else is the internet)."""
    try: a = ipaddress.ip_address(a)
    except ValueError: return False
    return a.is_loopback or a.is_private or any(a in n for n in _HOME_NETS)


def where(request):
    """Through a proxy (Tailscale, Caddy, nginx) the real address is the last entry of X-Forwarded-For: the one the proxy
    adds; earlier ones are whatever the asker wrote. A home address there is the house, anything else the internet.
    Through the proxy with no address: the internet, to be safe."""
    h = request.client.host if request.client else ""
    if h not in config.PROXIES: return h, bool(h) and not is_home(h)   # (straight to us from the internet, or a server that rewrote the address)
    fwd = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
    if not fwd: return ("proxy", True) if config.C["server"]["public_url"] else (h, False)   # nothing is on the internet: it's this machine itself
    try: a = ipaddress.ip_address(fwd); return fwd, not (a.is_loopback or any(a in n for n in _HOME_NETS))
    except ValueError: return "proxy", True
