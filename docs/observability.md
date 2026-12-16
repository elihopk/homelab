# Observability

Unified metrics and logs across hypervisors and service hosts, deployed by Ansible.

---

## Data flow

```mermaid
flowchart LR
  subgraph monitor["monitor VM"]
    prom["Prometheus"]
    loki["Loki"]
    gw["loki-gateway<br/>nginx :3100, HTTPS + basic auth"]
    alloyM["Alloy<br/>syslog :1514, own Docker logs"]
    pve["pve_exporter :9221"]
    graf["Grafana :3000 (HTTPS)"]
    gw --> loki
    alloyM --> loki
    graf --> prom
    graf --> loki
    prom --> pve
  end
  dockerHosts["Docker hosts<br/>Alloy (Docker + system logs)"] -->|"HTTPS push"| gw
  nonDocker["virt1, virt2, db1, backup<br/>rsyslog"] -->|"TCP syslog RFC5424"| alloyM
  opn["OPNsense"] -->|"TCP syslog RFC5424"| alloyM
  prom -->|scrape| exporters["node_exporter :9100 (all hosts)<br/>cAdvisor :8085 (docker hosts)<br/>smartctl_exporter :9633 (hypervisors)<br/>postgres_exporter :9187 (db1)"]
  prom -->|scrape| apps["Traefik :8082, CrowdSec :6060,<br/>Authelia :9959, SearXNG /metrics,<br/>Grafana, Loki"]
  pve -->|"Proxmox API (CA-verified)"| proxmox["virt1 / virt2"]
```

## Metrics
- **Every host except the router**: node_exporter. **Hypervisors**: smartctl_exporter (SMART/device telemetry).
- **Docker hosts**: cAdvisor (bare metal, port 8085) for container metrics.
- **db1**: postgres_exporter, logging in over the Unix socket as a password-less `pg_monitor` role.
- **Proxmox**: `pve_exporter` on monitor queries the cluster API (jobs `proxmox-nodes` and `proxmox-cluster`).
- **Apps**: Traefik, CrowdSec, Authelia, Grafana, Loki and SearXNG (HTTPS, basic auth with `searxng_metrics_password`).
- **Prometheus** keeps 30 days or 10 GB, whichever comes first.

## Logs
- **Docker hosts** run Alloy in their `alloy` stack and push container and system logs to the Loki gateway over HTTPS.
- **Non-Docker hosts** (virt1, virt2, db1, backup) forward syslog with rsyslog (`templates/rsyslog.conf.j2`) to Alloy on the monitor VM, TCP port 1514.
- **OPNsense** sends syslog (TCP/RFC5424) to the same Alloy listener, labelled `service_name="opnsense"` (see opnsense.md). Its metrics (gateways, interfaces, firewall, services, WireGuard) come from `opnsense-exporter` on the monitor VM, Prometheus job `opnsense`.
- **Loki** stores the logs; Grafana presents them.

## Alerting and mail
- Grafana alert rules are provisioned from `roles/monitor/templates/grafana/provisioning/alerting/` (currently: a SearXNG engine that keeps failing, checked hourly, fires after 2 hours).
- Grafana sends mail through the maddy relay (`smtp.hopk.net:587`).

## Network exposure
- **Prometheus** is published on `127.0.0.1:9090` only and runs without `--web.enable-lifecycle`, so nothing on the LAN can query it or shut it down. Grafana reaches it as `http://prometheus:9090`. For the UI: `ssh -L 9090:localhost:9090 mon@10.0.1.25`, then open `http://localhost:9090`.
- **Loki** is not published. Other hosts push through `loki-gateway` (nginx) on `:3100`: HTTPS with a cert from the local CA, basic auth (user `alloy`, vault var `loki_push_password`), and only `/loki/api/v1/push` and `/ready` are allowed. Grafana and the monitor's own Alloy use `http://loki:3100` on the compose network.
- Grafana's Prometheus and Loki datasources are managed in the UI and must use the internal names `http://prometheus:9090` and `http://loki:3100` (the old `10.0.1.25:9090` / `:3100` addresses no longer work). The provisioned alert rule needs the Prometheus datasource's UID in `monitor_grafana_prometheus_uid` (`roles/monitor/defaults/main.yml`); find it in the URL of the datasource's edit page (`/connections/datasources/edit/<uid>`).

---

## Deployment
- `monitor` role: Grafana, Prometheus, Loki, loki-gateway, Alloy, pve_exporter, Redis (Grafana remote cache) and Watchtower in one compose project; Grafana alerts are provisioned (datasources are managed in the UI).
- `vm` and `docker` roles install node_exporter and cAdvisor; the `exporters` play in `services.yml` installs node_exporter and smartctl_exporter on the hypervisors; `db` installs postgres_exporter.
- The `rsyslog` play in `services.yml` applies `templates/rsyslog.conf.j2` to every non-Docker host except the router.

### Proxmox exporter token
`pve_exporter` on the monitor VM reads the Proxmox API with a read-only token. If the vault has no token, it falls back to `root@pam` and the root password. Proxmox shows a token secret only once, when it is created, so Ansible can't put it in the vault for you. Create it by hand once per cluster, in a root shell on virt1:

```
pveum user add pve-exporter@pve --comment "Prometheus pve_exporter"
pveum acl modify / --users pve-exporter@pve --roles PVEAuditor
pveum user token add pve-exporter@pve monitoring --privsep 0
```

Then add these to `group_vars/all/secrets.yml` and run `ansible-playbook homelab-services.yml --tags monitor`:

| Variable | Value |
|---|---|
| `pve_exporter_user` | `pve-exporter@pve` |
| `pve_exporter_token_name` | `monitoring` |
| `pve_exporter_token_value` | the `value` printed by the last command |

`--privsep 0` makes the token inherit the user's read-only `PVEAuditor` role. The user has no password, so it can't log in to the GUI. To rotate, run `pveum user token remove pve-exporter@pve monitoring`, then add the token again.

---

## Maintenance
- Monitor retention/storage for both metrics and logs.
- Validate scrape/forwarding targets after host changes.

## Grafana API access

`https://monitor.hopk.net/api/` bypasses Authelia (rule in the proxy role's Authelia config) so scripts can use Grafana service account tokens from anywhere. The UI, `/login` and the OIDC callback stay behind Authelia two-factor. Grafana still checks every API call: basic auth is off in `grafana.ini`, so only tokens and a logged-in session work, and tokens can live at most 90 days (`token_expiration_day_limit`). CrowdSec still sees unauthenticated `/api` traffic (401s count toward brute force).

To make a token: Administration > Users and access > Service accounts > Add service account, role Viewer (Editor only if the token should change dashboards), then Add service account token with an expiry. Use it as `Authorization: Bearer <token>`.
