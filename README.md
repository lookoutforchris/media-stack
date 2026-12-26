# Media Stack

Run Plex, Radarr, Sonarr, Prowlarr, qBittorrent, Gluetun and Recyclarr on one Linux server. The Compose file pins all seven images. Only qBittorrent shares Gluetun’s VPN connection. Plex uses the host network and reads only Movies and TV through read-only mounts. qBittorrent can write to Downloads. Radarr and Sonarr share the media root so imports can use hardlinks.

**Start here for manual setup.** You need Docker Engine with the Compose plugin, Bash and a full-tunnel WireGuard profile. No Python, NAS, VLAN or scheduler is required. For automated application settings and a watchdog, choose the [optional guided installer](docs/guided.md) **before** starting any containers. Use one method per installation.

## 1. Prepare a fresh server

Use a trusted, non-root Docker account on x86-64 Linux. Download the ZIP, extract it and open a terminal in the directory containing `compose.yaml`. Confirm that your storage is mounted and the following checks succeed.

```bash
docker info
docker compose version
test -c /dev/net/tun && echo "TUN available"
```

Start with empty directories. These examples keep settings and media outside the checkout. Keep downloads and libraries on the same filesystem so the managers can hardlink files.

```bash
umask 077
mkdir -m 700 "$HOME/media-state" "$HOME/media-library" "$HOME/media-vpn"
mkdir -p "$HOME/media-state"/{qbittorrent,radarr,sonarr,prowlarr,recyclarr/configs,plex,transcode}
mkdir -p "$HOME/media-library"/{Downloads/Incomplete,Movies,TV}
cp -n .env.example .env
printf 'STATE_ROOT=%s\nMEDIA_ROOT=%s\nPUID=%s\nPGID=%s\nVPN_CONFIG_FILE=%s\n' \
  "$HOME/media-state" "$HOME/media-library" "$(id -u)" "$(id -g)" "$HOME/media-vpn/wg0.conf"
```

If any directory already exists, check its contents before proceeding.

Save **one** [WireGuard profile](https://github.com/qdm12/gluetun-wiki/blob/main/setup/providers/custom.md) as `$HOME/media-vpn/wg0.conf`. It needs one peer and an IPv4 default route (`0.0.0.0/0`). Keep your keys, real `.env`, app data and downloads out of Git.

```bash
chmod 600 "$HOME/media-vpn/wg0.conf" .env
```

Edit `.env` and replace the five corresponding lines with the values printed above. Set `TZ` to your time zone, for example `Etc/UTC`. Use absolute paths. The installer-only options do nothing in manual mode.

## 2. Start six services

Keep the server on a trusted network. Review Plex access on the host firewall before startup. The other web interfaces bind to the server’s loopback address. Recyclarr waits until you configure the managers.

```bash
docker compose config --quiet && docker compose pull && docker compose up -d
docker compose ps
```

If validation fails, fix the reported setting before starting services. Wait for Gluetun and qBittorrent to show `healthy`. If Gluetun cannot connect, check the WireGuard file and TUN support. Leave qBittorrent attached to Gluetun.

## 3. Open the apps

On the server, use the links below. From another computer, run this in a local terminal and leave it open. Substitute your SSH login and adjust any ports you changed.

```bash
ssh -N -L 7878:127.0.0.1:7878 -L 8989:127.0.0.1:8989 \
  -L 9696:127.0.0.1:9696 -L 20143:127.0.0.1:20143 \
  -L 32400:127.0.0.1:32400 operator@server
```

| App | First steps |
| --- | --- |
| [qBittorrent](http://127.0.0.1:20143) | Set a permanent password. Leave both localhost and subnet authentication bypasses off. Under Advanced, select `tun0` as the network interface. Use `/media/Downloads` and `/media/Downloads/Incomplete`. |
| [Radarr](http://127.0.0.1:7878) | Enable authentication. Add `/media/Movies` as the root folder. |
| [Sonarr](http://127.0.0.1:8989) | Enable authentication. Add `/media/TV` as the root folder. |
| [Prowlarr](http://127.0.0.1:9696) | Enable authentication. Review the app connections before adding indexers. |
| [Plex](http://127.0.0.1:32400/web) | Claim your server. Point Movies at `/media/Movies`, TV at `/media/TV` and transcoding at `/transcode`. |

On first launch, look for qBittorrent’s temporary login in a **private terminal**. These logs may contain credentials.

```bash
docker compose logs qbittorrent
```

## 4. Connect the apps

Use service names inside Compose. The browser links above are for people using the web interfaces.

1. Create qBittorrent categories `radarr`, `sonarr` and `prowlarr`. Leave their save paths blank.
2. In each manager and Prowlarr, add a qBittorrent download client. Use host `gluetun`, port `20143` (or your `QBT_WEB_PORT`), HTTP and your new credentials. Select the matching category. Test and save each connection.
3. In Radarr and Sonarr, enable completed download handling and hardlinks. Leave automatic completed-download removal off while testing. All three apps see the same `/media/Downloads` path.
4. In Prowlarr, add Radarr and Sonarr under Settings → Apps. Set the Prowlarr URL to `http://prowlarr:9696`. Use `http://radarr:7878` and `http://sonarr:8989` with the respective API keys from Settings → General. Test each link. Choose Full Sync only for indexers you want Prowlarr to manage.

## 5. Add Recyclarr

Follow [the four quality profiles and Recyclarr setup](docs/recyclarr.md). It includes the profile order, secret file, preview and first sync. If you skip this step, the other six services still work.

## Everyday commands

Run commands from the same folder. Choose the command for the action you need. Include the configured profile after setting up Recyclarr.

- Check status with `docker compose --profile configured ps`.
- Stop the stack with `docker compose --profile configured stop`.
- Start existing containers with `docker compose --profile configured start`.

For the six-service setup, omit `--profile configured`. Before changing versions, [back up and test a restore](docs/operations.md#backup-and-upgrades). Review the [settings reference](docs/configuration.md) for the original naming, size and retention policies.

**Validation scope.** On Ubuntu 24.04, a separate test project verified all seven services, 106 scores, authenticated app links, hardlinks using synthetic files, read-only Plex access and recovery after stopping the downloader. A sample restore recovered both Sonarr profiles. These checks used cached images and a dedicated test VPN. The complete interactive setup, real media imports, playback, reboot recovery and a full restore still need testing. Use only content and services you have permission to access.
