#!/usr/bin/env bash
# Usage: deploy/ship.sh [git-ref]   (default HEAD). Needs `masterji-vm` in ~/.ssh/config.
# Sends the committed tree only: no GitHub credentials on the VM, and .env and var/ never leave
# the laptop. The VM's own .env is kept across ships.
set -euo pipefail
ref="${1:-HEAD}"
git diff --quiet "$ref" -- || { echo "uncommitted changes: commit first"; exit 1; }
git archive --format=tar "$ref" | ssh masterji-vm '
  set -e
  rm -rf /opt/masterji/app.new && mkdir -p /opt/masterji/app.new
  tar -x -C /opt/masterji/app.new
  if [ -f /opt/masterji/app/.env ]; then cp -p /opt/masterji/app/.env /opt/masterji/app.new/.env; fi
  if [ -f /opt/masterji/data/masterji.sqlite ]; then
    sqlite3 /opt/masterji/data/masterji.sqlite ".backup /opt/masterji/data/masterji-$(date +%F-%H%M).sqlite"
    ls -1t /opt/masterji/data/masterji-*.sqlite | tail -n +6 | xargs -r rm -f
  fi
  rm -rf /opt/masterji/app.old
  if [ -d /opt/masterji/app ]; then mv /opt/masterji/app /opt/masterji/app.old; fi
  mv /opt/masterji/app.new /opt/masterji/app'
ssh masterji-vm 'cd /opt/masterji/app && if [ ! -f .env ]; then echo "no .env on the VM: shipped, not started (copy .env, then ship again)"; exit 0; fi; docker compose -f docker-compose.yml -f deploy/compose.vm.yml up -d --build && docker compose -f docker-compose.yml -f deploy/compose.vm.yml ps'
echo "deployed $(git rev-parse --short "$ref")"
