import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "installer"))
import apps
import host
import main


class Resume(unittest.TestCase):
    def test_interruption(self):
        with tempfile.TemporaryDirectory() as root:
            h = Mock(control=Path(root))
            with (
                patch.object(main, "require_stack"),
                patch.object(main, "readiness"),
                patch.object(
                    apps, "connect", return_value={"radarr": Mock(), "sonarr": Mock()}
                ),
                patch.object(apps, "manager") as manager,
                patch.object(apps, "profiles"),
                patch.object(apps, "sync") as sync,
                patch.object(apps, "downloader"),
                patch.object(apps, "integrations") as links,
                patch.object(main.getpass, "getpass", return_value="synthetic"),
                patch("builtins.input", side_effect=["CONFIGURE", "admin"]),
            ):
                sync.side_effect = [host.Stop("preview"), None]
                with self.assertRaises(host.Stop):
                    main.configure(h)
                self.assertFalse((h.control / "scoring").exists())
                links.assert_not_called()
                main.configure(h)
                main.configure(h)
                self.assertEqual(sync.call_count, 2)
                self.assertEqual(
                    len([c for c in manager.call_args_list if c.args[-1]]), 2
                )
                links.assert_called_once()

    def test_hardlinks_clean_up(self):
        with tempfile.TemporaryDirectory() as root:
            h = host.Host(dict(host.defaults(), MEDIA_ROOT=root))
            for name in ("Movies", "TV", "Downloads"):
                (h.media / name).mkdir()
            h.storage_check()
            self.assertFalse(any(x.is_file() for x in h.media.rglob("*")))

    def test_vpn_profile_validation(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(Path, "stat", autospec=True, side_effect=Path.stat) as stat,
        ):
            f = Path(root) / "example"
            f.write_text(
                "[Interface]\nAddress=a\nPrivateKey=b\n[Peer]\nPublicKey=c\nEndpoint=d\nAllowedIPs=0.0.0.0/0\n"
            )
            real = stat.side_effect
            import os

            def perms(p, *args, **kwargs):
                fields = list(real(p, *args, **kwargs))
                fields[0] &= ~0o077
                return os.stat_result(fields)

            stat.side_effect = perms
            host.verify_vpn(f)
            f.write_text("AllowedIPs=0.0.0.0/0")
            with self.assertRaises(host.Stop):
                host.verify_vpn(f)

    def test_initial_unlimited_radarr_size(self):
        api = Mock()
        row = {"id": 9, "quality": {"name": "Bluray-1080p"}, "minSize": 0}
        expected = {"minSize": 12, "preferredSize": 55, "maxSize": 85}
        api.call.side_effect = [
            [{"path": "/media/Movies"}],
            apps.SPEC["radarr"]["naming"],
            {
                "copyUsingHardlinks": True,
                "importExtraFiles": True,
                "extraFileExtensions": ".srt, .nfo",
                "createEmptyMovieFolders": True,
            },
            {"enableCompletedDownloadHandling": True},
            [row],
            None,
        ]
        with (
            patch.object(apps, "size_map", return_value={"Bluray-1080p": expected}),
            patch.object(apps, "profiles"),
        ):
            apps.manager("radarr", api, True)
        api.call.assert_called_with("qualitydefinition/9", {**row, **expected}, "PUT")

    def test_empty_login_needs_authenticated_preferences(self):
        h = Mock(c=host.defaults())
        q = Mock()
        with patch.object(apps, "API", return_value=q):
            q.call.side_effect = [b"", host.Stop("HTTP 403")]
            with self.assertRaisesRegex(host.Stop, "403"):
                apps.downloader(h, "admin", "dummy", False)
            q.call.side_effect = [
                b"",
                apps.preferences(h.c),
                {k: {} for k in host.MANAGERS},
            ]
            apps.downloader(h, "admin", "dummy", False)
            q.call.side_effect = [b"Fails."]
            with self.assertRaisesRegex(host.Stop, "login failed"):
                apps.downloader(h, "admin", "dummy", False)

    def test_cleanup_requires_confirmation(self):
        h = Mock(c=dict(host.defaults(), CLEANUP_MODE="five-minute"))
        q = Mock()
        q.call.side_effect = [b"Ok.", dict(apps.preferences(h.c), max_ratio_act=0), []]
        with (
            patch.object(apps, "API", return_value=q),
            patch("builtins.input", return_value="no"),
            self.assertRaises(host.Stop),
        ):
            apps.downloader(h, "admin", "dummy", True)
        self.assertFalse(
            any(c.args[0] == "app/setPreferences" for c in q.call_args_list)
        )
