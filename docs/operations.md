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

The watchdog checks Docker health, the downloader’s attachment to Gluetun and the IPv4 route inside Gluetun. It uses a local route lookup for 192.0.2.1 and expects the pinned image’s tun0 interface. This sends no packets. A missing route or a failed lookup counts as a failed sample. A matching route alone cannot verify internet access or the VPN exit address. Two consecutive failures trigger recreation of the downloader and VPN pair. It removes the project downloader container, recreates Gluetun from the local pin, waits for health and recreates the downloader. It never removes application volumes. A failed recovery leaves a marker to prevent a restart loop. Inspect the host first, fix the underlying problem, run start if needed, then resume. Pause before manually stopping a container.

## Troubleshooting

- **Preflight stops.** Check account IDs, the TUN device, owner-only VPN file permissions, the default Docker context and whether the intended media disk is mounted. Never substitute an empty directory for an unexpectedly absent disk.
- **Downloader unreachable.** Check Gluetun readiness first. Both containers must share the current network namespace. Keep the downloader behind Gluetun while investigating. Do not publish a second port for it.
- **Login fails.** Check the permanent credentials in a browser. Avoid repeated attempts. Inspect application logs locally. Never paste credential-bearing logs into public issues.
- **Policy conflict.** A changed schema, existing object or unexpected score can halt setup. Review the exact object in the application. Preserve owner changes. A retry reuses completed stages. If a stage was interrupted after creating an object, inspect it before continuing. Do not delete stage records to force an overwrite.
- **Plex is empty.** Confirm the two exact library paths, folder traversal permissions, account authorization and scanner settings. Verify imports before testing callbacks.

## Backup and upgrades

The image pins describe a candidate build. No automated image updater is installed. Keep encrypted backups of the checkout revision, local .env, protected VPN file and entire application state including .installer. Protect the media root marker and back up media separately. Use stop for a consistent cold backup. Start, check and resume afterwards.

For upgrades, rehearse a fresh installation or a restore on an isolated test host. Verify architecture, registry availability, application migrations and policy compatibility before changing a pin. The start command deliberately uses existing containers. It is not an upgrade command. Do not downgrade a migrated database. Roll back the matching image set, code and application state together. In-place upgrades and uninstallation remain manual review items.
