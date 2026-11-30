# deploy/  (owner: Rushil, covered by Shubhra)

Oracle Always Free ARM VM behind Caddy HTTPS (Q23, D66). Fallback: laptop plus Cloudflare Tunnel.

## The VM

- Oracle Linux 9 aarch64, `ap-mumbai-1`, `VM.Standard.A1.Flex` (2 OCPU, 12 GB). SSH user `opc`.
- `~/.ssh/config` on the laptop needs a `masterji-vm` host entry (HostName, `User opc`, your key).
- Docker CE and the compose plugin from Docker's RHEL repo; `opc` is in the `docker` group.
- firewalld allows `http` and `https`. The OCI Security List must also allow TCP 80 and 443 from `0.0.0.0/0`.
- SELinux stays `Enforcing`; bind mounts carry `:Z`.

| Path on the VM | What |
|---|---|
| `/opt/masterji/app` | The shipped tree (`git archive` of a commit) plus `.env` (mode 600) |
| `/opt/masterji/app.old` | The previous ship, for rollback |
| `/opt/masterji/data/content.sqlite` | Rushil's content DB, copied in `DELETE` journal mode, read-only for the app |
| `/opt/masterji/data/masterji.sqlite` | Engine DB (sessions, gaps, terms cache) |
| `/opt/masterji/data/masterji-*.sqlite` | Engine DB backups, last 5, taken by every ship |

## Update

```bash
deploy/ship.sh            # ships HEAD; refuses uncommitted changes
deploy/ship.sh <git-ref>  # ships another commit
```

It sends the committed tree over SSH (no GitHub credentials on the VM; `.env` and `var/` never
leave the laptop), keeps the VM's `.env`, backs up the engine DB, then runs
`docker compose -f docker-compose.yml -f deploy/compose.vm.yml up -d --build`. With no `.env` on
the VM it ships without starting.

## Keys

Copy `.env` yourself; never paste keys anywhere else (D52):

```bash
scp .env masterji-vm:/opt/masterji/app/.env && ssh masterji-vm 'chmod 600 /opt/masterji/app/.env'
```

It needs the Sarvam, Deepgram and Groq keys, `LLM_PROVIDER=groq`, and `SITE_ADDRESS` (the domain
pointing at the VM, or `<ip-with-dashes>.sslip.io`). Optional: `LLM_API_KEYS`, more Groq keys,
comma-separated; calls rotate over them.

## Check

```bash
curl -s https://$SITE_ADDRESS/api/health      # {"status":"ok","mode":"live"}
curl -sI http://$SITE_ADDRESS | head -1        # redirect to HTTPS
uv run python scripts/ws_client.py --url wss://$SITE_ADDRESS --chapter ncert:jesc105 --turns 6
```

## Logs

```bash
ssh masterji-vm 'cd /opt/masterji/app && docker compose -f docker-compose.yml -f deploy/compose.vm.yml logs -f app'
ssh masterji-vm 'cd /opt/masterji/app && docker compose -f docker-compose.yml -f deploy/compose.vm.yml logs caddy | tail -50'
```

## Content DB rebuild

When Rushil rebuilds `/srv/masterji/data/content.sqlite`, on the VM:

```bash
sqlite3 /srv/masterji/data/content.sqlite ".backup /opt/masterji/data/content.sqlite.new"
sqlite3 /opt/masterji/data/content.sqlite.new "PRAGMA journal_mode=DELETE;"
mv /opt/masterji/data/content.sqlite.new /opt/masterji/data/content.sqlite
```

No restart: the store opens a connection per read. Cached chapter terms stay valid unless unit
numbers changed; to reset them, `sqlite3 /opt/masterji/data/masterji.sqlite "DELETE FROM engine_terms;"`.

## Rollback

```bash
ssh masterji-vm 'cd /opt/masterji && rm -rf app.bad && mv app app.bad && mv app.old app && cd app && docker compose -f docker-compose.yml -f deploy/compose.vm.yml up -d --build'
```

## Fallback on demo day (VM or certificate down)

On the laptop: `docker compose up -d`, then `cloudflared tunnel --url http://localhost:3000`. That
gives an HTTPS `trycloudflare.com` URL with no account, so the browser microphone works.
