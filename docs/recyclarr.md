# Quality profiles and Recyclarr

This step is for manual Compose installations. The [guided installer](guided.md) creates these profiles and renders its own configuration.

## Create the four profiles

In each manager, open Settings → Profiles. Create the profiles below using the exact names. Enable upgrades. Set the minimum format score and upgrade-until score to 0, and the minimum upgrade increment to 1. Choose Original language in Radarr. For each WEB group, keep the matching WEBRip and WEBDL qualities together.

The lists below put the **most preferred quality first**, as displayed in the manager. Enable only the listed items. Use the first entry as the upgrade cutoff.

### Radarr / Plex - HD

Bluray-1080p → WEB 1080p → Bluray-720p

### Radarr / Plex - 4K

Bluray-2160p → WEB 2160p

### Sonarr / Plex - Current

WEB 1080p → Bluray-1080p → HDTV-1080p → WEB 720p → Bluray-720p → HDTV-720p → Bluray-576p → Bluray-480p → WEB 480p → DVD → SDTV

### Sonarr / Plex - Archive

WEB 2160p → Bluray-1080p Remux → WEB 1080p → Bluray-2160p → Bluray-1080p → HDTV-1080p → WEB 720p → Bluray-720p → HDTV-720p → Bluray-576p → Bluray-480p → WEB 480p → DVD → SDTV

Recyclarr assigns custom formats and scores to these profiles. It leaves the existing quality order in place. The source policies list qualities in the opposite direction, from lowest to highest preference. See [Radarr](../policy/radarr.json) and [Sonarr](../policy/sonarr.json) for the score tables and optional size limits.

## Supply keys privately

Run these commands from the checkout. If you changed `STATE_ROOT`, use that path in the first command. Use a fresh Recyclarr folder. Keep your real secrets file outside the checkout.

```bash
state="$HOME/media-state"
umask 077
mkdir -p "$state/recyclarr/configs"
cp -n recyclarr/radarr.yml recyclarr/sonarr.yml "$state/recyclarr/configs/"
cp -n recyclarr/secrets.yml.example "$state/recyclarr/secrets.yml"
chmod 600 "$state/recyclarr/secrets.yml"
```

Edit the **copied** `secrets.yml` with each manager’s API key from Settings → General. Keep the quotes around each value. The two templates read these values through [Recyclarr secrets](https://recyclarr.dev/reference/configuration/value-substitution/). Each template has 22 custom formats. Deletion of old custom formats is disabled.

## Preview and sync

Use an interactive terminal so the preview tables are visible. Stop if you see only log messages, unknown profiles or unexpected changes.

```bash
docker compose --profile configured run --rm --no-deps recyclarr sync --preview
```

Once the changes match your expectations, apply them and start the scheduled service.

```bash
docker compose --profile configured run --rm --no-deps recyclarr sync
docker compose --profile configured up -d recyclarr
docker compose --profile configured ps
```

Check both managers for the custom formats and score assignments. Zero scores may be absent from the change preview. Select the desired profile when adding a movie or series. The copy under the state directory is the active configuration. Review differences there before adopting future template updates.
