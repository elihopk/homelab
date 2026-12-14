# OPNsense Router

The router (10.0.2.254, VM on virt1) is configured mostly by hand in the GUI. `opnsense.yml` manages the parts that tie it into the rest of the homelab:

- **Remote syslog**: TCP/RFC5424 to Alloy on the monitor VM (port 1514). It shows up in Loki as `service_name="opnsense"`.
- **CrowdSec**: the `os-crowdsec` plugin runs the agent and the firewall bouncer on the router, against the LAPI on the proxy VM (`https://10.0.1.11:8080`, cert from the local CA; the role copies `pki/ca.crt` to the router and sets `ca_cert_path` for both). Decisions from Traefik/Authelia/CAPI get blocked at the WAN edge.
- **Local DNS**: an Unbound host override `opnsense.hopk.net -> 10.0.2.254`, so the API/GUI certificate validates on the LAN.
- **Backup access**: a LAN rule lets the backup VM reach the router API on 443. borgmatic then pulls `config.xml` into each archive (see backups.md).
- **Metrics access**: a second LAN rule lets the monitor VM reach the API, for `opnsense-exporter` (see "Metrics" below). The rules come from `opnsense_api_clients` in `roles/opnsense/defaults/main.yml`.

The router is in the inventory as group `opnsense` (user `ehopkins`). Every `hosts: all` play except the SSH pre-warm ping uses `all:!opnsense`, so apt, pki, rsyslog and sshd never touch it. Keep that exclusion on any new `all` play.

## Run order
1. `ansible-playbook homelab-services.yml --tags proxy`: publishes the HTTPS LAPI and registers the router's machine (`opnsense`) and bouncer (`opnsenseBouncer`) with the vault credentials. A fresh proxy wipes CrowdSec's database, so run this before step 2 after rebuilding the proxy.
2. `ansible-playbook opnsense.yml`: needs YubiKey touches (SSH as `ehopkins`). sudo on the router is set to "No password" for `ehopkins` (a sudo password would need the TOTP code too), so no become password is used.
3. `ansible-playbook homelab-services.yml --tags backup,monitor`

## Vault variables (group_vars/all/secrets.yml)
| Variable | What |
|---|---|
| `opnsense_api_key` / `opnsense_api_secret` | API key of the `ansible` user (see below) |
| `opnsense_backup_api_key` / `opnsense_backup_api_secret` | API key of the `backup-api` user (scrambled password, no shell, only *Diagnostics: Configuration History*, the privilege that covers `api/core/backup/*`) |
| `crowdsec_opnsense_machine_password` | random string (e.g. `openssl rand -hex 32`) |
| `crowdsec_opnsense_bouncer_key` | random string (e.g. `openssl rand -hex 32`) |
| `opnsense_exporter_api_key` / `opnsense_exporter_api_secret` | API key of the `exporter` user (see "Metrics") |

## API user
The API calls run as a dedicated `ansible` user, not an admin. It has a scrambled password, no login shell, no group, and only these privileges:

- Firewall: Rules
- Services: Unbound DNS: Edit Host and Domain Override
- Services: Unbound DNS: General
- System: Settings: Logging
- CrowdSec (`page-user-crowdsec`, covers `api/crowdsec/*`)

`os-crowdsec` is installed by hand (System > Firmware > Plugins), so `ansible` has no Firmware privilege. If the plugin or the CrowdSec privilege is missing, the role stops with a message saying so.

The SSH/sudo step (CrowdSec credential files) still runs as `ehopkins`.

## Metrics
`opnsense-exporter` (AthennaMind) runs in the monitor compose stack and reads the API as the
`exporter` user: scrambled password, no shell, no group. Prometheus scrapes it as job
`opnsense`; Grafana dashboard 21113 fits it. Alerts (`alerting/opnsense.yml`) email when a
gateway is offline, losing packets or slow for 5 minutes, or when no metrics arrive for 15.

The `exporter` user's privileges, each matched to the API calls the enabled collectors make:

- Lobby: Dashboard (memory, swap, disk, uptime, temperature, pf states, mbufs)
- System: Status, System: Gateways
- Status: Services
- Diagnostics: Firewall statistics, Diagnostics: Netstat, Diagnostics: ARP Table
- Reporting: Traffic
- VPN: WireGuard: Status

System: Gateways, Status: Services and WireGuard: Status also cover changing gateways and
starting or stopping services, since OPNsense has no read-only variant of them. Collectors that
would need config-editing privileges (Unbound, Kea DHCP, cron, firmware) are turned off, along
with OpenVPN, IPsec and CARP, which aren't used.

## Restore
`config.xml` is in each borg archive under `backup/opnsense/`. Fresh install, then System > Configuration > Backups > Restore.
