"""Offline regression suite. No Docker daemon, credentials or network."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "installer"))
import apps
import host
import main


class PolicyTests(unittest.TestCase):
    def test_scores_and_render(self):
        count = 0
        for app in ("radarr", "sonarr"):
            d = host.policy(app)
            y = json.loads(apps.render(app, "synthetic"))[app][app]
            self.assertFalse(y["delete_old_custom_formats"])
            expected = 26 if app == "radarr" else 27
            self.assertEqual(len(y["custom_formats"]), expected)
            self.assertEqual(len(set(d["trash_ids"].values())), expected)
            for name, profile in d["profiles"].items():
                self.assertEqual(set(d["trash_ids"]), set(profile["scores"]))
                for n, k in d["trash_ids"].items():
                    self.assertRegex(k, r"^[0-9a-f]{32}$")
                    row = next(r for r in y["custom_formats"] if r["trash_ids"] == [k])
                    self.assertIn(
                        dict(name=name, score=profile["scores"][n]),
                        row["assign_scores_to"],
                    )
                    count += 1
        self.assertEqual(count, 106)

    def test_manual_scores_match_guided(self):
        for app in ("radarr", "sonarr"):
            text = (host.ROOT / "recyclarr" / (app + ".yml")).read_text()
            rows = json.loads(apps.render(app, "dummy"))[app][app]["custom_formats"]
            self.assertIn(f"api_key: !secret {app}_api_key", text)
            self.assertEqual(text.count("- trash_ids:"), len(rows))
            for row in rows:
                lines = [
                    f'      - trash_ids: ["{row["trash_ids"][0]}"]',
                    "        assign_scores_to:",
                ]
                for entry in row["assign_scores_to"]:
                    lines.extend(
                        [
                            f'          - name: "{entry["name"]}"',
                            f"            score: {entry['score']}",
                        ]
                    )
                self.assertIn("\n".join(lines) + "\n", text)

    def test_archive(self):
        archive = host.policy("sonarr")["profiles"]["Plex - Archive"]
        self.assertEqual(
            archive["allowed"][-4:],
            ["Bluray-2160p", "WEB 1080p", "Bluray-1080p Remux", "WEB 2160p"],
        )

    def test_quality_group(self):
        item = dict(
            id=800,
            name="WEB 1080p",
            items=[
                dict(quality=dict(name=s + "-1080p", id=i))
                for i, s in enumerate(["WEBDL", "WEBRip"])
            ],
        )
        schema = dict(items=[item, dict(quality=dict(name="DVD", id=3))])
        wanted = dict(allowed=["WEB 1080p"], cutoff="WEB 1080p")
        q = apps.new_profile(schema, "Test", wanted)
        apps.check_profile(q, wanted)
        self.assertEqual(q["cutoff"], 800)
        self.assertFalse(q["items"][0]["allowed"])
        self.assertNotIn("allowed", item)
        item["items"].pop()
        with self.assertRaises(host.Stop):
            apps.new_profile(schema, "Test", wanted)

    def test_web_sizes_expanded(self):
        limits = apps.size_map(host.policy("radarr"))
        self.assertEqual(limits["WEBRip-1080p"], limits["WEBDL-1080p"])
        self.assertEqual(limits["WEBRip-1080p"]["preferredSize"], 45)
        self.assertIsNone(
            apps.size_map(host.policy("sonarr"))["WEBRip-2160p"]["maxSize"]
        )

    def test_cleanup(self):
        settings = host.defaults()
        a = apps.preferences(settings)
        self.assertFalse(a["max_seeding_time_enabled"])
        self.assertFalse(a["bypass_local_auth"])
        self.assertFalse(a["bypass_auth_subnet_whitelist_enabled"])
        self.assertNotIn("max_ratio_act", a)
        self.assertEqual(a["current_network_interface"], "tun0")
        b = apps.preferences(dict(settings, CLEANUP_MODE="five-minute"))
        self.assertEqual(
            (
                b["max_ratio_act"],
                b["max_seeding_time"],
                b["torrent_content_remove_option"],
            ),
            (3, 5, "MoveToTrash"),
        )

    def test_no_duplicate_links(self):
        api = Mock()
        rows = []

        def request(path, data=None):
            if path.endswith("/schema"):
                return [dict(implementation="Demo", fields=[dict(name="port")])]
            if data:
                rows.append(data)
            return rows

        api.call.side_effect = request
        for apply in (True, True, False):
            apps.add_link(
                api,
                "applications",
                "Demo",
                "Test",
                {"port": 90},
                {"enable": True},
                apply,
            )
        self.assertEqual(len(rows), 1)
        with self.assertRaises(host.Stop):
            apps.add_link(
                api,
                "applications",
                "Demo",
                "Test",
                {"port": 91},
                {"enable": True},
                True,
            )
        self.assertEqual(rows[0]["fields"][0]["value"], 90)

    def test_readonly_conflict(self):
        api = Mock()
        with self.assertRaises(host.Stop):
            apps.update(api, "config", {"x": 1}, {"x": 2}, False)
        api.call.assert_not_called()

    def test_no_redirect(self):
        with self.assertRaises(host.Stop):
            apps.LocalOnly().redirect_request()


class Checks(unittest.TestCase):
    def test_no_shell_expansion(self):
        for text in (
            "KEY=one\nKEY=two",
            "NAME=$(echo secret)",
            "NAME=bad path",
            "NAME=abc;id",
            "invalid",
        ):
            with self.assertRaises(host.Stop):
                host.parse(text)

    def test_paths(self):
        self.assertFalse(host.separate(Path("/data"), Path("/data/private")))
        self.assertTrue(host.separate(Path("/data"), Path("/database")))

    def test_image_pins(self):
        pins = host.policy("images")
        self.assertEqual(set(pins), {*host.CORE, "recyclarr"})
        for image in pins.values():
            self.assertRegex(image, "@sha256:[0-9a-f]{64}$")

    def test_optional_docker_health(self):
        h = host.Host(host.defaults())
        h.compose = Mock(return_value="id")
        for health in ("", "healthy"):
            h.run = Mock(return_value=f"id|running|{health}|host|{host.ROOT}")
            self.assertEqual(h.inspect("plex")["health"], health)
            template = h.run.call_args.args[0][3]
            self.assertIn('with index .State "Health"', template)
            self.assertNotIn(".State.Health", template)

    def test_namespace(self):
        h = host.Host(host.defaults())
        a = dict(status="running", health="healthy", id="new")
        h.inspect = lambda name: (
            a if name == "gluetun" else dict(a, network="container:old")
        )
        h.run = Mock(return_value="192.0.2.1 dev tun0 src 192.0.2.2")
        self.assertFalse(h.pair_ok())
        h.run.assert_not_called()
        h.inspect = lambda name: (
            a if name == "gluetun" else dict(a, network="container:new")
        )
        self.assertTrue(h.pair_ok())
        h.run.assert_called_once_with(
            ["docker", "exec", "new", "ip", "-4", "route", "get", "192.0.2.1"],
            timeout=8,
        )

    def test_health_flags_can_outlast_tunnel(self):
        h = host.Host(host.defaults())
        h.inspect = Mock(
            return_value={
                "status": "running",
                "health": "healthy",
                "id": "vpn",
                "network": "container:vpn",
            }
        )
        for route in ("192.0.2.1 via 192.0.2.2 dev eth0", "dev tun01", ""):
            with self.subTest(route=route):
                h.run = Mock(return_value=route)
                self.assertFalse(h.pair_ok())
        for error in (host.Stop("no route"), subprocess.TimeoutExpired("ip", 8)):
            with self.subTest(error=error):
                h.run = Mock(side_effect=error)
                self.assertFalse(h.pair_ok())

    def test_prepare_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            h = host.Host(
                dict(
                    host.defaults(),
                    STATE_ROOT=str(root / "state"),
                    MEDIA_ROOT=str(root / "media"),
                )
            )
            h.state.mkdir()
            h.media.mkdir()
            h.prepare()
            sample = h.media / "Movies" / "sample"
            sample.write_text("keep")
            h.prepare()
            self.assertEqual(sample.read_text(), "keep")
            self.assertTrue(h.owned())
            h.c["PEER_PORT"] = "54321"
            self.assertFalse(h.owned())


class Recovery(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.h = Mock(c=host.defaults(), control=Path(d.name))
        self.h.owned.return_value = True
        self.h.pair_ok.return_value = False
        self.vpn = dict(status="running", health="healthy", id="vpn")
        self.q = dict(status="created", network="container:vpn", id="downloader")
        self.h.inspect.side_effect = lambda name: (
            self.vpn if name == "gluetun" else self.q
        )
        self.h.wait.return_value = self.vpn.copy()
        self.h.tunnel_ok.return_value = True
        self.h.start_downloader.side_effect = lambda: host.Host.start_downloader(self.h)

    def test_two_failures_order_and_verification(self):
        h = self.h
        h.pair_ok.side_effect = [False, False, True]
        main.watchdog(h)
        h.compose.assert_not_called()
        main.watchdog(h)
        self.assertEqual(
            [c.args[-1] for c in h.compose.call_args_list],
            ["qbittorrent", "gluetun", "qbittorrent"],
        )
        self.assertEqual((h.control / "failures").read_text(), "0")
        self.assertFalse((h.control / "recovery-failed").exists())

        h.compose.assert_called_with(
            "up", "--no-start", "--no-recreate", "--pull", "never", "qbittorrent"
        )
        h.run.assert_called_once_with(["docker", "start", "downloader"])
        h.tunnel_ok.assert_called_once_with("vpn")

    def test_stale_namespace_leaves_recovery_suspended(self):
        self.q["network"] = "container:old"
        main.watchdog(self.h)
        with self.assertRaises(host.Stop):
            main.watchdog(self.h)
        self.h.run.assert_not_called()
        self.assertTrue((self.h.control / "recovery-failed").exists())

    def test_vpn_changed_while_creating(self):
        self.vpn["id"] = "replacement"
        self.q["network"] = "container:replacement"
        with self.assertRaises(host.Stop):
            self.h.start_downloader()
        self.h.run.assert_not_called()

    def test_no_start_without_tunnel(self):
        self.h.tunnel_ok.return_value = False
        with self.assertRaises(host.Stop):
            self.h.start_downloader()
        self.h.run.assert_not_called()

    def test_healthy_rerun(self):
        self.q["status"] = "running"
        self.h.pair_ok.return_value = True
        self.h.start_downloader()
        self.h.run.assert_not_called()
        self.h.pair_ok.assert_called_once()

    def test_vpn_failed(self):
        h = self.h
        main.watchdog(h)
        h.wait.side_effect = host.Stop("unhealthy")
        with self.assertRaises(host.Stop):
            main.watchdog(h)
        self.assertEqual(h.compose.call_count, 2)
        with self.assertRaises(host.Stop):
            main.watchdog(h)
        self.assertEqual(h.compose.call_count, 2)

    def test_recheck_required(self):
        main.watchdog(self.h)
        with self.assertRaises(host.Stop):
            main.watchdog(self.h)
        self.assertTrue((self.h.control / "recovery-failed").exists())

    def test_paused(self):
        (self.h.control / "maintenance").touch()
        main.watchdog(self.h)
        self.h.pair_ok.assert_not_called()

    def test_transient(self):
        self.h.pair_ok.side_effect = [False, True, False]
        for _ in range(3):
            main.watchdog(self.h)
        self.h.compose.assert_not_called()

    def test_foreign_installation(self):
        self.h.owned.return_value = False
        with self.assertRaises(host.Stop):
            main.watchdog(self.h)
        self.h.compose.assert_not_called()
