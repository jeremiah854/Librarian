# Librarian v0.2.0

Phase 2 adds recommendations, franchise-gap detection, director affinity, unwatched-gem discovery, upgrade candidates, a collection personality profile, and an HTML dashboard.

## Upgrade

```bash
cd /docker
cp -a librarian librarian-v0.1-backup
```

Extract this archive over `/docker/librarian`, preserving `.env` and `output`.
Add your host IDs to `.env` (confirm with `id`):

```dotenv
PUID=1000
PGID=1000
```

Then:

```bash
cd /docker/librarian
sudo chown -R "$(id -u):$(id -g)" output
docker compose build
docker compose run --rm analyst
```

To refresh Plex data first:

```bash
docker compose run --rm librarian
docker compose run --rm analyst
```

Open `/docker/librarian/output/phase2_report.html`.

New files: `recommendations.csv`, `franchise_gaps.csv`, `director_affinity.csv`, `unwatched_gems.csv`, `upgrade_candidates.csv`, `collection_profile.json`, and `phase2_report.html`.
