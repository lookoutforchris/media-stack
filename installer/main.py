"""Entry point for a fresh standalone Linux installation."""

import argparse
import getpass
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apps
from host import CORE, ROOT, Host, Stop, init, need, read_config, write_private


def require_stack(h):
    need(h.owned(), "No matching installation record")
    for name in CORE:
        need(h.inspect(name).get("status") == "running", name + " is not running")
    need(h.pair_ok(), "Check VPN routing, container health and downloader attachment.")


def watchdog(h):
    need(h.owned(), "Unknown stack")
    if h.c["WATCHDOG_ENABLED"] != "yes" or (h.control / "maintenance").exists():
        return
    counter = h.control / "failures"
    if h.pair_ok():
        if counter.exists() and counter.read_text() != "0":
            write_private(counter, "0")
        print("Pair health, attachment and IPv4 tunnel route verified.")
        return
    failures = int(counter.read_text()) + 1 if counter.exists() else 1
    write_private(counter, str(failures))
    if failures < int(h.c["WATCHDOG_FAILURES"]):
        print("Check failed. Waiting for the next scheduled sample.")
        return
    # Refuse to resurrect services left down by an operator or an earlier failed recovery.
    if (h.control / "recovery-failed").exists():
        raise Stop("Recovery suspended. Inspect services before resuming.")
    need(
        h.inspect("gluetun") and h.inspect("qbittorrent"),
        "Missing services. Inspect the installation before restarting.",
    )
    write_private(h.control / "recovery-failed", "Review before resuming.\n")
    h.compose("rm", "-s", "-f", "qbittorrent")
    h.compose("up", "-d", "--no-deps", "--force-recreate", "--pull", "never", "gluetun")
    h.wait("gluetun")
    h.compose("up", "-d", "--no-deps", "--pull", "never", "qbittorrent")
    h.wait("qbittorrent")
    need(h.pair_ok(), "Recovery failed the health, attachment or VPN route check")
    write_private(counter, "0")
    (h.control / "recovery-failed").unlink()
    print("VPN and downloader recovered.")


def readiness(h):
    require_stack(h)
    need(h.inspect("recyclarr").get("status") == "running", "Recyclarr is not running")
    clients = apps.connect(h)
    for app in ("radarr", "sonarr"):
        apps.manager(app, clients[app], False)
        apps.profiles(app, clients[app], False, True)
    print(
        "PASS: seven running services, VPN attachment and health, roots, naming, sizing, profiles and scores."
    )
    print(
        "Separate checks required: egress isolation, import, Plex playback, reboot and cleanup. See docs/acceptance.md."
    )
    return clients


def timer(h):
    need(h.c["WATCHDOG_ENABLED"] == "yes", "Watchdog disabled in settings")
    readiness(h)
    need(
        re.fullmatch(r"/[A-Za-z0-9_.+/-]+", str(ROOT)),
        "Use a simple checkout path for systemd",
    )
    folder = Path.home() / ".config/systemd/user"
    folder.mkdir(parents=True, exist_ok=True)
    for ext in ("service", "timer"):
        name = "seven-media-watchdog." + ext
        unit = (
            (ROOT / "operations" / name)
            .read_text()
            .replace("@ROOT@", str(ROOT))
            .replace("@MIN@", h.c["WATCHDOG_INTERVAL_MIN"])
        )
        target = folder / name
        if target.exists():
            need(
                not target.is_symlink() and target.read_text() == unit,
                "Existing user unit differs",
            )
        else:
            write_private(target, unit)
    for args in (
        ["daemon-reload"],
        ["enable", "--now", "seven-media-watchdog.timer"],
        ["is-active", "seven-media-watchdog.timer"],
    ):
        subprocess.run(["systemctl", "--user", *args], check=True, timeout=30)
    print(
        "User timer active. Verify user lingering before relying on unattended checks."
    )


def configure(h):
    require_stack(h)
    clients = apps.connect(h)

    def once(stage, action):
        marker = h.control / stage
        if marker.exists():
            return
        action()
        write_private(marker, "complete\n")

    if not (h.control / "bootstrap-started").exists():
        print(
            "This provisions new application defaults. Use only on this installer's empty, newly created stack."
        )
        need(
            input(
                "Confirm manager authentication and permanent downloader password. Type CONFIGURE: "
            )
            == "CONFIGURE",
            "No settings applied",
        )
        write_private(h.control / "bootstrap-started", "1")
    for app in ("radarr", "sonarr"):
        once("settings-" + app, lambda app=app: apps.manager(app, clients[app], True))
        apps.manager(app, clients[app], False)
    once("scoring", lambda: apps.sync(h, clients))
    for app in ("radarr", "sonarr"):
        apps.profiles(app, clients[app], False, True)
    if not (h.control / "clients").exists():
        user = input("qBittorrent user [admin]: ") or "admin"
        password = getpass.getpass("Permanent qBittorrent password: ")
        need(password, "Password required")
        once("downloader", lambda: apps.downloader(h, user, password, True))
        apps.downloader(h, user, password, False)
        once("clients", lambda: apps.integrations(h, clients, user, password, True))
    print(
        "Core configuration complete. Add your indexers and claim Plex. See README.md."
    )
    readiness(h)


def execute(cmd):
    need(
        platform.system() == "Linux",
        "Run on a fresh Linux host. Use the offline tests elsewhere.",
    )
    need(os.getuid() != 0, "Use a dedicated non-root Docker operator account")
    os.umask(0o077)
    if cmd == "install" and not (ROOT / ".env").exists():
        init()
    if cmd == "init":
        return init()
    import fcntl

    h = Host(read_config())
    with (ROOT / ".env").open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("Another installer or watchdog is running")
        if cmd not in ("install", "plan", "start"):
            need(h.owned(), "No matching local installation record")
        if cmd == "pause":
            write_private(h.control / "maintenance", "paused\n")
            print("Automatic recovery paused.")
            return
        h.preflight()
        if cmd == "plan":
            return
        if cmd in ("install", "start"):
            need(
                input(
                    "Confirm empty installation or resume, VPN profile and mounts. Type START: "
                )
                == "START",
                "Cancelled",
            )
            h.prepare()
            h.storage_check()
            h.start()
            if cmd == "install":
                print(
                    "Set permanent passwords at localhost ports 7878, 8989, 9696 and",
                    h.c["QBT_WEB_PORT"],
                )
                print(
                    "Use the SSH forwards in README.md. Do not add indexers, media or downloads yet."
                )
                if input(
                    "Enter to continue after account setup, or type later to pause: "
                ).strip():
                    print("Resume with ./setup.sh configure")
                    return
                configure(h)
                return
            print(
                "Services started. Finish the account steps in README.md, then run ./setup.sh configure."
            )
        elif cmd == "configure":
            configure(h)
        elif cmd == "check":
            clients = readiness(h)
            user = input("qBittorrent user [admin]: ") or "admin"
            password = getpass.getpass("Permanent qBittorrent password: ")
            apps.downloader(h, user, password, False)
            apps.integrations(h, clients, user, password, False)
            print("PASS: downloader settings, categories and manager links.")
            if h.c["PLEX_HOST"]:
                apps.plex(h, clients, False)
            else:
                print("PENDING: verify Plex refresh manually.")
        elif cmd == "plex":
            require_stack(h)
            clients = apps.connect(h)
            apps.plex(h, clients, True)
            apps.plex(h, clients, False)
            print(
                "Plex refresh settings present. Test an import before relying on delivery."
            )
        elif cmd == "watchdog":
            watchdog(h)
        elif cmd == "enable-watchdog":
            timer(h)
        elif cmd == "resume":
            require_stack(h)
            write_private(h.control / "failures", "0")
            for name in ("maintenance", "recovery-failed"):
                (h.control / name).unlink(missing_ok=True)
            print("Automatic recovery may run on the next scheduled check.")
        elif cmd == "status":
            h.compose("ps", visible=True)
        elif cmd == "stop":
            need(
                input("Pause recovery and stop this project? Type STOP: ") == "STOP",
                "Cancelled",
            )
            write_private(h.control / "maintenance", "paused\n")
            h.compose("stop", visible=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Guided seven-service media installation"
    )
    parser.add_argument(
        "command",
        choices=[
            "install",
            "init",
            "plan",
            "start",
            "configure",
            "check",
            "plex",
            "watchdog",
            "enable-watchdog",
            "pause",
            "resume",
            "status",
            "stop",
        ],
    )
    try:
        execute(parser.parse_args().command)
    except Stop as e:
        sys.exit("Stopped: " + str(e))
    except KeyboardInterrupt:
        sys.exit("Interrupted. Review state before resuming.")
    except Exception as e:  # noqa: BLE001 - never dump raw API errors or credentials
        sys.exit(
            "Stopped safely during "
            + sys.argv[1]
            + " ("
            + type(e).__name__
            + "). Check local files, permissions, versions and service status. No API response printed."
        )
