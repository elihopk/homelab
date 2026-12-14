# Roles Overview

Modular Ansible roles keep configuration clear, testable, and reusable.

---

| Role        | Purpose                                                                                       |
|-------------|-----------------------------------------------------------------------------------------------|
| `vm`        | Base OS agents and essentials for new VMs.                                                    |
| `pki`       | Local CA on the control node, host certs for internal HTTPS, CA trust on all hosts.           |
| `docker`    | Container runtime install, group membership, container metrics exporter.                      |
| `proxy`     | Reverse proxy, identity/security gateway, DB init for Crowdsec to issue API key to Traefik.   |
| `db`        | Relational DB install/config; DB/user provisioning; metrics exporter.                         |
| `monitor`   | Central metrics/logs stack: configs, storage, and UI.                                         |
| `backup`    | Backup tooling, templated config, `systemd` unit/timer, key distribution.                     |
| `media`     | Content management/automation stack (hardware accel enabled).                                 |
| `owncloud` | ownCloud Infinite Scale with persistent storage, Collabora WOPI integration, and compose.        |
| `search`    | Private search/metasearch stack.                                                              |
| `vaultwarden`| Personal secrets vault stack.                                                                |
| `budget`    | Finance management stack.                                           |
| `firewall`  | nftables host firewall on every host except the router (trusted sources only, rollback-safe apply). |

Each role typically includes:
- **Meta** — Includes role info and dependency definitions
- **Tasks** — idempotent install/config steps
- **Templates** — Jinja2 configs using host/group vars
- `opnsense`: router remote syslog, CrowdSec agent + bouncer on the proxy LAPI, backup API access (run with `opnsense.yml`; see opnsense.md).
