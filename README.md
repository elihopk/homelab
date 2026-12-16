# Homelab — Infrastructure as Code with Ansible

A complete, reproducible **homelab** managed via **Ansible**, from hypervisors and VM lifecycle to system hardening, services, internal TLS, observability, and backups. This repo codifies the entire stack so it can be rebuilt and brought to a known-good state with a single playbook run.

---

## Highlights

- **End-to-end automation**: Proxmox prep and clustering, VM provisioning from a Debian 13 cloud-init template, per-host configuration, and service rollout.
- **Encrypted inside the LAN too**: a local CA (`roles/pki`) issues a cert to every backend, so Traefik → service, clients → PostgreSQL, Alloy → Loki and router → CrowdSec all use verified TLS.
- **Defense in depth**: CrowdSec at the router and at Traefik, Authelia 2FA in front of most apps, an nftables host firewall on every host, key-only SSH, and automatic security updates.
- **Observability first**: metrics and logs from every host, container, the database, Proxmox and the router land in Prometheus and Loki on the monitor VM.
- **Safe to re-apply**: every playbook, `deploy-homelab.yml` included, converges an existing environment without rebuilding it. Stacks restart only when their config changes.
- **Kept current**: Watchtower updates images within their tags, Renovate opens PRs for new majors and automerges toolchain bumps on Sundays, and CI lints every push.

---

## Architecture

Two Proxmox hosts, `virt1` and `virt2`, joined in the cluster `hopknet`. The OPNsense router is a VM on `virt1`. Addresses, VMIDs and sizes come from the `hosts` inventory.

```mermaid
%%{init: {
  "theme": "forest",
  "flowchart": {
    "htmlLabels": true,
    "padding": 15,
    "rankSpacing": 40,
    "nodeSpacing": 55,
    "wrappingWidth": 400
  },
  "layout": "elk"
}}%%
flowchart LR

%% ===================== Outside =====================
WAN["🌐 <b>WAN / Internet</b><br/>80/443 forwarded to proxy only"]
style WAN fill:#d9ebff,stroke:#004c99,stroke-width:2px

WG["🔒 <b>WireGuard VPN</b><br/>10.0.4.0/24"]
style WG fill:#e6e6ff,stroke:#333399,stroke-width:2px

%% ===================== Flat LAN =====================
subgraph LAN["Flat LAN: one L2 segment, no VLANs. The subnets are IP aliases on the OPNsense LAN interface."]
  SUB_SRV["🟦 <b>Servers</b><br/>10.0.1.0/24"]
  SUB_LAN["🟪 <b>Clients</b><br/>10.0.2.0/24<br/>desktop 10.0.2.1 • phone 10.0.2.2"]
  SUB_IOT["🟩 <b>IoT</b><br/>10.0.3.0/24"]
  AP["📶 <b>TP-Link (AP mode)</b><br/>10.0.2.253"]
end
style LAN fill:#fafafa,stroke:#666,stroke-width:1px
style SUB_SRV fill:#e6f3ff,stroke:#004c99,stroke-width:2px
style SUB_LAN fill:#f4ebff,stroke:#663399,stroke-width:2px
style SUB_IOT fill:#e6ffe6,stroke:#1f7a1f,stroke-width:2px
style AP fill:#fff6dd,stroke:#cc9900,stroke-width:2px

%% ===================== Proxmox cluster "hopknet" =====================
subgraph VIRT1["🟧 virt1 • 10.0.1.1 • Proxmox (cluster hopknet)"]
  OPN["🛡️ <b>OPNsense</b><br/>VMID 101 • 10.0.1.254 / 10.0.2.254<br/>2 Cores • 4GB RAM • 20GB Disk<br/>Suricata IPS • Unbound (DoT to Quad9) • WireGuard<br/>CrowdSec agent + firewall bouncer"]
  V1_PROXY["🖥️ <b>proxy</b><br/>VMID 102 • 10.0.1.11<br/>2 Cores • 2GB RAM • 30GB Disk<br/>Docker - Traefik, Authelia, CrowdSec LAPI, Redis,<br/>maddy SMTP relay, traefik-certs-dumper"]
  V1_BACKUP["💾 <b>backup</b><br/>VMID 103 • 10.0.1.12<br/>2 Cores • 2GB RAM • 100GB Disk<br/>Bare Metal - borg, borgmatic (pulls via rsync)"]
  V1_MISC["🧺 <b>misc</b><br/>VMID 104 • 10.0.1.29<br/>2 Cores • 4GB RAM • 50GB Disk<br/>Docker - one-off apps: Mealie, nginx TLS sidecar"]
end
style VIRT1 fill:#fff4e8,stroke:#d97a00,stroke-width:2px
style OPN fill:#ffe9db,stroke:#cc5200,stroke-width:2px

subgraph VIRT2["🟥 virt2 • 10.0.1.2 • Proxmox"]
  V2_MEDIA1["🎬 <b>media1</b><br/>VMID 201 • 10.0.1.21<br/>4 Cores • 16GB RAM • 100GB Disk + 7TB nocow Data Disk • iGPU passthrough<br/>Docker - Plex, Radarr, Sonarr, Prowlarr, Bazarr, Seerr,<br/>Tautulli, SABnzbd, Cleanuparr, qBittorrent + gluetun, nginx TLS sidecar"]
  V2_DB1["🗄️ <b>db1</b><br/>VMID 202 • 10.0.1.22<br/>4 Cores • 8GB RAM • 100GB Disk<br/>Bare Metal - PostgreSQL (TLS only), postgres_exporter"]
  V2_OWNCLOUD["☁️ <b>owncloud</b><br/>VMID 203 • 10.0.1.23<br/>2 Cores • 4GB RAM • 1TB Disk<br/>Docker - oCIS, oCIS collaboration, Collabora"]
  V2_SEARCH["🔎 <b>search</b><br/>VMID 204 • 10.0.1.24<br/>2 Cores • 2GB RAM • 30GB Disk<br/>Docker - SearXNG, Valkey"]
  V2_MON["📊 <b>monitor</b><br/>VMID 205 • 10.0.1.25<br/>2 Cores • 8GB RAM • 100GB Disk<br/>Docker - Grafana, Prometheus, Loki, Loki gateway,<br/>Alloy (syslog in), pve_exporter, Redis, Watchtower"]
  V2_VW["🔐 <b>vaultwarden</b><br/>VMID 206 • 10.0.1.26<br/>1 Core • 1GB RAM • 20GB Disk<br/>Docker - Vaultwarden"]
  V2_BUDGET["💸 <b>budget</b><br/>VMID 207 • 10.0.1.27<br/>1 Core • 2GB RAM • 20GB Disk<br/>Docker - Actual Budget"]
  V2_RESUME["📄 <b>resume</b><br/>VMID 208 • 10.0.1.28<br/>2 Cores • 2GB RAM • 30GB Disk • host CPU<br/>Docker - Reactive Resume, nginx TLS sidecar"]
end
style VIRT2 fill:#ffeaea,stroke:#cc0000,stroke-width:2px

%% ===================== Links =====================
WAN <--> |enp2s0f0| OPN
WG <--> |wg0| OPN
OPN <--> |"LAN (vmbr0 / enp0s31f6)"| LAN
AP --- SUB_LAN
AP --- SUB_IOT
SUB_SRV --> |enp0s31f6| VIRT1
SUB_SRV --> |enp3s0| VIRT2

%% ===================== Global Services =====================
LEGEND["🌎 <b>On every host</b> (except OPNsense)<br/>nftables host firewall • unattended security upgrades<br/>local-CA trust • key-only SSH • node_exporter<br/><br/><b>Proxmox hosts</b>: smartctl_exporter, rsyslog, CA-signed pveproxy cert<br/><b>VMs</b>: qemu-guest-agent, msmtp → maddy relay<br/><b>Docker hosts</b>: cAdvisor (bare metal)<br/>Alloy + Watchtower (Docker; monitor runs its own)<br/><b>Non-Docker hosts</b> (db1, backup, virt1, virt2): rsyslog → monitor"]
style LEGEND fill:#fffbe6,stroke:#b38f00,stroke-width:1px
```

### Request flow

Only 80/443 are forwarded from the WAN, both to Traefik on the proxy VM. Every hop after Traefik is HTTPS with a local-CA cert that Traefik verifies.

```mermaid
flowchart LR
  user(["Browser / app"]) -->|"80/443"| opn["OPNsense<br/>CrowdSec firewall bouncer<br/>Suricata IPS"]
  opn -->|"port forward"| traefik["Traefik (proxy VM)<br/>Let's Encrypt *.hopk.net<br/>(Namecheap DNS-01)"]
  traefik --> cs{"CrowdSec bouncer plugin"}
  cs -->|"chain-authelia routers"| authelia["Authelia<br/>forwardAuth, 2FA"]
  cs -->|"plex, request, oc, office"| direct(("no SSO"))
  cs -->|"oc"| oidc(("app login via<br/>Authelia OIDC"))
  authelia --> backends
  direct --> backends
  oidc --> backends
  subgraph backends["Backends over HTTPS (local CA)"]
    media["media1<br/>Plex, *arr, SABnzbd,<br/>qBittorrent, Tautulli, Seerr"]
    vw["vaultwarden"]
    budget["budget (Actual)"]
    oc["owncloud<br/>oCIS + Collabora"]
    resume["resume"]
    misc["misc (Mealie)"]
    search["search (SearXNG)"]
    grafana["monitor (Grafana)"]
    pve["virt1 Proxmox UI"]
  end
  backends -.->|"TLS verify-full"| db[("db1 PostgreSQL")]
  authelia -.->|"TLS verify-full"| db
  cs -.->|"HTTPS :8080"| lapi["CrowdSec LAPI"]
  opn -.->|"HTTPS :8080"| lapi
```

Authelia's default policy is `deny`. Most hosts need the `admin` group with two-factor; API paths that apps and mobile clients call (`/api`, Vaultwarden's sync endpoints and similar) are bypassed, and `resume` and `search` are open from inside `10.0.0.0/8`. ownCloud has no forward-auth: it logs users in through Authelia's OpenID Connect provider (two-factor). Mealie, Grafana, Radarr, Actual Budget, Reactive Resume and Proxmox keep forward-auth and also use Authelia OIDC for their own login, so there's only one sign-in. See [docs/security.md](docs/security.md) and [docs/backend-tls.md](docs/backend-tls.md).

---

## Repository Layout

```
ansible.cfg                # Inventory, vault password file, collections path, YubiKey SSH key, ControlPersist
hosts                      # Inventory: hypervisors, VM groups (with VMID/CPU/RAM/disk), opnsense router
group_vars/all/            # config_vars.yml (non-secret) + secrets.yml (vaulted, not committed)
deploy-homelab.yml         # Full bootstrap: CA → Proxmox repos/cluster/template/VMs → host certs → services.yml
homelab-services.yml       # Re-apply: prelude.yml + services.yml
update-services.yml        # prelude.yml + apt upgrade + services.yml (re-pull images) + serial hypervisor reboots
prelude.yml                # SSH pre-warm (YubiKey touches) and local CA/host certs; imported, not run directly
services.yml               # Every service play, tagged per service; imported, not run directly
opnsense.yml               # OPNsense router: syslog, CrowdSec, Unbound override, backup API rule
templates/                 # Shared templates (rsyslog.conf.j2)
roles/                     # One role per service or concern (see below)
docs/                      # Supporting documentation and the architecture diagram
renovate.json              # Renovate: image majors, Galaxy/pip/Actions grouping and automerge
.github/workflows/lint.yml # yamllint + ansible-lint on every push and PR
requirements.txt / .yml    # Pinned control-node tools and Galaxy collections
.pre-commit-config.yaml    # yamllint + ansible-lint before each commit, using the venv
.ansible-lint / .yamllint  # Lint settings
```

> **Not committed:** `group_vars/all/secrets.yml`, `.ansible_vault_pass.txt`, the backup SSH private key (`roles/backup/files/id_rsa`), and `pki/` (the local CA and every issued key). Back up `pki/` and the vault password; losing `pki/` means re-issuing every cert.

---

## Playbooks

```mermaid
flowchart TD
  deploy["deploy-homelab.yml"] --> d1["CA + Proxmox API certs"] --> d2["Proxmox repos, packages, cluster"] --> d3["Debian 13 template, clone + size + start VMs"] --> d4["Host certs on VMs"] --> svc
  hs["homelab-services.yml"] --> prelude
  us["update-services.yml"] --> prelude2["prelude.yml"] --> pkgs["apt upgrade all hosts"] --> svc2["services.yml<br/>(compose_pull=always)"] --> reboot["Reboot virt2, then virt1"]
  prelude["prelude.yml<br/>SSH pre-warm, CA + host certs"] --> svc
  svc["services.yml"]
  svc2 -.-> svc
  svc --> s1["exporters on hypervisors"] --> s2["db"] --> s3["media, proxy, vaultwarden, backup,<br/>owncloud, budget, resume, search, misc, monitor"] --> s4["rsyslog, unattended upgrades + mail relay,<br/>backup keys"] --> s5["compose up (all docker hosts)"] --> s6["firewall"] --> s7["SSH hardening"]
```

- **`deploy-homelab.yml`**: full bootstrap. Creates the local CA and Proxmox API certs, switches Proxmox to the no-subscription repos, upgrades it, forms the cluster when there is more than one node, imports the Debian 13 cloud image as a UEFI/q35 template on each node, clones and configures the VMs, then runs `services.yml`. Re-running it is safe: existing VMs are not re-cloned and keep their SSH host keys (pass `-e deploy_reconfigure_existing_vms=true` to re-apply cloud-init settings on purpose).
- **`homelab-services.yml`**: re-applies every service. Containers are not stopped; compose only recreates what changed, and a changed config restarts its stack once through the `Restart compose stack` handler.
- **`update-services.yml`**: the same, plus `apt` upgrades on every host first, re-pulled images, and a reboot of each hypervisor in turn (virt1 last, it hosts the router). Skip the reboot with `-e reboot=false`.
- **`opnsense.yml`**: configures the router over its API and SSH. Run it after `--tags proxy` (see [docs/opnsense.md](docs/opnsense.md)).

Each service play is tagged (`db`, `media`, `proxy`, ...), so `--tags` and `--limit` scope a run. See [docs/operations.md](docs/operations.md).

---

## Roles

| Role | What it does |
|---|---|
| `vm` | Base packages (rsync, sqlite3, qemu-guest-agent) and node_exporter on every VM. |
| `docker` | Docker CE, cAdvisor (port 8085), and the per-host Alloy + Watchtower stack; owns the `Restart compose stack` handler. |
| `pki` | Local CA on the control node, host certs (plus `.pkcs8.key`, `.fullchain.crt`, `.pfx`) with auto-renewal, CA trust on every host, CA-signed pveproxy cert. |
| `proxmox_sso` | Proxmox web UI login through Authelia (OpenID realm `authelia`, admin accounts). |
| `firewall` | nftables host firewall (own table, own systemd unit) with an SSH-checked automatic rollback. |
| `unattended_upgrades` | Daily Debian security updates; VMs reboot at 04:00 when needed (not the hypervisors). |
| `mail_relay` | msmtp as `sendmail` on VMs, relaying through maddy on the proxy. |
| `db` | PostgreSQL (version pinned by `db_postgres_version`) with TLS-only LAN access, databases/roles from the vault, pgagent, postgres_exporter over the socket. |
| `proxy` | Traefik, Authelia, CrowdSec LAPI (HTTPS) + Traefik bouncer plugin, Redis, maddy SMTP relay to Resend, logrotate; registers the router's CrowdSec agent and bouncer. |
| `media` | Plex (iGPU), Radarr, Sonarr, Prowlarr, Bazarr, Seerr, Tautulli, SABnzbd, Cleanuparr, qBittorrent (VueTorrent UI) behind a gluetun WireGuard VPN, and an nginx TLS sidecar for Bazarr/Seerr/Cleanuparr. |
| `owncloud` | ownCloud Infinite Scale with Collabora (WOPI), CSP and app registry. |
| `vaultwarden` | Vaultwarden, serving TLS itself. |
| `budget` | Actual Budget with a CA-signed cert. |
| `resume` | Reactive Resume behind an nginx TLS sidecar. |
| `misc` | Shared VM for one-off apps (`misc_apps`); currently Mealie (Postgres, OIDC via Authelia) behind an nginx TLS sidecar. |
| `search` | SearXNG (Granian TLS, metrics) with Valkey. |
| `monitor` | Grafana, Prometheus, Loki behind an HTTPS/basic-auth push gateway, Alloy syslog receiver, pve_exporter, provisioned datasources and alerts, Watchtower. |
| `backup` | borg + borgmatic (pipx), pull-based backups to a Hetzner Storage Box, pinned host keys, router `config.xml` pull, failure mail. |
| `opnsense` | Router remote syslog, CrowdSec agent + bouncer against the proxy LAPI, Unbound host override, backup API firewall rule. |

More detail: [docs/roles.md](docs/roles.md).

---

## Configuration

- **Inventory (`hosts`)**: groups `proxmox_servers`, `db_servers`, `media_servers`, `infrastructure` (backup, proxy, owncloud, monitor), `apps` (vaultwarden, budget, resume, search, misc), plus `docker` (every host running containers), `vms` (everything Proxmox clones) and `opnsense`. Each VM sets its `proxmox_host`, `vmid`, CPU, RAM and disk; `deploy-homelab.yml` builds the VMs from these.
- **Variables**: `group_vars/all/config_vars.yml` holds non-secret settings (owner, CrowdSec allowlist, gateway, borg repo, SSH public key, router address). `group_vars/all/secrets.yml` (Ansible Vault) holds passwords, API keys and the `postgres_dbs` map. Ansible loads both for every play.
- **Router exclusion**: every play that targets `all` uses `all:!opnsense`; only the SSH pre-warm and `opnsense.yml` touch the router.

---

## Requirements

- **Python 3.13+** on the control node. `requirements.txt` pins only the tools used directly (`ansible-core~=2.22.1`, `ansible-lint`, `pre-commit`); install them into the repo's `.venv`, not system-wide.
- **Collections** are pinned in `requirements.yml` (Ansible 15.1.0 versions plus `prometheus.prometheus`) and installed into `./.ansible/collections` (`collections_path` in `ansible.cfg`): `ansible.posix`, `community.crypto`, `community.docker`, `community.general`, `community.postgresql`, `community.proxmox`, `prometheus.prometheus`.
- **SSH** uses a YubiKey-backed key (`private_key_file` in `ansible.cfg`); each new connection needs a touch, which is why playbooks pre-warm connections and keep them for 2 hours.
- Proxmox installed by hand (btrfs) and a working network. VMs are Debian 13 (trixie) from the cloud image.

```bash
python3 -m venv --clear .venv
.venv/bin/python -m pip install -r requirements.txt
source .venv/bin/activate              # or: direnv allow
ansible-galaxy collection install -r requirements.yml --force
pre-commit install
```

---

## Typical Workflows

```bash
ansible-playbook deploy-homelab.yml                    # bootstrap (or converge) everything
ansible-playbook homelab-services.yml                  # re-apply services, no OS updates
ansible-playbook homelab-services.yml --tags monitor   # one service
ansible-playbook update-services.yml                   # OS + image updates, reboot hypervisors
ansible-playbook update-services.yml -e reboot=false   # same, no reboots
ansible-playbook opnsense.yml                          # router integration
```

---

## Further Documentation

- [Bootstrap](docs/bootstrap.md): bringing a new environment online, and what to put in the vault.
- [Operations](docs/operations.md): playbooks, tags, firewall, updates, mail, Postgres upgrade, tooling.
- [Roles](docs/roles.md): every role, what it depends on, and what it installs.
- [Security](docs/security.md): SSH, access control, TLS, firewall, secrets, and image policy.
- [Backend TLS](docs/backend-tls.md): how each Traefik backend serves HTTPS, and the one-time manual steps.
- [Observability](docs/observability.md): metrics and log pipelines, scrape targets, and the Proxmox exporter token.
- [Backups](docs/backups.md): how borgmatic pulls and stores backups, and how to restore.
- [OPNsense](docs/opnsense.md): what `opnsense.yml` manages, its API user and run order.
