# Media Stack

A guided setup for a fresh Linux media server. One Docker Compose project runs Plex, two library managers, an indexer manager, a profile synchronizer and a VPN-connected downloader.

**Development preview.** On Ubuntu 24.04 x86-64, a lab deployment reached seven running services and verified the configured connections. A controlled tunnel interruption blocked the tested downloader requests. A fresh run of the final archive, library imports, Plex playback and reboot recovery still need verification. Use a disposable host with empty storage and your own accounts. Never point this build at an existing installation.

## What runs where

```text
                      Prowlarr
                       /    \
              Radarr          Sonarr    ← Recyclarr scores both
                 \            /
                gluetun on the management bridge
                         │ shared network namespace
                    qBittorrent
                         │
               /media/Downloads
                         │ import through Radarr or Sonarr
               /media/Movies   /media/TV
                         │
                  Plex (host network)
```

Plex mounts the libraries read-only. The managers and downloader see the same paths. Only Gluetun publishes the downloader UI port. There is no router VLAN requirement, public peer port, automatic image updater or Docker socket mount inside a container.

## Before you start

Use a dedicated non-root account that can operate the local Linux Docker Engine. Docker access gives extensive host privileges. Use only a trusted host and inspect the code before running it. Start with x86-64, Python 3.10 or newer including timezone data, Git, the Docker Compose plugin and a working TUN device. Check the following on the target.

```sh
python3 --version
docker info
docker compose version
test -c /dev/net/tun && echo "TUN available"
```

You need a single full-tunnel WireGuard configuration from your VPN provider. Store it outside the checkout and both data roots, readable only by your setup account. The file needs an interface address and private key, one peer, a public key, a reachable endpoint and an IPv4 default route. See [Gluetun custom provider setup](https://github.com/qdm12/gluetun-wiki/blob/main/setup/providers/custom.md). Keep the profile private.

Prepare **empty**, separate directories. Confirm the storage is mounted first. The following example uses your home directory. Supply the absolute paths printed below to the installer. The installer accepts simple paths without spaces or shell expansion.

```sh
mkdir -m 700 "$HOME/media-state" "$HOME/media-library"
printf '%s\n' "$HOME/media-state" "$HOME/media-library"
```

Use a fresh checkout or unpacked archive on the Linux machine. From its root run the following.

```sh
chmod +x setup.sh
./setup.sh --help
./setup.sh install
```

### What to enter

1. Enter the state directory, library directory, timezone and absolute path to your WireGuard file. For Plex callbacks, enter the host's trusted LAN address reachable from the containers or leave it empty for manual setup. Choose `off` for software transcoding or `dri` for the optional render device.
2. Leave cleanup on **retain** for initial testing. The optional five-minute policy can remove unimported content even while a manager is offline. It requires confirmation again before applying the setting.
3. Review the plan before typing `START`. The installer creates local state, tests hardlinks using temporary samples, pulls pinned images and starts the services. Recyclarr waits until the profiles exist.
4. Complete the account steps below. At the terminal prompt, press Enter to continue or type `later` to pause. Resume with `./setup.sh configure`.
5. Confirm `CONFIGURE` only on a fresh installation. Run interactively in a terminal so Recyclarr displays the preview tables. If the preview shows only log messages, stop before confirming and rerun `./setup.sh configure` in an interactive terminal. Inspect the Recyclarr preview. Type `SYNC` only when the proposed changes are expected. Enter your permanent qBittorrent credentials when prompted. Keep the terminal session private.
6. Add your own indexers in Prowlarr after reviewing its sync targets. Select the intended profile when adding a movie or series. Complete Plex onboarding, then follow [acceptance checks](docs/acceptance.md) before enabling automatic recovery.

### Local account setup

Management ports bind to IPv4 loopback. From a separate computer use an SSH tunnel. Replace `operator@server` with your account and server. Adjust the downloader port if you changed it. Keep the tunnel open while using the browser.

```sh
ssh -N -L 7878:127.0.0.1:7878 -L 8989:127.0.0.1:8989 -L 9696:127.0.0.1:9696 -L 20143:127.0.0.1:20143 -L 32400:127.0.0.1:32400 operator@server
```

| Interface | Open in a browser | Owner action |
|---|---|---|
| Radarr | [Movies](http://127.0.0.1:7878) | Set up authentication |
| Sonarr | [TV](http://127.0.0.1:8989) | Set up authentication |
| Prowlarr | [Indexers](http://127.0.0.1:9696) | Set up authentication. Leave indexers empty until links are configured |
| qBittorrent | [Downloads](http://127.0.0.1:20143) | Set a permanent password before continuing |
| Plex | [Server setup](http://127.0.0.1:32400/web) | Claim your server and add the libraries |

The [LinuxServer qBittorrent image](https://docs.linuxserver.io/images/docker-qbittorrent/) prints a temporary administrator password on the first run. The command below displays sensitive output. Run it only in a private terminal and do not share the log.

```sh
docker logs "$(docker ps -q --filter label=com.docker.compose.project=seven-media --filter label=com.docker.compose.service=qbittorrent)"
```

Plex uses the host network. Review reachability and firewall rules before starting the stack. Create Movies at `/media/Movies` and TV at `/media/TV`. Enable automatic partial scanning and a daily fallback scan. For transcoding choose `/transcode`. Only enable hardware acceleration if your equipment and account support it.

For automated refresh, use `./setup.sh plex` with a trusted, private Plex host. This optional adapter supplies a Plex token to the two managers, which reach the server over HTTP. Use the applications' own Plex sign-in instead if you prefer. Manual notifications must be verified separately. No Plex token belongs in the repository.

### Verify and maintain

```sh
./setup.sh status
./setup.sh check
```

The check reads settings without reapplying them. It cannot prove tunnel isolation or successful playback. Use [the test checklist](docs/acceptance.md) and [operations guide](docs/operations.md). Review [policy and configuration](docs/configuration.md) before changing settings.

Use only content and services you have permission to access. No media, provider accounts, third-party database dumps, private network configuration or preconfigured indexers are included.
