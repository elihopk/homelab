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

---

## Targeting Hosts/Groups
```bash
ansible-playbook homelab-services.yml --limit monitor
ansible-playbook homelab-services.yml --tags proxy
```

The service plays live once in `services.yml`, which `deploy-homelab.yml`, `homelab-services.yml` and `update-services.yml` all import. Each service play is tagged with its service name (`media`, `proxy`, `db`, `vaultwarden`, `backup`, `owncloud`, `budget`, `resume`, `search`, `monitor`) plus `exporters`, `rsyslog`, `updates`, `backup_keys`, `firewall`, `ssh`, `packages` and `reboot`. The SSH pre-warm and CA distribution (`prelude.yml`, imported by `homelab-services.yml` and `update-services.yml`) and the compose start plays always run.

---

## Service Restarts
Runs no longer remove every container. Compose recreates containers whose compose definition changed, and a changed config file or certificate notifies the `Restart compose stack` handler (roles/docker), which recreates that host's stack once at the end of its play. Hosts with nothing changed keep running.

---

## Automatic Security Updates
`unattended-upgrades` installs Debian security updates daily on every VM and both hypervisors (not the router). VMs reboot at 04:00 when an update needs it, except media1 while it is on legacy BIOS. The hypervisors never reboot on their own; `update-services.yml` reboots them one at a time. Failures are mailed to the owner through the maddy relay (VMs) or Proxmox's own postfix (hypervisors). Other repos (Docker, Proxmox) are still updated by `update-services.yml`.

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

## PostgreSQL Major Upgrade (15 -> 17)
db1 runs Debian 13 (trixie). Its PostgreSQL is 17, but the live cluster is still the 15 one
carried over from bookworm, and trixie gets no security updates for `postgresql-15`.
`db_postgres_version` in `roles/db/defaults/main.yml` names the live cluster.

1. Back up: run borgmatic (`sudo borgmatic --verbosity 1` on backup) and snapshot db1 in Proxmox.
2. Stop every app that uses Postgres (media, proxy, vaultwarden, monitor, resume, budget
   stacks: `docker compose stop` in each), so nothing writes during the upgrade.
3. On db1: `sudo apt install postgresql-17 postgresql-client-17`, then `pg_lsclusters`.
   If an empty `17 main` cluster exists (the metapackage creates one on port 5433), remove it:
   `sudo pg_dropcluster 17 main --stop`.
4. Upgrade: `sudo pg_upgradecluster 15 main`. It creates `17/main` with the data on port 5432
   and moves `15/main` to port 5433, stopped.
5. Set `db_postgres_version: 17`, then run `ansible-playbook homelab-services.yml --tags db`
   (renders the TLS, hba and tuning config into `/etc/postgresql/17/main`).
6. Start the apps again and check their logs. Once all is well:
   `sudo pg_dropcluster 15 main` and `sudo apt purge postgresql-15 postgresql-client-15`.

Rollback before step 6: `sudo pg_dropcluster 17 main --stop`, move 15 back to 5432
(`port` in `/etc/postgresql/15/main/postgresql.conf`), `sudo pg_ctlcluster 15 main start`,
and set `db_postgres_version: 15` again.

---

## Backups
- Check schedule: `systemctl status borgmatic.timer`
- Failed runs email the owner (borgmatic `after: error` hook). Repository checks run every 2 weeks and archive checks monthly.
- Review recent logs on the backup host
- Perform periodic restore tests

---

## Adding a New Service Role
1. Setup VM on desired Proxmox server. Be sure to **enable start on boot and qemu guest agent**.
2. Create `roles/<service>` (tasks/templates/handlers). Be sure to assign necessary dependencies (usually vm and docker).
3. Add/assign a host group in `hosts`.
4. Add a play for the role to `services.yml` (with a tag; variables come from `group_vars/all/`); all playbooks pick it up.
5. Test with `--limit <host>` and iterate.

---

## Secrets Rotation
Edit vaulted secrets safely:
```bash
ansible-vault edit group_vars/all/secrets.yml
```
Re‑run the affected plays.

---

## Tooling
- `direnv allow` once in the repo: `.envrc` puts the repo venv on your PATH whenever you `cd` in.
- `pre-commit install` once: yamllint and ansible-lint run on every commit, using the venv's pinned versions. `pre-commit run --all-files` lints everything.
- GitHub Actions runs the same lint on every push (`.github/workflows/lint.yml`) with a placeholder secrets file.
