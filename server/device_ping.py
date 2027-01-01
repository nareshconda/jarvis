"""Is a machine on the home network on? One ping each, side by side. Used by /api/device_ping (needs a login)."""
import ipaddress, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor

MOST = 12                      # addresses in one call; more than this and nothing is pinged
KEEP = 10                      # seconds an answer is remembered
_HOME = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")]
_pool = ThreadPoolExecutor(max_workers=MOST, thread_name_prefix="device-ping")
_seen, _lock = {}, threading.Lock()                # address -> (when asked, the running or finished ping)


def allowed(text):
    """The address, tidied, if it's a plain IPv4 one on a private network. Otherwise None."""
    try:
        ip = ipaddress.IPv4Address(text)
    except ValueError:
        return None
    return str(ip) if any(ip in n for n in _HOME) else None


def _ping(ip):
    try:
        return subprocess.run(["ping", "-n", "-c", "1", "-W", "2", ip], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def check(asked):
    """{"192.168.1.30": True, ...} for the allowed addresses in the list."""
    if len(asked) > MOST:
        return {}
    ips = [ip for ip in dict.fromkeys(map(allowed, asked)) if ip]
    now = time.monotonic()
    with _lock:                                    # calls that arrive together share one ping
        for ip in [k for k, (t, _) in _seen.items() if now - t > KEEP]:
            del _seen[ip]
        for ip in ips:
            if ip not in _seen:
                _seen[ip] = (now, _pool.submit(_ping, ip))
        runs = {ip: _seen[ip][1] for ip in ips}
    return {ip: r.result() for ip, r in runs.items()}
