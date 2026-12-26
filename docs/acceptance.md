# Acceptance checklist

Run against a disposable Linux guest. Do not mount real libraries or expose private services to the guest. Use disposable credentials, a dedicated VPN profile and generated or owner-authorized samples. Never reuse a production database. Record versions, test results and outstanding issues without raw credentials or application history.

## Offline checks

From the repository root, use Python 3.10 or later. The second command also validates the CPU and GPU Compose models when Docker Compose is installed. Neither test command starts containers.

```sh
python3 -B -m unittest discover -s tests -v
TEST_COMPOSE=docker python3 -B -m unittest discover -s tests -v
```

## Clean installation

- [ ] Confirm a new guest, no pre-existing service data, adequate space and a full-tunnel VPN profile. Verify the architecture and pull all seven pinned images.
- [ ] Run the guided install. Check the host link probe and the management interfaces from the intended client. Confirm management ports are unavailable to an unrelated LAN client.
- [ ] Stop after the first preview and resume. Review the preview and complete the sync. Verify 26 Radarr formats, 27 Sonarr formats and 106 assignments across the four profiles. Check all names, groups, order, cutoffs and the three downloader categories.
- [ ] Repeat setup with unchanged inputs. Confirm no duplicate client, profile, indexer link or timer. Change a managed setting on the guest and confirm drift is reported.
- [ ] Use the check command. Confirm a new owner can complete Plex onboarding and indexer selection with the written instructions alone.

## Data and recovery

- [ ] Inspect the effective mounts on running containers. With disposable sample files, confirm qBittorrent sees Downloads only, Plex sees Movies and TV read-only, and both managers see all three under one media mount. Confirm Plex can write to `/transcode`.
- [ ] Verify anonymous requests to the protected qBittorrent version endpoint are denied from both loopback and a manager. Test the three authenticated download clients individually.
- [ ] In the isolated lab, confirm a stale namespace or missing tunnel stops guided recovery before downloader start. Verify a healthy rerun leaves both container IDs unchanged and a successful recovery attaches to the replacement VPN ID.

- [ ] Import a legal synthetic movie and episode with retention enabled. Verify file identity before cleanup, naming, subtitles, library notifications, playback and direct play without GPU. Compare the device and inode for source and imported files using `stat -c '%d %i %h' FILE` on Linux.
- [ ] Delay an import beyond five minutes with a disposable download. Verify retention preserves it. Use a separate empty installation for destructive mode. Record whether deletion precedes import and whether the trash is recoverable.
- [ ] Independently verify VPN egress and DNS on the guest. Interrupt the tunnel and verify no traffic escapes, including IPv6. A responsive UI and shared namespace alone cannot prove this.
- [ ] Simulate a transient failure, two consecutive failures, a failed VPN restart and a changed namespace. Confirm reattachment, bounded retries, operator visibility and uninterrupted Plex playback. Test maintenance pause separately.
- [ ] Reboot. Verify the media mount, identities, timer, permissions and Plex. Test a missing mount with the services stopped. Confirm the installer refuses the unintended directory. Arrange host-level mount ordering before automatic Docker startup on systems with separate disks.
- [ ] Restore a cold backup in isolation. Verify account handoffs, profiles and rollback before proposing an upgrade.

## Release review

- [ ] Review source, Git identities, complete history and release archive. Scan for credentials, provider details, personal identifiers, private addresses and media. Check upstream licenses and choose a project license.
- [ ] Install from the exact reviewed archive and record which features have passed. Keep untested platforms and optional features clearly labeled.
