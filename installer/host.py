"""Host-side checks and isolated Compose invocation. No Docker socket in containers."""

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "seven-media"
MANAGERS = ("radarr", "sonarr", "prowlarr")
CORE = (*MANAGERS, "plex", "gluetun", "qbittorrent")


class Stop(Exception):
    pass


def need(ok, message):
    if not ok:
        raise Stop(message)


def policy(name):
    return json.loads((ROOT / "policy" / f"{name}.json").read_text(encoding="utf8"))


def write_private(path, data):
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, encoding="utf8", delete=False
    ) as f:
        f.write(data)
    os.replace(f.name, path)


def parse(text):
    out = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        need(
            sep and key not in out and re.fullmatch(r"[A-Z_]+", key),
            "Invalid or duplicate configuration key",
        )
        need(
            re.fullmatch(r"[a-zA-Z0-9_.+/@-]*", value),
            f"Unsupported characters in {key}",
        )
        out[key] = value
    return out


def defaults():
    return parse((ROOT / ".env.example").read_text(encoding="utf8"))


def init():
    path = ROOT / ".env"
    need(not path.exists(), "Existing .env retained. Review it and run setup.sh plan.")
    data = defaults()
    data.update(PUID=str(os.getuid()), PGID=str(os.getgid()), TZ="Etc/UTC")
    for name in (
        "STATE_ROOT",
        "MEDIA_ROOT",
        "TZ",
        "VPN_CONFIG_FILE",
        "PLEX_HOST",
        "GPU_MODE",
    ):
        data[name] = input(f"{name} [{data[name]}] ").strip() or data[name]
    print(
        "Default cleanup retains downloads. Five-minute deletion can erase files before import."
    )
    if (
        input(
            "Type five-minute to request automatic content removal, or Enter to retain: "
        )
        == "five-minute"
    ):
        data["CLEANUP_MODE"] = "five-minute"
    raw = "".join(f"{k}={v}\n" for k, v in data.items())
    validate(parse(raw))
    with path.open("x", encoding="utf8") as f:
        f.write(raw)
    print("Created local .env. Run ./setup.sh plan next.")


def separate(a, b):
    return a != b and a not in b.parents and b not in a.parents


def validate(c):
    need(c.keys() == defaults().keys(), "Use exactly the fields in .env.example")
    for k in (
        "PUID",
        "PGID",
        "QBT_WEB_PORT",
        "PEER_PORT",
        "WATCHDOG_FAILURES",
        "WATCHDOG_INTERVAL_MIN",
    ):
        need(c[k].isdecimal() and 1 <= int(c[k]) <= 2147483647, f"Invalid {k}")
    ports = [int(c[x]) for x in ("QBT_WEB_PORT", "PEER_PORT")] + [
        7878,
        8989,
        9696,
        32400,
    ]
    need(
        min(ports) >= 1024 and max(ports) <= 65535 and len(set(ports)) == len(ports),
        "Invalid or overlapping ports",
    )
    need(c["CLEANUP_MODE"] in ("retain", "five-minute"), "Invalid cleanup mode")
    need(
        c["GPU_MODE"] in ("off", "dri") and c["WATCHDOG_ENABLED"] in ("yes", "no"),
        "Invalid device or watchdog choice",
    )
    need(
        1 <= int(c["WATCHDOG_INTERVAL_MIN"]) <= 1440
        and 2 <= int(c["WATCHDOG_FAILURES"]) <= 100,
        "Unsafe watchdog settings",
    )
    need(
        re.fullmatch(r"[a-zA-Z0-9.-]*", c["PLEX_HOST"]),
        "Use a Plex host name or IPv4 address without port",
    )
    try:
        ZoneInfo(c["TZ"])
    except (ValueError, ZoneInfoNotFoundError):
        raise Stop("Choose an installed IANA timezone")
    paths = [ROOT]
    for key in ("STATE_ROOT", "MEDIA_ROOT", "VPN_CONFIG_FILE"):
        p = Path(c[key])
        need(
            p.is_absolute() and len(p.parts) >= 3 and p == p.resolve(),
            f"{key} needs a dedicated absolute path without symlinks",
        )
        need(all(separate(p, other) for other in paths), f"{key} overlaps another path")
        paths.append(p)
    for ref in policy("images").values():
        need(re.fullmatch(r"[\w./-]+@sha256:[0-9a-f]{64}", ref), "Invalid image pin")
    return c


def read_config():
    f = ROOT / ".env"
    need(f.is_file() and not f.is_symlink(), "Run ./setup.sh init first")
    return validate(parse(f.read_text(encoding="utf8")))


def verify_vpn(p):
    need(
        p.is_file() and not p.is_symlink() and p.stat().st_mode & 0o077 == 0,
        "Protect a single local WireGuard file (owner-only)",
    )
    data = p.read_text(encoding="utf8")
    for name in ("Address", "PrivateKey", "PublicKey", "Endpoint", "AllowedIPs"):
        need(
            len(re.findall(r"(?im)^\s*" + name + r"\s*=\s*\S+", data)) == 1,
            "Expected one WireGuard peer and complete interface settings",
        )
    need(
        re.search(r"(?im)^\s*AllowedIPs\s*=.*\b0\.0\.0\.0/0\b", data),
        "A full IPv4 VPN route is required",
    )


class Host:
    def __init__(self, c):
        self.c = c
        self.state = Path(c["STATE_ROOT"])
        self.media = Path(c["MEDIA_ROOT"])
        self.control = self.state / ".installer"
        self.manifest = self.control / "installation.json"
        self.env = {
            k: v
            for k, v in os.environ.items()
            if k in ("PATH", "HOME", "XDG_RUNTIME_DIR", "LANG")
        }
        self.env.update(c)
        self.cmd = [
            "docker",
            "compose",
            "-p",
            PROJECT,
            "--env-file",
            str(ROOT / ".env"),
            "-f",
            str(ROOT / "compose.yaml"),
        ]
        if c["GPU_MODE"] == "dri":
            dev = Path("/dev/dri/renderD128")
            need(
                dev.is_char_device(),
                "Missing renderD128. Disable GPU mode or configure a render device.",
            )
            self.env["RENDER_GID"] = str(dev.stat().st_gid)
            self.cmd += ["-f", str(ROOT / "compose.gpu.yaml")]
        self.cmd += ["--profile", "configured"]

    def run(self, cmd, timeout=120, visible=False):
        result = subprocess.run(
            cmd,
            env=self.env,
            cwd=ROOT,
            stdout=None if visible else subprocess.PIPE,
            stderr=None if visible else subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
        need(
            result.returncode == 0,
            "Command failed: "
            + " ".join(cmd[:2])
            + " (inspect locally, keep logs private)",
        )
        return (result.stdout or "").strip()

    def compose(self, *args, **kwargs):
        return self.run(self.cmd + list(args), **kwargs)

    def owned(self):
        return (
            self.manifest.is_file()
            and not self.manifest.is_symlink()
            and json.loads(self.manifest.read_text()) == self.c
        )

    def ids(self):
        return self.run(
            [
                "docker",
                "ps",
                "-aq",
                "--filter",
                f"label=com.docker.compose.project={PROJECT}",
            ]
        ).splitlines()

    def inspect(self, service):
        cid = self.compose("ps", "-a", "-q", service)
        if not cid:
            return {}
        data = self.run(
            [
                "docker",
                "inspect",
                "--format",
                '{{.Id}}|{{.State.Status}}|{{with index .State "Health"}}{{.Status}}{{end}}|{{.HostConfig.NetworkMode}}|{{index .Config.Labels "com.docker.compose.project.working_dir"}}',
                cid,
            ]
        )
        ident, status, health, mode, folder = data.split("|")
        need(Path(folder) == ROOT, "Conflicting Compose working directory")
        return dict(id=ident, status=status, health=health, network=mode)

    def preflight(self):
        need(
            os.getuid() == int(self.c["PUID"]) and os.getgid() == int(self.c["PGID"]),
            "Use the selected non-root account and primary group",
        )
        need(
            not os.getenv("DOCKER_HOST") and not os.getenv("DOCKER_CONTEXT"),
            "Use the local default Docker context",
        )
        need(shutil.which("docker"), "Install Docker Engine and the Compose plugin")
        need(
            self.run(["docker", "context", "show"]) == "default",
            "Only the local default Docker context is supported",
        )
        need(
            self.run(["docker", "info", "--format", "{{.OSType}}"]) == "linux",
            "A running Linux Docker Engine is required",
        )
        need(Path("/dev/net/tun").is_char_device(), "Missing /dev/net/tun")
        verify_vpn(Path(self.c["VPN_CONFIG_FILE"]))
        self.compose("config", "--quiet")
        for path in (self.media, self.state):
            need(
                path.is_dir() and os.access(path, os.W_OK | os.X_OK),
                f"Prepare the writable directory {path} and check mounts",
            )
        need(
            self.state.stat().st_uid == os.getuid()
            and not self.state.stat().st_mode & 0o077,
            "Use a dedicated state directory owned by this account with mode 0700",
        )
        for d in (
            self.control,
            *(self.state / x for x in (*CORE, "transcode", "recyclarr")),
            *(
                self.media / x
                for x in ("Movies", "TV", "Downloads", "Downloads/Incomplete")
            ),
        ):
            need(
                d.resolve() == d and (not d.exists() or d.is_dir()),
                f"Unexpected path {d}",
            )
        if (self.control / "prepared").exists():
            need(
                self.manifest.is_file()
                and all(
                    (self.media / x).is_dir()
                    for x in ("TV", "Movies", "Downloads/Incomplete")
                ),
                "Existing install missing state or media mount",
            )
            expected = (self.control / "prepared").read_text()
            marker = self.media / ".seven-media-root"
            need(
                marker.is_file()
                and not marker.is_symlink()
                and marker.read_text() == expected,
                "Media mount identity changed",
            )
            need(
                all(
                    (self.state / x).is_dir() for x in (*CORE, "recyclarr", "transcode")
                ),
                "A persistent service directory is missing",
            )
        if self.manifest.exists():
            need(
                self.owned(),
                "Installation settings changed. Review the existing installation before proceeding.",
            )
            for svc in (*CORE, "recyclarr"):
                self.inspect(svc)
        else:
            need(
                not any(self.state.iterdir()) and not self.ids(),
                "Unmanaged state or Compose project already exists",
            )
            need(
                not any(self.media.iterdir()),
                "First install requires an empty dedicated media directory",
            )
            for port in (7878, 8989, 9696, 32400, int(self.c["QBT_WEB_PORT"])):
                with socket.socket() as sock:
                    try:
                        sock.bind(("0.0.0.0", port))
                    except OSError:
                        raise Stop(f"TCP port {port} unavailable")
        print(
            "Plan:",
            PROJECT,
            platform.machine(),
            self.state,
            self.media,
            "cleanup:",
            self.c["CLEANUP_MODE"],
        )
        print(
            "Plex uses host networking. Management UIs bind to IPv4 loopback. Verify host firewall and media mounts."
        )

    def storage_check(self):
        with tempfile.TemporaryDirectory(dir=self.media / "Downloads") as tmp:
            original = Path(tmp) / "sample"
            original.write_bytes(b"synthetic")
            for name in ("TV", "Movies"):
                with tempfile.TemporaryDirectory(dir=self.media / name) as dest:
                    link = Path(dest) / "linked"
                    os.link(original, link)
                    need(link.samefile(original), "Hardlink probe failed")
        print("PASS: host hardlinks from Downloads into both library folders")

    def prepare(self):
        if not self.manifest.exists():
            self.control.mkdir(mode=0o700)
            write_private(self.manifest, json.dumps(self.c))
        for name in (*CORE, "recyclarr", "transcode"):
            (self.state / name).mkdir(exist_ok=True, mode=0o700)
        for name in ("TV", "Movies", "Downloads", "Downloads/Incomplete"):
            (self.media / name).mkdir(exist_ok=True, mode=0o750)
        need(
            len(
                {
                    (self.media / n).stat().st_dev
                    for n in ("TV", "Movies", "Downloads", "Downloads/Incomplete")
                }
            )
            == 1,
            "Media directories must share a filesystem",
        )

        if not (self.control / "prepared").exists():
            import secrets

            marker = self.media / ".seven-media-root"
            need(not marker.is_symlink(), "Unexpected media marker")
            if not marker.exists():
                with marker.open("x") as f:
                    f.write(secrets.token_hex(16))
            write_private(self.control / "prepared", marker.read_text())

    def wait(self, name, seconds=210):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            info = self.inspect(name)
            if info.get("status") == "running" and info["health"] in ("", "healthy"):
                return info
            time.sleep(3)
        raise Stop(f"{name} did not become ready")

    def pair_ok(self):
        vpn = self.inspect("gluetun")
        q = self.inspect("qbittorrent")
        if (
            not all(
                s.get("status") == "running" and s.get("health") == "healthy"
                for s in (vpn, q)
            )
            or q["network"] != "container:" + vpn["id"]
        ):
            return False

        return self.tunnel_ok(vpn["id"])

    def tunnel_ok(self, vpn_id):
        # Docker health can lag tunnel failure. Query the kernel for a route
        # to a documentation address without sending a packet or using DNS.
        try:
            route = self.run(
                ["docker", "exec", vpn_id, "ip", "-4", "route", "get", "192.0.2.1"],
                timeout=8,
            )
        except (Stop, subprocess.TimeoutExpired):
            return False
        return bool(re.search(r"(?:^|\s)dev\s+tun0(?:\s|$)", route))

    def start(self):
        if not (self.control / "images-ready").exists():
            self.compose("pull", visible=True, timeout=3600)
            write_private(self.control / "images-ready", "1")
        self.compose(
            "up",
            "-d",
            "--no-recreate",
            "plex",
            *MANAGERS,
            "gluetun",
            visible=True,
            timeout=1800,
        )
        self.start_downloader()
        if (self.control / "scoring").exists():
            self.compose("up", "-d", "--no-recreate", "recyclarr", visible=True)

    def start_downloader(self):
        # Resolve the Compose service dependency without starting the downloader.
        vpn = self.wait("gluetun")
        self.compose(
            "up", "--no-start", "--no-recreate", "--pull", "never", "qbittorrent"
        )
        q = self.inspect("qbittorrent")
        current = self.inspect("gluetun")
        need(
            current.get("id") == vpn["id"]
            and current.get("status") == "running"
            and current.get("health") == "healthy"
            and q.get("status") in ("created", "exited", "running")
            and q.get("network") == "container:" + vpn["id"]
            and self.tunnel_ok(vpn["id"]),
            "Downloader held. Inspect VPN health, route and network attachment.",
        )
        if q["status"] != "running":
            self.run(["docker", "start", q["id"]])
        self.wait("qbittorrent")
        need(
            self.pair_ok(),
            "Check VPN routing, container health and downloader attachment.",
        )
