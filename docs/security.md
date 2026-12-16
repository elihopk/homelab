# Security

Secure defaults across SSH, services, and secret handling.

---

## SSH Hardening
- Ansible logs in with a YubiKey-backed key (`private_key_file` in `ansible.cfg`); VMs get both YubiKey public keys (`ssh_public_keys`) through cloud-init, and `services.yml` keeps each VM's `authorized_keys` to exactly those plus the IP-limited backup key.
- Every host except the router gets `PasswordAuthentication no` and `PermitRootLogin prohibit-password` in `sshd_config` and in `/etc/ssh/sshd_config.d/00-hardening.conf` (also `KbdInteractiveAuthentication no`). The drop-in sorts first, so a cloud-init drop-in can't turn passwords back on. Each change is checked with `sshd -t` before `ssh` restarts.
- The router is hardened by hand (key-only `ehopkins`, no root login); see opnsense.md.

---

## Access Control
- **Edge**: the router forwards only 80/443, to Traefik. Its own CrowdSec agent and firewall bouncer drop banned IPs at the WAN, using decisions from the LAPI on the proxy (Traefik/Authelia logs, the community blocklist and the router's own logs).
- **CrowdSec in Traefik**: every app router uses the bouncer plugin (`crowdsec` middleware). Local networks and a few fixed IPs are allowlisted (`crowdsec_allowlist`), and Actual Budget's sync traffic has its own whitelist parser (`roles/proxy/files/crowdsec/`).
- **Authelia** (`chain-authelia` = https-redirect + crowdsec + Authelia forwardAuth) fronts Radarr, Sonarr, Prowlarr, Bazarr, Cleanuparr, qBittorrent, SABnzbd, Tautulli, Vaultwarden, Actual, Proxmox, Reactive Resume, SearXNG and Grafana. Default policy is `deny`; those hosts need group `admin` with two-factor. Bypasses: API paths used by apps and mobile clients (`/api` on the *arr apps, SABnzbd, Bazarr and Tautulli, Vaultwarden's client endpoints), `/ehopkins` on Resume, and Resume and SearXNG from `10.0.0.0/8`.
- **Authelia OIDC**: apps that do their own login use Authelia as an OpenID Connect provider instead of forwardAuth (clients in `proxy_authelia_oidc_clients`, `roles/proxy/defaults/main.yml`; two-factor policy). Mealie: forwardAuth (`admin` or `mealie` group, two-factor) in front since Dec 15, then OIDC with the same session; public sign-up and password login off, accounts created on first OIDC login only for Authelia users in `admin` (Mealie admins) or `mealie`.
  - Grafana, Radarr (7+), Cleanuparr (set up in its UI; password login kept as fallback, Exclusive Mode off), Actual Budget, Reactive Resume and Proxmox (realm `authelia`, `roles/proxmox_sso`) also log in through Authelia OIDC but keep forwardAuth in front, so one Authelia session covers both. Break-glass logins: Grafana `/login?disableAutoLogin`, Proxmox `root@pam`. Radarr only admits the Authelia user whose verified email is `owner_email`.
  - ownCloud (oCIS) uses Authelia instead of its built-in IdP (`OCIS_EXCLUDE_RUN_SERVICES=idp`), still with no forwardAuth (Collabora/WOPI and share links need direct access). Its web client is a public client; Authelia issues it JWT access tokens with `aud: ocis`, and oCIS rejects tokens issued to other clients (`PROXY_OIDC_ACCESS_TOKEN_VERIFY_AUD`). Users are matched by Authelia username = oCIS username, with no auto-provisioning. Desktop/mobile clients are not registered.
  - Not on OIDC: Sonarr (only in the v5 beta), Seerr (preview until 3.6), Vaultwarden (SSO wouldn't replace the master password); Prowlarr, Bazarr, SABnzbd, qBittorrent, Tautulli, SearXNG, Plex, Collabora and OPNsense have no OIDC login. The JWKS signing key is generated on the control node in the gitignored `pki/` dir.
- **No SSO**: Plex, Seerr (`request.hopk.net`), oCIS (`oc.hopk.net`) and Collabora (`office.hopk.net`) have their own logins and sit behind CrowdSec only.

---

## Host Keys & TLS
- Ansible checks SSH host keys (`host_key_checking = True`, `StrictHostKeyChecking=accept-new`): a new host is trusted on first contact, a *changed* key fails the run.
- `deploy-homelab.yml` forgets the controller's known_hosts entries for VM IPs before the VMs first come up. After rebuilding a host by other means, run `ssh-keygen -R <ip>`.
- borgmatic uses `/etc/borgmatic/known_hosts`, pre-filled by the `backup` role with each VM's real ed25519 host key. The storage box key is accepted on first use.
- Internal HTTPS uses a local CA (`roles/pki`). The CA and every issued key live in `pki/` on the control node: **gitignored, back it up**. Set `pki_ca_passphrase` in `group_vars/all/secrets.yml` to encrypt the CA key.
- The CA is trusted on every host. Proxmox (pveproxy), Actual and Collabora serve CA-signed certs with IP SANs; Traefik, pve_exporter and the Proxmox API calls verify them.
- To trust the CA on your own devices, import `pki/ca.crt`.
- The CrowdSec LAPI (proxy VM, `:8080`) serves HTTPS with a CA-signed cert (SANs: proxy IP, `crowdsec`, `localhost`). The Traefik bouncer, the in-container agent and the OPNsense agent/bouncer all verify it.
- The Loki push gateway on the monitor VM serves HTTPS with a CA-signed cert; Alloy on every Docker host verifies it.

---

## Secrets
- `group_vars/all/secrets.yml` (Ansible Vault), `.ansible_vault_pass.txt`, `roles/backup/files/id_rsa` and `pki/` are gitignored and never leave the control node. bootstrap.md lists the vault variables the roles use.
- CI lints with an empty placeholder `secrets.yml` and a dummy vault password.
- Rendered files that hold secrets are `0600`/`0640` and owned by the user the service runs as (see below). The `.pfx` passphrase is generated once into `pki/pfx.pass`, not the vault.
  ```bash
  ansible-vault edit group_vars/all/secrets.yml
  ```

---

## Keys
- The backup VM's key is added to every VM's `authorized_keys` with `from="<backup IP>"`, because borgmatic uses it for `sudo rsync`. The same public key is registered on the Hetzner Storage Box.
- Rotate keys periodically; remove stale entries from `authorized_keys`.

---

## Network & Services
- Explicit allowlists for sensitive services.
- Not reachable unauthenticated from the LAN: Prometheus (localhost only, no lifecycle API), Loki (behind the auth gateway), Bazarr (form login, vault vars `bazarr_password` and optional `bazarr_username`, default `admin`).
- Config files with secrets are `0640`/`0600` and owned by the user the container runs as (media apps: 1000:994, SearXNG: 977:977, Grafana: 472:472).

## Container images
- Images use the publisher's major (or minor) tag where one exists, e.g. `traefik:v3`, `authelia/authelia:4`, `prom/prometheus:v3`. Watchtower pulls patch releases within that tag, and Renovate (`renovate.json`) opens a PR when a new major ships.
- Images whose publisher has no major tag (linuxserver apps, Plex, SearXNG, CrowdSec, Alloy, Grafana, Vaultwarden, Actual, Collabora, alpine/openssl) use `:latest`. Renovate can't track `:latest`, so Watchtower alone keeps these current.
- nginx sidecars/gateways use `nginx:1-alpine` (the 1.x mainline line), not `stable-alpine`. maddy (`0.9`) publishes no major tag, so it sits on its newest minor tag; Renovate PRs the next one.
- Watchtower runs on every docker host, including monitor (its own service in the monitor compose), and emails each update via the maddy relay.
- Traefik/Authelia logs on the proxy are rotated by the host's logrotate (`/etc/logrotate.d/homelab-proxy`), not a third-party container.
- Postgres (db1) serves TLS with a local-CA cert, and `pg_hba.conf` only accepts LAN clients over TLS (`hostssl`). Every client verifies the cert against the CA (`verify-full`): the *arr apps through connection strings, Bazarr/Vaultwarden/Resume/Mealie/borgmatic through libpq/URL settings, Seerr via `DB_SSL_*`, Grafana, Authelia and CrowdSec in their configs. A desktop client on 10.0.2.1 needs `sslmode=require` or better.
- Host firewall (nftables, `roles/firewall`) on every host except the router: inbound LAN connections only from inventory hosts, the desktop and phone, the router and WireGuard; the proxy also takes 80/443 from anywhere. It covers Docker-published ports too (filtered before Docker's DNAT). The flat network means a LAN device could still spoof a trusted IP, so this narrows exposure rather than replacing VLANs.
- Least‑privilege service users and systemd unit overrides/capabilities where required.
