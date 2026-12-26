"""Render with Docker Compose, never contact a daemon or create containers."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "installer"))
import host


@unittest.skipUnless(
    os.getenv("TEST_COMPOSE"), "Set TEST_COMPOSE=docker or a standalone Compose binary"
)
class Compose(unittest.TestCase):
    def command(self):
        cmd = [os.environ["TEST_COMPOSE"]]
        if cmd[0] == "docker":
            cmd.append("compose")
        return cmd + ["-p", "seven-media"]

    def render(self, gpu):
        cmd = self.command()
        values = dict(
            host.defaults(),
            PUID="1000",
            PGID="1000",
            TZ="Etc/UTC",
            VPN_CONFIG_FILE="/test/vpn/wg0.conf",
            RENDER_GID="109",
        )
        cmd += ["-f", "compose.yaml"]
        if gpu:
            cmd += ["-f", "compose.gpu.yaml"]
        cmd += ["--profile", "configured", "config", "--format", "json"]
        return json.loads(
            subprocess.check_output(cmd, env={**os.environ, **values}, cwd=host.ROOT)
        )["services"]

    def expected_bind(self):
        # Compose 2.40 elides false in JSON, while 5.8 elides true. Compare
        # against both controls so an empty bind object cannot pass blindly.
        probe = b"""
services:
  probe:
    image: probe
    volumes:
      - {type: bind, source: /test/a, target: /off, bind: {create_host_path: false}}
      - {type: bind, source: /test/b, target: /on, bind: {create_host_path: true}}
"""
        cmd = self.command() + ["-f", "-", "config", "--format", "json"]
        result = subprocess.check_output(cmd, input=probe, cwd=host.ROOT)
        volumes = json.loads(result)["services"]["probe"]["volumes"]
        binds = {v["target"]: v["bind"] for v in volumes}
        self.assertNotEqual(binds["/off"], binds["/on"])
        return binds["/off"]

    def test_base(self):
        s = self.render(False)
        expected = self.expected_bind()
        mounts = {}
        self.assertEqual(len(s), 7)
        self.assertEqual(s["qbittorrent"]["network_mode"], "service:gluetun")
        self.assertEqual(
            s["qbittorrent"]["depends_on"]["gluetun"]["condition"], "service_healthy"
        )
        self.assertNotIn("ports", s["qbittorrent"])
        self.assertNotIn("devices", s["plex"])
        self.assertEqual(s["plex"]["network_mode"], "host")
        for name, c in s.items():
            self.assertNotIn("privileged", c)
            self.assertEqual(c["image"], host.policy("images")[name])
            for port in c.get("ports", []):
                self.assertEqual(port["host_ip"], "127.0.0.1")
            for v in c["volumes"]:
                self.assertNotIn("docker.sock", v["source"])
                if v["target"] == "/media" or v["target"].startswith("/media/"):
                    self.assertEqual(v["source"], "/srv" + v["target"])
                    self.assertEqual(v["bind"], expected, name)
                    mounts.setdefault(name, set()).add(v["target"])
                    self.assertEqual(v.get("read_only", False), name == "plex")
        self.assertEqual(
            mounts,
            {
                "sonarr": {"/media"},
                "radarr": {"/media"},
                "qbittorrent": {"/media/Downloads"},
                "plex": {"/media/Movies", "/media/TV"},
            },
        )
        self.assertEqual(
            {v["target"] for v in s["plex"]["volumes"]},
            {"/media/Movies", "/media/TV", "/config", "/transcode"},
        )
        self.assertEqual(
            {v["target"] for v in s["qbittorrent"]["volumes"]},
            {"/media/Downloads", "/config"},
        )
        vpn = next(
            v
            for v in s["gluetun"]["volumes"]
            if v["target"] == "/gluetun/wireguard/wg0.conf"
        )
        self.assertEqual(vpn["bind"], expected)
        self.assertTrue(vpn["read_only"])

    def test_manual_env_only(self):
        # Rehearse an extracted download with just the supplied example and
        # user inputs. Never read a developer's real .env or Docker settings.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copyfile(host.ROOT / "compose.yaml", root / "compose.yaml")
            example = (host.ROOT / ".env.example").read_text(encoding="utf8")
            values = {
                "PUID": "1000",
                "PGID": "1000",
                "TZ": "Etc/UTC",
                "VPN_CONFIG_FILE": "/test/wg0.conf",
            }
            for name, value in values.items():
                example = example.replace(f"{name}=\n", f"{name}={value}\n")
            (root / ".env").write_text(example, encoding="utf8")
            clean = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in (
                    "PATH",
                    "SYSTEMROOT",
                    "TEMP",
                    "TMP",
                    "USERPROFILE",
                    "HOME",
                    "LOCALAPPDATA",
                    "APPDATA",
                )
            }
            cmd = self.command()
            if cmd[0] != "docker":
                cmd[0] = shutil.which(cmd[0]) or str(Path(cmd[0]).resolve())
            for configured in (False, True):
                flags = ["--profile", "configured"] if configured else []
                output = subprocess.check_output(
                    cmd + flags + ["config", "--format", "json"], cwd=root, env=clean
                )
                services = json.loads(output)["services"]
                pins = host.policy("images")
                if not configured:
                    pins.pop("recyclarr")
                self.assertEqual({k: v["image"] for k, v in services.items()}, pins)
                self.assertEqual(
                    services["qbittorrent"]["network_mode"], "service:gluetun"
                )
                self.assertEqual(
                    services["gluetun"]["volumes"][0]["source"], "/test/wg0.conf"
                )

    def test_gpu(self):
        p = self.render(True)["plex"]
        self.assertEqual(p["devices"][0]["source"], "/dev/dri")
        self.assertEqual(p["group_add"], ["109"])
