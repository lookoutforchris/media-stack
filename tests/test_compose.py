"""Render with Docker Compose, never contact a daemon or create containers."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "installer"))
import host


@unittest.skipUnless(
    os.getenv("TEST_COMPOSE"), "Set TEST_COMPOSE=docker or a standalone Compose binary"
)
class Compose(unittest.TestCase):
    def render(self, gpu):
        cmd = [os.environ["TEST_COMPOSE"]]
        if cmd[0] == "docker":
            cmd.append("compose")
        values = dict(
            host.defaults(),
            PUID="1000",
            PGID="1000",
            TZ="Etc/UTC",
            VPN_CONFIG_FILE="/test/vpn/wg0.conf",
            RENDER_GID="109",
        )
        values.update(
            {k.upper() + "_IMAGE": v for k, v in host.policy("images").items()}
        )
        cmd += ["-p", "seven-media", "-f", "compose.yaml"]
        if gpu:
            cmd += ["-f", "compose.gpu.yaml"]
        cmd += ["--profile", "configured", "config", "--format", "json"]
        return json.loads(
            subprocess.check_output(cmd, env={**os.environ, **values}, cwd=host.ROOT)
        )["services"]

    def test_base(self):
        s = self.render(False)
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
                if v["target"] == "/media":
                    self.assertEqual(v["source"], "/srv/media")
                    self.assertFalse(v["bind"]["create_host_path"])
                    self.assertEqual(v.get("read_only", False), name == "plex")

    def test_gpu(self):
        p = self.render(True)["plex"]
        self.assertEqual(p["devices"][0]["source"], "/dev/dri")
        self.assertEqual(p["group_add"], ["109"])
