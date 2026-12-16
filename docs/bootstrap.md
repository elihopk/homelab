# Bootstrap — Bringing a New Deployment Online

End-to-end provisioning: hypervisors → VMs → base OS → services → firewall and SSH hardening, all from `deploy-homelab.yml`.

---

## Prerequisites

- Proxmox installed by hand on every hypervisor, with **btrfs** (zstd compression). The playbook uses the `local-btrfs` storage for root disks and creates `local-nocow` (a `chattr +C` subvolume at `/var/lib/pve/local-nocow`) for data disks that are rewritten constantly, such as media1's library and downloads.
- A working network. If the router is a VM it must be on `virt1` and be running first; keep backups of its config (see opnsense.md and backups.md).
- SSH as `root` from the control node to each Proxmox host with the YubiKey key named in `ansible.cfg`.
- The control-node toolchain from the README (`.venv`, collections in `.ansible/collections`).

---

## Steps

### 1) Install Proxmox
Install Proxmox on all hypervisors and give them the addresses in `hosts` (virt1 `10.0.1.1`, virt2 `10.0.1.2`).

### 2) Adjust the inventory and variables
- `hosts`: VMIDs, IPs, `proxmox_host`, CPU, RAM and disk per VM. Every VM in the `vms` group is cloned; every host running containers must also be in `docker`.
- `group_vars/all/config_vars.yml`: owner, `default_gateway`, `crowdsec_allowlist`, `backup_borg_repo`, `ssh_public_keys` (paths to the two YubiKey `.pub` files), router address.
- `roles/pki/defaults/main.yml`: `pki_cert_hosts` and `pki_extra_sans` if you add a host or a hostname.

### 3) Secrets
Create the vault password file named in `ansible.cfg` and `group_vars/all/secrets.yml` (`ansible-vault create group_vars/all/secrets.yml`). The roles reference these vault variables:

| Area | Variables |
|---|---|
| Proxmox / VMs | `proxmox_servers.proxmox_password`, and a per-VM dict named after each host with `ansible_password` (cloud-init password) |
| PostgreSQL | `postgres_password`, `postgres_dbs` (map of database → user/password: authelia, bazarr, crowdsec, grafana, prowlarr, mealie, radarr, resume, seerr, sonarr, vaultwarden) |
| Proxy | `namecheap_api_user`, `namecheap_api_key`, `authelia_user_password`, `crowdsec_remote_api_login`, `crowdsec_remote_api_password`, `crowdsec_opnsense_machine_password`, `crowdsec_opnsense_bouncer_key`, `smtp_relay_password`, `resend_api_key`, `authelia_oidc_hmac_secret`, and a pbkdf2 digest `<app>_oidc_client_secret_digest` per OIDC client (`mealie`, `grafana`, `radarr`, `cleanuparr`, `actual`, `resume`, `proxmox`; ownCloud is a public client with no secret), plus whatever `roles/proxy/templates/authelia/secrets/*.j2` reference |
| Media | `radarr_*` (incl. `radarr_oidc_client_secret`), `sonarr_*`, `prowlarr_*` (api/master keys), `bazarr_*`, `sabnzbd_*`, `tautulli_*`, `seerr_*`, `cleanuparr_oidc_client_secret` (pasted into Cleanuparr's UI, not templated), `plex_api_key`, `tmdb_api_key`, `qbittorrent_webui_password_pbkdf2` (see roles.md, media), `vpn_wireguard_private_key` (TorGuard WireGuard), `news_demon_username`, `news_demon_password` |
| Other apps | `ocis_admin_password`, `ocis_jwt_secret`, `collabora_password`, `collaboration_wopi_secret`, `resume_auth_secret`, `resume_encryption_secret`, `searxng_secret_key`, `searxng_metrics_password`, and the plain OIDC client secrets `mealie_oidc_client_secret`, `actual_oidc_client_secret`, `resume_oidc_client_secret`, `proxmox_oidc_client_secret` |
| Monitoring | `grafana_password`, `grafana_oidc_client_secret`, `grafana_secret_key`, `loki_push_password`, optional `pve_exporter_user` / `pve_exporter_token_name` / `pve_exporter_token_value` |
| Backups | `borg_passphrase`, `opnsense_backup_api_key`, `opnsense_backup_api_secret` |
| Router | `opnsense_api_key`, `opnsense_api_secret` |
| PKI (optional) | `pki_ca_passphrase` to encrypt the CA key |

Authelia OIDC client secrets are stored twice: the app gets the plain value (`mealie_oidc_client_secret`) and Authelia gets its digest (`mealie_oidc_client_secret_digest`). Generate both with `docker run --rm authelia/authelia:4 authelia crypto hash generate pbkdf2 --variant sha512 --random --random.length 72 --random.charset rfc3986`, which prints the random password and its digest. `authelia_oidc_hmac_secret` is any random string of 64+ characters (`openssl rand -hex 64`).

Put the backup key pair in `roles/backup/files/id_rsa{,.pub}` (the private key is gitignored).

### 4) Deploy
```bash
ansible-playbook deploy-homelab.yml
```
It creates the local CA in `pki/` (back this up), installs CA-signed API certs on Proxmox, forms the cluster, builds a Debian 13 UEFI template on each node, clones and starts the VMs, waits for SSH, issues host certs, and runs every service play. The firewall and SSH hardening come last, so a lockout can't stop services from being configured.

The run is safe to repeat. Only VMs cloned in this run get cloud-init settings and have their old host keys removed from `known_hosts`.

### 5) Router
`ansible-playbook opnsense.yml` once the router's API users exist (see opnsense.md).

### 6) Post-deploy manual steps
- Create the read-only Proxmox token for `pve_exporter` and add it to the vault (observability.md, "Proxmox exporter token"). Until then the exporter uses the root password.
- The in-app settings in backend-tls.md ("One-time manual steps"): download-client hostnames, the qBittorrent download client in Radarr/Sonarr, nzb360, Plex certificate check.
- Import `pki/ca.crt` on your own devices if you want to reach backends directly over HTTPS.
- For a new repository: install the Renovate GitHub app on it. Toolchain automerge pushes straight to `main`, so `main` must not require pull requests (see operations.md, "Dependency updates").
