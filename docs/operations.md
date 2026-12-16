# Operations — Day to Day Management

Common commands and routines for running the homelab.

---

## Playbooks

### Reconfigure Services (no OS updates)
```bash
ansible-playbook homelab-services.yml
```

### Update OS Packages + Services
```bash
ansible-playbook update-services.yml
```

#### With no reboot
```bash
ansible-playbook update-services.yml -e reboot=false
```

`update-services.yml` upgrades every apt package on all hosts except the router first (a docker-ce upgrade restarts the daemon, and the compose plays bring the stacks back), then runs the service plays with `compose_pull=always` so every image is re-pulled, then reboots the hypervisors one at a time, virt2 first and virt1 (the router's host) last.

### Re-run the Bootstrap
```bash
ansible-playbook deploy-homelab.yml
```
Safe on a running environment: existing VMs are not re-cloned and keep their cloud-init settings and SSH host keys. `-e deploy_reconfigure_existing_vms=true` re-applies cloud-init, iGPU and CPU settings to existing VMs, which regenerates their host keys on the next boot.

### Router
```bash
ansible-playbook opnsense.yml
```
See opnsense.md for the run order and the API users.

---

## Targeting Hosts/Groups
```bash
ansible-playbook homelab-services.yml --limit monitor
ansible-playbook homelab-services.yml --tags proxy
```

The service plays live once in `services.yml`, which `deploy-homelab.yml`, `homelab-services.yml` and `update-services.yml` all import. Each service play is tagged with its service name (`media`, `proxy`, `db`, `vaultwarden`, `backup`, `owncloud`, `budget`, `resume`, `search`, `monitor`) plus `exporters`, `rsyslog`, `updates`, `backup_keys`, `firewall` and `ssh`. `update-services.yml` adds `packages` and `reboot`, and the Proxmox plays in `deploy-homelab.yml` are tagged `deploy`. The SSH pre-warm and CA distribution (`prelude.yml`, imported by `homelab-services.yml` and `update-services.yml`) and the compose start play are tagged `always`, so they run with any `--tags`.

Order inside `services.yml`: hypervisor exporters, `db` (its clients verify its TLS cert, so it goes first), the service roles, rsyslog, unattended upgrades + mail relay, backup keys, compose up, firewall, SSH hardening.

---

## Service Restarts
Runs no longer remove every container. Compose recreates containers whose compose definition changed, and a changed config file or certificate notifies the `Restart compose stack` handler (roles/docker), which recreates that host's stack once at the end of its play. Hosts with nothing changed keep running.

---

## Automatic Security Updates
`unattended-upgrades` installs Debian security updates daily on every VM and both hypervisors (not the router). VMs reboot at 12:00 UTC (7 AM Eastern, 8 AM in summer) when an update needs it, after the 4 AM backup; Grafana mutes notifications from 12:00 to 12:30 UTC. Every VM, media1 included, is cloned from a UEFI template. The hypervisors never reboot on their own; `update-services.yml` reboots them one at a time. Failures are mailed to the owner through the maddy relay (VMs) or Proxmox's own postfix (hypervisors). Other repos (Docker, Proxmox) are still updated by `update-services.yml`.

---

## Host Firewall
`roles/firewall` (tag `firewall`) runs on every host except the router. Inbound LAN
connections to a host are dropped unless they come from an inventory host, the desktop
(10.0.2.1), the phone (10.0.2.2), the router (10.0.1.254 / 10.0.2.254) or WireGuard
(10.0.4.0/24). The proxy also accepts 80/443 from anywhere (`firewall_public_tcp_ports` in
`hosts`). Outbound traffic, replies, Docker's bridges and traffic bridged to VMs are untouched.
Change the lists in `roles/firewall/defaults/main.yml`, or per host in `hosts`.

The rules live in their own nftables table (`inet homelab_fw`, file
`/etc/nftables.d/homelab-fw.nft`) and load at boot from `homelab-firewall.service`. Debian's
`nftables.service` stays disabled: its config flushes every table, including Docker's.

Each change is loaded with a rollback timer: Ansible opens a fresh TCP connection to port 22
from the control node, and if that fails the new table is removed (immediately, or by the
timer after 3 minutes if Ansible lost the host), the previous rules file is restored and the
play fails.

### If you get locked out
- **A VM:** open its console in the Proxmox UI (https://virt.hopk.net or https://10.0.1.1:8006)
  and log in as root, then run `nft delete table inet homelab_fw` (takes effect at once) and
  `systemctl disable homelab-firewall` (keeps it off after a reboot).
- **A hypervisor:** use its physical console (or the other node's shell, Datacenter > node >
  Shell) and run the same two commands.
- **See what is being dropped:** `nft list chain inet homelab_fw prerouting` (the drop counter),
  or temporarily add `log prefix "homelab_fw drop " ` before `counter drop` and watch
  `journalctl -k`.

---

## Backups
- Check schedule: `systemctl status borgmatic.timer`
- Failed runs email the owner (borgmatic `after: error` hook). Repository checks run every 2 weeks and archive checks monthly.
- Review recent logs on the backup host
- Perform periodic restore tests

---

## Adding a New Service Role
1. Add the host to `hosts` with `ansible_host`, `ansible_user`, `config_dest`, `proxmox_host`, `vmid`, CPU/RAM/disk, and to the `vms` group (and `docker` if it runs containers). Add a per-host `ansible_password` dict to the vault. `deploy-homelab.yml` clones, sizes and starts it, with autostart and the guest agent on.
2. Create `roles/<service>` with `meta/main.yml` dependencies (usually `vm` and `docker`). Notify `Restart compose stack` from config tasks so changes restart the stack.
3. If Traefik fronts it: add the host to `pki_cert_hosts` (and any names to `pki_extra_sans`) in `roles/pki/defaults/main.yml`, serve HTTPS with `include_role: pki, tasks_from: install` (natively or with an nginx `tls-sidecar`), and add the router/service to `roles/proxy/templates/traefik/dyn.toml.j2` plus an Authelia rule.
4. Add a play for the role to `services.yml` with a tag; all playbooks pick it up. Add it to the borgmatic pull in `roles/backup/templates/config.yaml.j2` if it has state.
5. Run `ansible-playbook deploy-homelab.yml` once for the VM, then iterate with `homelab-services.yml --tags <service> --limit <host>`.

---

## Secrets Rotation
Edit vaulted secrets safely:
```bash
ansible-vault edit group_vars/all/secrets.yml
```
Re‑run the affected plays.

---

## Torrents (qBittorrent + gluetun)

qBittorrent on media1 has no network of its own: it runs inside the `gluetun` container's
network namespace (TorGuard WireGuard, `VPN_SERVICE_PROVIDER=custom`). If the tunnel drops,
gluetun's firewall blocks all traffic except replies to the LAN, and qBittorrent is also bound
to `tun0`. The web UI (VueTorrent) is `https://qbittorrent.hopk.net` (Authelia) or
`https://media1:8080` on the LAN. Through `qbittorrent.hopk.net` Authelia (2FA) is the only
login: qBittorrent skips its own for the proxy's IP (`WebUI\AuthSubnetWhitelist`, with
reverse-proxy support off so it sees that IP). Direct :8080 and the *arr apps use the password.

- **Web UI password**: the vault holds qBittorrent's hash, not the password. Generate a random
  password and its hash in one go, then paste the second line into the vault and the password
  into Radarr/Sonarr/Prowlarr (and your password manager):
  `python3 -c 'import base64,hashlib,os,secrets; p=secrets.token_urlsafe(24); s=os.urandom(16); h=hashlib.pbkdf2_hmac("sha512",p.encode(),s,100000); print("password:", p); print("qbittorrent_webui_password_pbkdf2: \"@ByteArray(%s:%s)\"" % (base64.b64encode(s).decode(), base64.b64encode(h).decode()))'`
- **Check the VPN**: `docker exec gluetun wget -qO- https://ipinfo.io/ip` should show a
  TorGuard IP, and `docker logs gluetun` should end with a healthy tunnel. TorGuard's
  "Check my torrent IP" magnet link shows the address peers see.
- **Change server / rotate keys**: generate a WireGuard config in the TorGuard member area,
  then update `vpn_wireguard_address`, `vpn_wireguard_endpoint`, `vpn_wireguard_public_key`
  (config_vars.yml) and `vpn_wireguard_private_key` (vault), and re-run `--tags media`.
- **Port forwarding**: gluetun can't request a port from TorGuard automatically. If TorGuard
  assigns one to the VPN IP, set `media_vpn_forwarded_port` (media role defaults or host vars); it
  opens the port in gluetun and sets qBittorrent's listening port.
- **Leech only / cleanup**: qBittorrent stops a torrent as soon as it completes (ratio and
  seeding time limits are 0: `media_qbittorrent_max_ratio`, `media_qbittorrent_max_seeding_minutes`).
  A private tracker with seeding rules needs its seed ratio/time set on the Prowlarr indexer,
  which overrides these per torrent. Radarr/Sonarr then remove it
  ("Remove Completed" on the download client). The library copy is a hardlink, so it stays.
- `qBittorrent.conf` and `categories.json` are templated: settings changed in the UI are
  reverted on the next run. Change the role defaults instead.

## Outbound Mail
Everything mails through maddy on the proxy (`smtp.hopk.net:587`, STARTTLS with the Let's Encrypt wildcard cert, login `relay@hopk.net` / vault `smtp_relay_password`). maddy relays to Resend (`smtp.resend.com:587` with STARTTLS, user `resend`, vault `resend_api_key`). Senders: msmtp on every VM (cron, apt, unattended-upgrades, borgmatic failure mail), Watchtower, Authelia, Grafana and Reactive Resume. The hypervisors use Proxmox's own postfix instead.

---

## Dependency Updates
- **Images**: Watchtower (every docker host, monitor included) pulls new images within each tag every 24 hours and emails what it updated. `update-services.yml` also re-pulls everything.
- **Renovate** (`renovate.json`) runs before 6 AM on Sundays (America/New_York) and only offers releases at least 3 days old. It opens a PR for each new image major and the Traefik CrowdSec plugin. pip tools, Galaxy collections and the CI Python version form one "ansible toolchain" branch, and GitHub Actions another; their non-major updates merge themselves to `main` once Lint passes, with no PR. ansible-core minors and every major stay manual PRs. Branch automerge needs `main` to accept direct pushes from Renovate; if `main` ever requires PRs, switch to `automergeType: pr`.

---

## Tooling
- `direnv allow` once in the repo: `.envrc` puts the repo venv on your PATH whenever you `cd` in.
- `pre-commit install` once: yamllint and ansible-lint run on every commit, using the venv's pinned versions. `pre-commit run --all-files` lints everything.
- GitHub Actions runs the same lint on every push (`.github/workflows/lint.yml`) with a placeholder secrets file.
