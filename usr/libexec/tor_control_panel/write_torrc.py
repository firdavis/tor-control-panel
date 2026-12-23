#!/usr/bin/python3 -I
import os
import re
import sys
import tempfile
from pathlib import Path

TARGET = Path("/etc/torrc.d/40_default.conf")
MAX_SIZE = 64 * 1024

HOSTPORT = r"[A-Za-z0-9.\-\[\]:]+:\d{1,5}"

RULES = {
    "RunAsDaemon":          r"[01]",
    "DisableNetwork":       r"[01]",
    "CookieAuthentication": r"[01]",
    "UseBridges":           r"[01]",
    "SOCKSPort":            r"[0-9.\[\]:]+( (IsolateDestAddr|IsolateDestPort|IsolateClientAddr|IsolateSOCKSAuth))*",
    "DNSPort":                r"[0-9.\[\]:]+",
    "ControlPort":           r"\d{1,5}",
    "Socks4Proxy":          HOSTPORT,
    "Socks5Proxy":          HOSTPORT,
    "HTTPSProxy":           HOSTPORT,
    "Socks5ProxyUsername":  r"[^\s\\]{1,255}",
    "Socks5ProxyPassword":  r"[^\s\\]{1,255}",
    "HTTPSProxyAuthenticator": r"[^\s\\]{1,255}",
    "Bridge":               r"[A-Za-z0-9_]+ " + HOSTPORT + r"( [0-9A-Fa-f]{40})?( \S+=\S+)*"
                                 r"|" + HOSTPORT + r"( [0-9A-Fa-f]{40})?",
}

# Exact lines only: no arguments can be appended to the transport programs.
ALLOWED_LINES = {
    "Log notice file /run/tor/log",
    "ClientTransportPlugin obfs4 exec /usr/bin/obfs4proxy",
    "ClientTransportPlugin webtunnel exec /usr/bin/webtunnel-client",
    "ClientTransportPlugin snowflake exec /usr/bin/snowflake-client",
    "ClientTransportPlugin meek_lite exec /usr/bin/obfs4proxy",
}

def validate(content: str) -> None:
    for n, raw in enumerate(content.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.endswith("\\"):
            raise ValueError(f"line {n}: line continuation not allowed")
        if line in ALLOWED_LINES:
            continue
        key, _, value = line.partition(" ")
        if key in RULES and re.fullmatch(RULES[key], value.strip()):
            continue
        raise ValueError(f"line {n}: not allowed: {key}")


def main() -> int:
    content = sys.stdin.read(MAX_SIZE + 1)
    if len(content) > MAX_SIZE:
        print("input too large", file=sys.stderr)
        return 2
    try:
        validate(content)
    except ValueError as e:
        print(f"rejected: {e}", file=sys.stderr)
        return 2
    if not content.endswith("\n"):
        content += "\n"

    TARGET.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp = tempfile.mkstemp(dir=TARGET.parent, prefix=".40_default.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, TARGET)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
