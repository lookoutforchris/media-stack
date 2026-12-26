# Changelog

## Unreleased

- Limit qBittorrent to Downloads and Plex to read-only Movies and TV. Preserve shared paths for hardlink imports.
- Check VPN identity, attachment and route before guided downloader startup and recovery. Disable subnet login bypass during guided setup.
- Update four profiles with audio, codec and HDR preferences. Document private backups, sample restores and upgrade checks.

## Initial public setup

- Standalone Docker Compose setup with pinned images, an example environment and Recyclarr templates for manual setup.
- Guided fresh-host setup for seven services with pinned candidate images.
- Four quality profiles, per-manager scoring and local integration setup.
- Optional hardware acceleration and scheduled downloader recovery.
- Synthetic regression tests and isolated deployment checklist.
- Correct handling of containers without Docker health checks, unset Radarr size limits and empty qBittorrent login responses.
- The watchdog checks that the downloader shares the VPN namespace and IPv4 traffic is routed through the tunnel.

End-to-end library, playback, reboot, licensing and release checks are pending.
