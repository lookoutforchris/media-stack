# Settings and ownership

This reference covers the optional guided installer. [Manual Compose setup](../README.md) uses the first group of fields in .env.example and leaves application settings to the operator.

Use `./setup.sh init` to write a local .env, or copy .env.example and fill it in. Run `./setup.sh plan` for the host checks without starting services. The guided install uses the same configuration. The checkout location is inferred from setup.sh. Do not move a configured installation.

| Field | Meaning |
|---|---|
| STATE_ROOT | Existing empty private directory, mode 0700, owned by the setup account. Holds each application's settings and the installer's stage records. |
| MEDIA_ROOT | Existing empty directory on one filesystem. The installer creates Downloads/Incomplete, Movies and TV. A hidden marker helps detect a missing mount. |
| PUID and PGID | Nonzero numeric ID and primary group of the account running setup. |
| TZ | Installed IANA zone such as Etc/UTC. |
| VPN_CONFIG_FILE | Absolute path to the owner's restricted WireGuard file. Only Gluetun receives this bind mount. |
| PLEX_HOST | Optional trusted server address reachable from both managers. Loopback inside a manager points at itself. |
| QBT_WEB_PORT and PEER_PORT | Defaults 20143 and 6881. The peer port is internal. Provider forwarding is outside this setup. |
| GPU_MODE | off or dri. The override maps /dev/dri and supplies the renderD128 group ID. No host permission changes. |
| CLEANUP_MODE | retain or five-minute. See data retention below. |
| WATCHDOG_ENABLED | yes permits opt-in scheduling. No schedule is registered during installation. |
| WATCHDOG_INTERVAL_MIN and WATCHDOG_FAILURES | Five minutes and two failed samples by default. The cron alternative has its own schedule. |

Local configuration is literal KEY=VALUE text. No quotes, spaces, shell syntax or substitutions. Prefer dedicated local paths. Do not put the checkout, credentials, private application state or a running Git directory in a synchronized public folder. Configuration is frozen at first preparation. Stop on a mismatch and review the saved settings before migrating.

## Who controls a setting

- The installer creates the two root folders, four profiles, quality ordering, sizes, naming rules and client links. It reads application-generated API credentials locally. All three qBittorrent integrations use their own lower-case application category and the internal service name gluetun.
- Prowlarr maintains the selected indexers using full sync, automatic and interactive searches, RSS and five minimum seeders. Only add indexers you intend to share with those targets.
- Recyclarr receives the selected TRaSH identifiers and explicit scores for each profile. The installer renders a private JSON-compatible YAML document for each manager. Deletion of obsolete custom formats remains disabled. The first sync requires review. Later syncs follow the pinned image's scheduler. Inspect that schedule on the target.
- The owner manages login credentials, Plex authorization, indexers, library contents, hardware settings and provider access. No IP blocklist or authentication exemption is imported.

| Profile | Preference |
|---|---|
| Plex - HD | 720p Blu-ray fallback, WEB 1080p, then Blu-ray 1080p. |
| Plex - 4K | WEB 2160p then Blu-ray 2160p. No Remux fallback. |
| Plex - Current | Lower-resolution fallback up to WEB 1080p. |
| Plex - Archive | Deliberate ordering. Blu-ray 2160p sits below WEB 1080p, 1080p Remux and WEB 2160p. |

Review the exact score and size tables under policy/. Size triples are minimum, preferred and maximum. Null denotes an unset maximum. WEB groups combine WEBRip and WEBDL. Quality IDs are resolved locally.

## Data retention

Retention leaves time limits off and disables completed-entry removal by the managers. Failed entries can still be removed. Monitor disk usage and seeding commitments. In five-minute mode both seeding limits are five minutes. The client requests removal with content and a move to trash. Trash behavior varies. Treat this as irreversible. An import may still be pending. Never enable it on irreplaceable data or an existing client.

## Upstream references

[Compose networking](https://docs.docker.com/compose/how-tos/networking/) · [Startup dependencies](https://docs.docker.com/compose/how-tos/startup-order/) · [Recyclarr sync](https://recyclarr.dev/cli/sync/) · [TRaSH Guides](https://trash-guides.info/) · [qBittorrent Web API](https://github.com/qbittorrent/qBittorrent/wiki/WebUI-API-%28qBittorrent-5.0%29) · [Plex container](https://docs.linuxserver.io/images/docker-plex/)

The project references upstream identifiers and images. Their maintainers control availability, terms and behavior. Confirm permissions and compatibility before redistributing any additional definitions or binaries.
