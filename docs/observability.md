# Observability

Unified metrics and logs across hypervisors and service hosts, deployed by Ansible.

---

## Metrics
- **Hypervisors**: System metrics + device/SMART telemetry.
- **Container hosts**: Container‑level metrics via **cAdvisor**.
- **Central node**: Time‑series storage, dashboards, and alerting with **Prometheus** and **Grafana**.

## Logs
- **Non‑container hosts** forward via **rsyslog** using a templated config.
- **Container hosts** send logs using **Alloy**.
- **OPNsense router** sends syslog (TCP/RFC5424) to Alloy on the monitor VM, labelled `service_name="opnsense"` (see opnsense.md).
- **Central node** aggregates, stores, presents logs, and issues alerts with **Loki** and **Grafana**.

## Network exposure
- **Prometheus** is published on `127.0.0.1:9090` only and runs without `--web.enable-lifecycle`, so nothing on the LAN can query it or shut it down. Grafana reaches it as `http://prometheus:9090`. For the UI: `ssh -L 9090:localhost:9090 mon@10.0.1.25`, then open `http://localhost:9090`.
- **Loki** is not published. Other hosts push through `loki-gateway` (nginx) on `:3100`: HTTPS with a cert from the local CA, basic auth (user `alloy`, vault var `loki_push_password`), and only `/loki/api/v1/push` and `/ready` are allowed. Grafana and the monitor's own Alloy use `http://loki:3100` on the compose network.
- Grafana gets provisioned datasources `Prometheus (provisioned)` and `Loki (provisioned)` that use those internal names. A datasource created in the UI that points at `10.0.1.25:9090` or `:3100` stops working; edit it to use `http://prometheus:9090` or `http://loki:3100`, or switch dashboards to the provisioned ones.

---

## Deployment
- `monitor` role: central metrics/logs stack (configs + compose).
- Exporters installed on appropriate hosts (system and SMART).
- `templates/rsyslog.conf.j2` applied to forwarders.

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
