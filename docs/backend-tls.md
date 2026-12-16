# Traefik -> backend TLS

Every Traefik backend on another VM is reached over HTTPS with a cert from the local CA
(`roles/pki`). Traefik verifies it through `serversTransport.rootCAs` in `traefik.toml`, so
nothing between the proxy and a service crosses the shared LAN in clear text.

| Service | Host:port | How TLS is served |
|---|---|---|
| Radarr / Sonarr / Prowlarr | media1:9898 / 9899 / 6969 | Native (`EnableSsl`, `.pfx`) |
| SABnzbd | media1:9090 | Native (`https_port`) |
| qBittorrent web (VueTorrent) | media1:8080 | Native (`WebUI\HTTPS` in `qBittorrent.conf`), published by `gluetun` |
| Tautulli | media1:8181 | Native (`enable_https`) |
| Plex | media1:32400 | Native custom cert (`.pfx`), Traefik sends SNI `plex.hopk.net` |
| Bazarr / Seerr / Cleanuparr | media1:6767 / 5055 / 11011 | nginx `tls-sidecar` (apps can't serve TLS) |
| Reactive Resume | resume:3000 | nginx `tls-sidecar` (app can't serve TLS) |
| Mealie | misc:9000 | nginx `tls-sidecar` (app can't serve TLS) |
| Vaultwarden | vaultwarden:8000 | Native (`ROCKET_TLS`) |
| oCIS | owncloud:9200 | Native (`PROXY_TLS`) |
| Collabora | owncloud:9980 | Native |
| SearXNG | search:8080 | Native (Granian `GRANIAN_SSL_*`, PKCS#8 key) |
| Grafana | monitor:3000 | Native (`protocol = https`) |
| Actual | budget:5006 | Native |
| Proxmox | virt1:8006 | Native (pveproxy) |

Plain-HTTP ports are no longer published on the hosts. Apps on media1 still reach each other
over plain HTTP on the compose network (container names), which never leaves the VM. Only
traffic that crosses the LAN has to be encrypted. qBittorrent is the exception: its one web
port is published for Traefik, so it is HTTPS on the compose network too (`qbittorrent:8080`).

## Cert files

`roles/pki` issues `<host>.crt/.key` plus, for each cert host:

- `<host>.fullchain.crt`: leaf + CA
- `<host>.pkcs8.key`: for Granian (and Rocket)
- `<host>.pfx`: for Plex and the *arr apps, encrypted with a passphrase generated once into
  `pki/pfx.pass` on the control node (gitignored, back it up with the rest of `pki/`)

Service roles copy what they need with `include_role: pki, tasks_from: install`.

## One-time manual steps after the first run

These live in the apps' databases, not in this repo:

1. **Radarr / Sonarr -> download clients and Prowlarr.** If a download client or the Prowlarr
   app link points at media1's IP (`10.0.1.21:8080`, `:9696`, ...), change it to the
   container name (`sabnzbd:8080`, `qbittorrent:8080`, `prowlarr:9696`, `radarr:7878`,
   `sonarr:8989`) so it stays on the compose network.
2. **qBittorrent download client** in Radarr, Sonarr **and Prowlarr**: host `qbittorrent`, port
   `8080`, **Use SSL** on, username `admin` + the web UI password, category `radarr` / `tv-sonarr`,
   and tick **Remove Completed** (Radarr/Sonarr) so they delete torrents once qBittorrent has
   stopped them at the seeding goal. The cert has `DNS:qbittorrent`; if the app still rejects it,
   set *Settings > General > Certificate Validation* (Show Advanced) to *Disabled for Local
   Addresses* (the hop never leaves media1).
3. **nzb360 -> qBittorrent on :8080** needs HTTPS. Either install the homelab CA on the phone or
   allow self-signed certs for that server in nzb360.
4. **Plex**: after the first start with the new prefs, check *Settings > Network* shows the
   custom certificate domain `plex.hopk.net`, and the log has no
   "couldn't install" cert error.
