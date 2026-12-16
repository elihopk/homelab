# Roles Overview

One role per service or cross-cutting concern. Service roles pull in their base roles through `meta/main.yml` dependencies, so a play only names the service role.

---

## Dependencies

```mermaid
flowchart LR
  node_exporter["prometheus.prometheus<br/>node_exporter"]
  vm --> node_exporter
  db --> vm
  backup --> vm
  media --> vm & docker
  proxy --> vm & docker
  owncloud --> vm & docker
  vaultwarden --> vm & docker
  budget --> vm & docker
  resume --> vm & docker
  misc --> vm & docker
  search --> vm & docker
  monitor --> vm & docker
  docker -.->|include_role| cadvisor["prometheus.prometheus<br/>cadvisor"]
  db -.->|include_role| pgexp["prometheus.prometheus<br/>postgres_exporter"]
  services["service roles"] -.->|"include_role pki<br/>tasks_from: install"| pki
```

`pki`, `firewall`, `unattended_upgrades`, `mail_relay` and `opnsense` have no dependencies and are applied by their own plays (`prelude.yml`, `services.yml`, `opnsense.yml`).

---

## Base and platform

| Role | Applied to | What it does |
|---|---|---|
| `vm` | every VM (dependency) | rsync, sqlite3, qemu-guest-agent; node_exporter. |
| `docker` | `docker` group (dependency) | Docker CE from Docker's apt repo, user in the `docker` group, cAdvisor on port 8085. On every docker host except monitor, an `alloy` compose project with Alloy (logs → Loki gateway) and Watchtower (email notifications through maddy). Owns the `Restart compose stack` and `Restart alloy stack` handlers that service roles notify. |
| `pki` | all hosts except the router (`prelude.yml`, `deploy-homelab.yml`) | `ca.yml`: local CA in `pki/` on the control node. `issue.yml`: a cert per host in `pki_cert_hosts` with IP + name + `pki_extra_sans`, re-issued when SANs change or within 30 days of expiry, plus `.pkcs8.key`, `.fullchain.crt` and `.pfx`. `trust.yml`: CA in every host's trust store. `install.yml`: copies cert files into a service's directory. `proxmox.yml`: CA-signed pveproxy cert. |
| `proxmox_sso` | proxmox_servers (`services.yml`, tag `proxmox_sso`) | Proxmox OpenID realm `authelia` (Authelia client `proxmox`, username claim `preferred_username`, no autocreate), `<user>@authelia` accounts with `Administrator` on `/` for `proxmox_sso_admins`, the `retired-templates` pool (old debian-ci templates, filled by `deploy-homelab.yml`) with `NoAccess` for those accounts so it's hidden from them, and an `/etc/hosts` pin of `auth.hopk.net` to the proxy. Realm/users are cluster-wide, so those tasks run once. Only creates a missing realm: rotate the secret with `pveum realm modify authelia --client-key ...`. |
| `firewall` | all hosts except the router | nftables table `inet homelab_fw`, loaded by `homelab-firewall.service`, applied with a rollback timer (see operations.md). |
| `unattended_upgrades` | all hosts except the router | Debian-Security only, daily; VMs reboot at 12:00 UTC if needed (not hypervisors); mail on error. |
| `mail_relay` | VMs | msmtp + msmtp-mta as `sendmail`, relaying to maddy on the proxy (`smtp.hopk.net:587`, STARTTLS, `relay@hopk.net`); root's mail goes to the owner. |

## Data

| Role | What it does |
|---|---|
| `db` | Versioned PostgreSQL packages (`db_postgres_version`, currently 17), local-CA server cert, `ssl = on` with TLS 1.2+, `pg_hba.conf` that only accepts LAN clients with `hostssl` (servers subnet and the desktop). Roles and databases from the vaulted `postgres_dbs` map, pgagent extension, and postgres_exporter as a password-less `pg_monitor` role over the Unix socket. Restarts only when config or certs change. |
| `backup` | borgbackup + borgmatic via pipx, `config.yaml` from template, OPNsense API credentials, backup SSH key, `/etc/borgmatic/known_hosts` filled with each VM's real host key, upstream systemd service/timer with a write/capability override for `/backup`. See backups.md. |

## Edge and access

| Role | What it does |
|---|---|
| `proxy` | Traefik v3 (file provider `dyn.toml`, Let's Encrypt wildcard via Namecheap DNS-01, CrowdSec bouncer plugin, `serversTransport.rootCAs` = local CA), Authelia 4 (Postgres + Redis, CA in `certificates_directory`), CrowdSec with Postgres storage and an HTTPS LAPI on `:8080`, maddy on `:587` relaying to Resend with the Traefik wildcard cert (extracted by `traefik-certs-dumper`), host logrotate for Traefik/Authelia logs. A fresh proxy (no `crowdsec-state/traefik_bouncer.key`) wipes and recreates CrowdSec's state; otherwise state is kept. Registers the router's CrowdSec machine and bouncer. |
| `opnsense` | Run by `opnsense.yml`. Unbound host override, firewall rule for the backup VM, remote syslog to Alloy, CrowdSec settings via the API; LAPI credentials, bouncer config and CA over SSH. See opnsense.md. |

## Applications

| Role | Host | What it does |
|---|---|---|
| `media` | media1 | Intel GPU drivers, compose stack (Plex, Radarr, Sonarr, Prowlarr, Bazarr, Seerr, Tautulli, SABnzbd, Cleanuparr (clears stuck *arr queue items; configured in its UI), qBittorrent with the VueTorrent UI inside a gluetun TorGuard WireGuard tunnel with kill switch), templated app configs with API keys and Postgres connection strings, native TLS for most apps and an nginx sidecar for Bazarr/Seerr/Cleanuparr. qBittorrent's seeding goal (`media_qbittorrent_max_ratio` / `media_qbittorrent_max_seeding_minutes`, default 0 / 0 = leech only, stop on completion) and categories (`radarr`, `tv-sonarr` -> `/data/torrents/{movies,tv}`) live in the role defaults; its web UI password is the vault var `qbittorrent_webui_password_pbkdf2`, in qBittorrent's own `@ByteArray(salt:hash)` format (operations.md). Library + downloads on a second nocow disk (scsi1, XFS at `~/data`, mounted into containers as `/data`) so imports are hardlinks; Docker waits for that mount. |
| `owncloud` | owncloud | oCIS 9 + oCIS collaboration service + Collabora CODE (WOPI proof keys from a one-shot `alpine/openssl` init container), app registry and CSP, local-CA certs for oCIS and Collabora. |
| `vaultwarden` | vaultwarden | Vaultwarden with Rocket TLS (full chain + PKCS#8 key), Postgres backend. |
| `budget` | budget | Actual Budget serving the local-CA cert on 5006. |
| `resume` | resume | Reactive Resume v6 (Postgres, SMTP via the relay) behind an nginx TLS sidecar on 3000. |
| `misc` | misc | Shared VM for one-off apps, listed in `misc_apps` (`defaults/main.yml`, which also has the steps to add one). One nginx `tls-sidecar` with a port per app; data under `config_dest/<app>`. Currently Mealie on 9000: Postgres on db1 (verify-full), SMTP via the relay, OIDC login through Authelia (client `mealie`), sign-up and password login off. |
| `search` | search | SearXNG (Granian TLS on 8080, metrics endpoint) with Valkey. |
| `monitor` | monitor | Grafana (HTTPS, Postgres, Redis remote cache), Prometheus v3 (localhost only, 30 days / 10 GB), Loki 3 behind `loki-gateway`, Alloy (Docker logs + syslog on 1514), pve_exporter, provisioned datasources and the SearXNG alert, Watchtower. |

---

Each role keeps the usual layout: `meta/` (dependencies), `tasks/`, `templates/` and `files/`, `handlers/`, and `defaults/` for the tunables (`db_postgres_version`, `firewall_*`, `pki_*`, `unattended_upgrades_*`, `opnsense_*`).
