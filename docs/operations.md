# Operating the installation

Run commands from the checkout with the same non-root Docker account. This page covers the optional guided installer. It selects the seven-media project and the device override. For a manual deployment, follow [Compose operations](../README.md#everyday-commands). Both use the image digests in compose.yaml.

## Day-to-day use

| Command | Effect |
|---|---|
| `./setup.sh plan` | Check prerequisites, paths, identity, port conflicts on a new install and the rendered Compose model. |
| `./setup.sh start` | Prepare or restart this installation. Existing containers are reused. |
| `./setup.sh configure` | Resume configuration. Reuse the saved stage markers. Pause on a detected conflict. |
| `./setup.sh status` | List services for this project. |
| `./setup.sh check` | Compare the live application settings with the policy. Credentials are prompted locally. |
| `./setup.sh pause` | Suppress scheduled recovery during maintenance. |
| `./setup.sh stop` | Pause recovery and stop the stack after confirmation. Retain state and media. |
| `./setup.sh resume` | Require running core services and a healthy attached pair, then clear recovery and maintenance markers. |

## Watchdog

Use one scheduler only. After verification, enable the user timer on a systemd host.

```sh
./setup.sh enable-watchdog
systemctl --user list-timers seven-media-watchdog.timer
loginctl show-user "$USER" -p Linger
```

If the user manager exits at logout, arrange lingering with the host administrator or use the cron option. Check the unit after a reboot. Inspect failures locally.

```sh
journalctl --user -u seven-media-watchdog.service -n 30
```

To disable the timer, run `systemctl --user disable --now seven-media-watchdog.timer`. For cron instead, add one line to the setup user's crontab. Replace the example path with the actual absolute checkout location. Ensure the job can find Python and Docker and that job errors reach an operator.

```cron
*/5 * * * * /opt/media-stack/setup.sh watchdog
```

The watchdog checks Docker health, the downloader’s attachment to Gluetun and the IPv4 route inside Gluetun. It uses a local route lookup for 192.0.2.1 and expects the pinned image’s tun0 interface. This sends no packets. A missing route or a failed lookup counts as a failed sample. A matching route alone cannot verify internet access or the VPN exit address. Two consecutive failures trigger recreation of the downloader and VPN pair. It removes the project downloader container, recreates Gluetun from the local pin, waits for health and creates the downloader stopped. Before starting its exact container ID, the guided installer checks that Gluetun is still healthy, its ID has not changed, the downloader shares that ID’s network namespace and the route uses tun0. It repeats the pair checks after startup. This guard applies to guided startup and recovery. Direct Compose commands and Docker restart policies do not run it. It never removes application volumes. A failed recovery leaves a marker to prevent a restart loop. Inspect the host first, fix the underlying problem, run start if needed, then resume. Pause before manually stopping a container.

## Troubleshooting

- **Preflight stops.** Check account IDs, the TUN device, owner-only VPN file permissions, the default Docker context and whether the intended media disk is mounted. Never substitute an empty directory for an unexpectedly absent disk.
- **Downloader unreachable.** Check Gluetun readiness first. Both containers must share the current network namespace. Keep the downloader behind Gluetun while investigating. Do not publish a second port for it.
- **Login fails.** Check the permanent credentials in a browser. Avoid repeated attempts. Inspect application logs locally. Never paste credential-bearing logs into public issues.
- **Policy conflict.** A changed schema, existing object or unexpected score can halt setup. Review the exact object in the application. Preserve owner changes. A retry reuses completed stages. If a stage was interrupted after creating an object, inspect it before continuing. Do not delete stage records to force an overwrite.
- **Plex is empty.** Confirm the two exact library paths, folder traversal permissions, account authorization and scanner settings. Verify imports before testing callbacks.

## Backup and upgrades

### Take a consistent backup

1. Schedule downtime. Check for playback and imports first. Record the checkout revision, image pins, paths, numeric owner IDs and enabled profiles. Keep the backup destination outside both data roots.
2. For guided installs run `./setup.sh stop`. This pauses recovery. For manual installs use `docker compose --profile configured stop`. Verify all project services are stopped with `docker compose --profile configured ps -a`.
3. Save an encrypted copy of the checkout, local `.env`, external WireGuard file and state directory with permissions and hidden files intact. Include Recyclarr configs and secrets, application databases, downloader resume data and the guided installer’s `.installer` folder. Keep database directories together, including any matching SQLite `-wal` and `-shm` files. Even after a clean stop, recent settings can still be in the write-ahead log. Preserve the matching `.seven-media-root` marker for guided installs. Back up libraries and incomplete downloads separately. An application backup cannot restore missing media.
4. Exclude disposable transcode contents. Retain the directory and its ownership. Review crash reports separately before excluding them. Keep at least one copy off the server and store the recovery key separately.
5. Restart the original installation. Guided users run `./setup.sh start`, `./setup.sh check` after configuration, then `./setup.sh resume` when healthy. Manual users run `docker compose --profile configured start` and verify health and the download client connections.

### Test a restore

Decrypt into an empty private directory on an isolated machine. Compare a restored Compose file and one application backup against checksums recorded at backup time. Open the restored backup and check its contents. For a copied SQLite database, keep its matching files alongside it, run `PRAGMA integrity_check` on the restored copy and confirm a recent setting such as a custom quality profile. Check ownership and permissions on secret files without printing values. For a full drill, restore the matching state and library layout with the original pins, keep recovery paused, and isolate external integrations. Confirm library paths, profiles, queue and VPN attachment before reconnecting. Never restore a test over the running installation.

### Review changes before upgrading

These instructions target fresh installs. No automatic image updater is included. Before adopting narrower mounts, check every torrent, category and incomplete path under `/media/Downloads` and verify Plex uses only `/media/Movies` and `/media/TV`. Resolve exceptions first. Check saved download-client credentials before disabling login bypasses. After a planned migration verify the actual container mounts and run the individual download-client tests. Existing containers retain their old mounts until recreated. Existing profile files and completed guided stages require a separate review of the new scores.

For upgrades, rehearse a fresh installation or a restore on an isolated test host. Verify architecture, registry availability, application migrations and policy compatibility before changing a pin. The start command deliberately uses existing containers. It is not an upgrade command. Do not downgrade a migrated database. Roll back the matching image set, code and application state together. In-place upgrades and uninstallation remain manual review items.
