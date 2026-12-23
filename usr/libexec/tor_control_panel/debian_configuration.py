#!/usr/bin/python3 -su

"""
Privileged configuration steps for tor-control-panel.
Run through pkexec, never interactively: no Qt, no dialogs.

Usage: debian_configuration.py STEP [STEP ...]
Steps: skip-launch, apparmor, torrc, group, webtunnel

Each step re-checks its own condition and returns True only if it
changed something. Arguments come from an unprivileged caller, so only
the fixed step names below are accepted, never paths or commands.
"""

import grp
import os
import pwd
import subprocess
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_BAD_ARGS = 2
EXIT_REBOOT = 10
EXIT_WEBTUNNEL_FAILED = 20
EXIT_REBOOT_AND_WEBTUNNEL_FAILED = 30

APT_ENV = dict(os.environ, DEBIAN_FRONTEND="noninteractive")


def missing_or_empty(path: Path) -> bool:
    print("path missing", path)
    return not path.exists() or path.stat().st_size == 0


def run(cmd, timeout=1000, env=None):
    """Run a command, capture its output, raise with the stderr tail on failure."""
    result = subprocess.run(cmd, capture_output=True, text=True,
                            timeout=timeout, env=env)
    if result.returncode != 0:
        tail = "\n".join(result.stderr.strip().splitlines()[-5:])
        raise RuntimeError(f"{' '.join(cmd)} returned {result.returncode}: {tail}")


def invoking_user() -> str:
    # Under pkexec, getpass.getuser() would return "root".
    uid = os.environ.get("PKEXEC_UID")
    if uid is None:
        raise RuntimeError("must be run through pkexec")
    return pwd.getpwuid(int(uid)).pw_name


# ---------------------------------------------------------------- steps

# def step_skip_launch() -> bool:
#     profiled = Path("/etc/profile.d/torbrowser_skip.sh")
#     envd = Path("/etc/environment.d/torbrowser_skip.conf")
#     print('drth    ùh        ù  g lĝ l ')
#     if profiled.exists() and envd.exists():
#         print("rpoerprfernfà_àef fepopfie ")
#         return False
#     print('drth    ùh        ù  g lĝ l ')
#     try:
#         profiled_text = '''
# # Force Tor Browser to use system Tor instead of it's own bundled Tor.
# export TOR_SKIP_LAUNCH=1
# # Those two lines fix the warning showing since Tor Browser 16.
# # Thanks to https://forums.whonix.org/t/solved-tor-browser-shows-warning-
# # message-in-custom-workstation-after-update-to-16-0/23680/4
# export TOR_CONTROL_HOST=10.152.152.10
# export TOR_CONTROL_PORT=9051
# '''
#         envd_text = '''
# # Force Tor Browser to use system Tor instead of it's own bundled Tor.
# TOR_SKIP_LAUNCH=1
# # Those two lines fix the warning showing since Tor Browser 16.
# # Thanks to https://forums.whonix.org/t/solved-tor-browser-shows-warning-
# #  message-in-custom-workstation-after-update-to-16-0/23680/4
# TOR_CONTROL_HOST=10.152.152.10
# TOR_CONTROL_PORT=9051
# '''
#         profiled.parent.mkdir(parents=True, exist_ok=True)
#         envd.parent.mkdir(parents=True, exist_ok=True)
#         profiled.write_text(profiled_text(), encoding="utf-8")
#         envd.write_text(envd_text(), encoding="utf-8")
#         return True
#
#     except Exception as e:
#         print("exception from step_skip_launch", e)
#         print(e, sys.stdout(), '\n', sys.stderr)

def step_skip_launch() -> bool:
    profiled = Path("/etc/profile.d/torbrowser_skip.sh")
    envd = Path("/etc/environment.d/torbrowser_skip.conf")
    if profiled.exists() and envd.exists():
        return False

    profiled_text = '''
# Force Tor Browser to use system Tor instead of it's own bundled Tor.
export TOR_SKIP_LAUNCH=1
# Those two lines fix the warning showing since Tor Browser 16.
# Thanks to https://forums.whonix.org/t/solved-tor-browser-shows-warning-
# message-in-custom-workstation-after-update-to-16-0/23680/4
export TOR_CONTROL_HOST=10.152.152.10
export TOR_CONTROL_PORT=9051
'''
    envd_text = '''
# Force Tor Browser to use system Tor instead of it's own bundled Tor.
TOR_SKIP_LAUNCH=1
# Those two lines fix the warning showing since Tor Browser 16.
# Thanks to https://forums.whonix.org/t/solved-tor-browser-shows-warning-
#  message-in-custom-workstation-after-update-to-16-0/23680/4
TOR_CONTROL_HOST=10.152.152.10
TOR_CONTROL_PORT=9051
'''
    profiled.parent.mkdir(parents=True, exist_ok=True)
    envd.parent.mkdir(parents=True, exist_ok=True)
    profiled.write_text(profiled_text, encoding="utf-8")
    envd.write_text(envd_text, encoding="utf-8")
    return True


def step_apparmor() -> bool:
    local = Path("/etc/apparmor.d/local/system_tor")
    if not missing_or_empty(local):
        return False
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text('''# Additions for tor-control-panel

  /run/tor rw,
  /run/tor/log rwk,

  /etc/torrc.d/ rw,
  /etc/torrc.d/** rw,

  /usr/bin/webtunnel-client ix,
  #/usr/bin/lyrebird ix,
''', encoding="utf-8")
    profile = Path("/etc/apparmor.d/system_tor")
    if profile.exists():
        run(['/usr/sbin/apparmor_parser', '-r', str(profile)])
    return True


TORRC = Path("/etc/tor/torrc")
TORRC_D = Path("/etc/torrc.d")
DEFAULT_TORRC = TORRC_D / "40_default.conf"
USER_TORRC = TORRC_D / "50_user.conf"
INCLUDE_LINE = "%include /etc/torrc.d/*.conf"


def torrc_has_include() -> bool:
    try:
        lines = TORRC.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return False
    return any(l.strip().startswith("%include /etc/torrc.d")
               for l in lines if not l.strip().startswith("#"))


def step_torrc() -> bool:
    changed = False
    TORRC_D.mkdir(parents=True, exist_ok=True)

    if missing_or_empty(DEFAULT_TORRC):
        DEFAULT_TORRC.write_text('''
# This file is generated by and should ONLY be used by tor-control-panel.
# User configuration should go to /etc/torrc.d/50_user.conf, not here, because:
#    1. This file can be easily overwritten by tor-control-panel.
#    2. Even a single character change in this file may cause errors.
# However, deleting this file is fine, since a new plain file will be generated
# the next time you run tor-control-panel.


RunAsDaemon 1
DisableNetwork 0
Log notice file /run/tor/log
SOCKSPort 127.0.0.1:9150 IsolateDestAddr IsolateDestPort
DNSPort 127.0.0.1:5353
ControlPort 9051
CookieAuthentication 1
''', encoding="utf-8")
        DEFAULT_TORRC.chmod(0o644)
        changed = True

    if not USER_TORRC.exists():            # never overwrite the user's file
        USER_TORRC.write_text(
            "# This file is for your own Tor configuration. Use with care.\n",
            encoding="utf-8")
        USER_TORRC.chmod(0o644)
        changed = True

    if not torrc_has_include():            # append, keep the stock file intact
        text = TORRC.read_text(encoding="utf-8") if TORRC.exists() else ""
        if text and not text.endswith("\n"):
            text += "\n"
        TORRC.write_text(text + "\n# Added by tor-control-panel\n"
                         + INCLUDE_LINE + "\n", encoding="utf-8")
        changed = True

    return changed


def step_group() -> bool:
    group = "debian-tor"
    user = invoking_user()
    try:
        members = grp.getgrnam(group).gr_mem
    except KeyError:
        raise RuntimeError(f"group {group} does not exist (is tor installed?)")
    if user in members:
        return False
    run(['/usr/sbin/usermod', '-aG', group, user])
    return True


def step_webtunnel() -> bool:
    if Path("/usr/bin/webtunnel-client").exists():
        return False

    sources_dir = Path("/etc/apt/sources.list.d")
    # If a testing source already exists, use it and do not touch it.
    have_testing = any(sources_dir.glob("*testing*.sources"))
    temp_sources = sources_dir / "trixie-testing.sources"
    created = False
    try:
        if not have_testing:
            temp_sources.write_text('''Types: deb
URIs: http://deb.debian.org/debian
Suites: testing
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
''', encoding="utf-8")
            created = True
        run(['/usr/bin/apt-get', 'update'], env=APT_ENV)
        run(['/usr/bin/apt-get', 'install', '-y', 'webtunnel'], env=APT_ENV)
    finally:
        if created:
            temp_sources.unlink(missing_ok=True)
    return True


# def step_webtunnel() -> bool:
#     if Path("/usr/bin/webtunnel-client").exists():
#         return False
#
#     sources_dir = Path("/etc/apt/sources.list.d")
#     # If a testing source already exists, use it and do not touch it.
#     have_testing = any(sources_dir.glob("*testing*.sources"))
#     temp_sources = sources_dir / "trixie-testing.sources"
#     created = False
#     try:
#         if not have_testing:
#             temp_sources.write_text('''Types: deb
# URIs: http://deb.debian.org/debian
# Suites: testing
# Components: main
# Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
# ''', encoding="utf-8")
#             created = True
#         run(['/usr/bin/apt-get', 'update'], env=APT_ENV)
#         run(['/usr/bin/apt-get', 'install', '-y', 'webtunnel'], env=APT_ENV)
#     finally:
#         if created:
#             temp_sources.unlink(missing_ok=True)
#     return True


# Fixed order. webtunnel is last: it is the only step that needs the
# network, so it must not delay or block the mandatory ones.
STEPS = {
    "skip-launch": step_skip_launch,
    "apparmor": step_apparmor,
    "torrc": step_torrc,
    "group": step_group,
    "webtunnel": step_webtunnel,
}
NEEDS_REBOOT = {"skip-launch", "group"}


def main() -> int:
    requested = set(sys.argv[1:])
    unknown = requested - STEPS.keys()
    if unknown:
        print(f"unknown step(s): {', '.join(sorted(unknown))}", file=sys.stderr)
        return EXIT_BAD_ARGS

    changed, failed = set(), set()
    for name, func in STEPS.items():          # dict order = execution order
        if name not in requested:
            continue
        try:
            if func():
                changed.add(name)
        except Exception as e:                 # one failure does not stop the others
            failed.add(name)
            print(f"[{name}] failed: {e}", file=sys.stderr)

    reboot = bool(changed & NEEDS_REBOOT)
    if failed - {"webtunnel"}:
        return EXIT_ERROR
    if "webtunnel" in failed:
        return EXIT_REBOOT_AND_WEBTUNNEL_FAILED if reboot else EXIT_WEBTUNNEL_FAILED
    return EXIT_REBOOT if reboot else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
