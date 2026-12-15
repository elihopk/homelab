# Backups

The `backup` VM pulls every host's state, then borgmatic stores it in an encrypted, deduplicated borg repository on a Hetzner Storage Box. No other host has credentials for the repository. There is no Proxmox Backup Server: borg plus an idempotent redeploy (`deploy-homelab.yml`) is the recovery plan.

---

## How a run works

```mermaid
sequenceDiagram
  participant T as borgmatic.timer (daily)
  participant B as backup VM (borgmatic)
  participant O as OPNsense API
  participant V as VMs (sudo rsync)
  participant P as db1 PostgreSQL
  participant H as Hetzner Storage Box
  T->>B: start borgmatic.service
  B->>O: GET /api/core/backup/download/this (backup-api key)
  O-->>B: config.xml → /backup/opnsense/
  B->>V: sqlite3 .backup of Tautulli, Plex, SABnzbd, Actual DBs
  B->>V: stop oCIS stack (owncloud)
  V-->>B: rsync config_dest of media1, proxy, vaultwarden, budget, owncloud, resume, search, misc, monitor → /backup/
  B->>V: start oCIS stack
  B->>P: pg_dump all databases (TLS verify-full)
  B->>H: borg create /backup + DB dumps (repokey-blake2, ssh :23)
  B->>H: prune (7 daily, 4 weekly, 6 monthly, 1 yearly)
  B->>V: remove .bak copies, empty /backup
  Note over B: on failure: systemd OnFailure mails the owner
```

- **Schedule**: `roles/backup/files/borgmatic.timer`, 4:00 AM America/New_York (`Persistent=true`, up to 10 minutes random delay, plus the service's 1 minute start delay). Keep reboots and deploys out of that window.
- **Sources**: `/backup` on the backup VM (the staging area filled by the hooks) plus every PostgreSQL database on db1. Media libraries, downloads, Plex transcode/cache, SearXNG cache and Redis data are excluded.
- **Consistency**: SQLite databases are copied with `sqlite3 .backup` before the rsync and swapped in on the backup side; oCIS is stopped while its data is copied, in one command that always starts it again.
- **Checks**: repository check every 2 weeks, archive check monthly (last 3 archives).
- **Failure mail**: borgmatic's `after: error` hook mails the owner through msmtp and the maddy relay, and restarts oCIS if the run died while it was stopped.
- **Host keys**: borgmatic's ssh and rsync use `/etc/borgmatic/known_hosts`, which the role fills with each VM's real ed25519 host key. The Storage Box key is accepted on first use.
- **Access**: the backup VM's key is in each VM's `authorized_keys`, limited to the backup VM's IP, because it runs `sudo rsync`. The router config comes through the `backup-api` user, whose only privilege is *Diagnostics: Configuration History*, and a LAN rule managed by `opnsense.yml`.

---

## What the role sets up
1. Build dependencies, then borgbackup and borgmatic with pipx (for root and for the backup user); `/root/.local/bin` is added to sudo's `secure_path`.
2. `/etc/borgmatic/config.yaml` from `roles/backup/templates/config.yaml.j2`, the OPNsense API credentials (`opnsense-api.curlrc`), the SSH key pair, and the pinned `known_hosts`.
3. borgmatic's sample systemd service and timer, vendored in `roles/backup/files/` (no `LoadCredentialEncrypted`, timer at 4 AM Eastern, `OnFailure=borgmatic-notify-failure.service` mails the owner), with a drop-in that keeps `ProtectSystem=full` but allows writes to `/backup` and adds the capabilities root needs there.

The `backup_keys` play in `services.yml` adds the public key to every VM and to the Storage Box (`ssh-copy-id`).

---

## Restore (high level)
1. Rebuild the hosts if needed (`ansible-playbook deploy-homelab.yml`), then stop all Docker stacks, including the `alloy` stacks.
2. SSH into the backup VM.
3. `sudo borgmatic list` to choose an archive.
4. `sudo borgmatic extract --archive <name>`. The `after: extract` hook rsyncs each host's files back to its `config_dest` and restores borgmatic's own config.
5. `sudo borgmatic restore --archive <name>` to restore the PostgreSQL databases.
6. Start all Docker stacks and check each service.

The router config is in each archive under `backup/opnsense/config.xml`; restore it in the OPNsense GUI (opnsense.md).

---

## Maintenance
- `systemctl status borgmatic.timer` and `journalctl -u borgmatic` on the backup VM.
- A failed run emails right away: `borgmatic.service` has `OnFailure=borgmatic-notify-failure.service`, which mails the last 60 journal lines to `owner_email`. borgmatic's own `after: error` hooks are not used for this, because errors in `everything` hooks (all the pulls) never trigger them. Each successful run writes `borgmatic_last_success_timestamp_seconds` to `/var/lib/node_exporter/borgmatic.prom`; Grafana emails when it is more than 26 hours old, or missing entirely (`alerting/backup.yml`), so a timer that stops firing is caught too.
- Test a full restore periodically.
- Back up the control node's `pki/` directory and vault password separately; they are not in borg.
