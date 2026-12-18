#!/usr/bin/env bash
# Dedicated Ubuntu 24.04 host, from an extracted release directory.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $EUID -eq 0 ]] || { echo "sudo orqali bajaring" >&2; exit 1; }
source /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]] || { echo "Ubuntu 24.04 kerak" >&2; exit 1; }
domain=${1:-}
[[ ${#domain} -le 128 && $domain =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]] || {
  echo "Domen nomi kerak" >&2; exit 1;
}
dest=/opt/pqc13
cfg=$dest/server/phase13
install -d -m 0700 "$dest"
exec 9>"$dest/setup.lock"
flock -n 9 || { echo "O‘rnatish davom etmoqda" >&2; exit 1; }
if [[ -f "$cfg/.env" ]]; then
  grep -Fxq "DOMAIN=$domain" "$cfg/.env" || { echo "Eski domen bilan mos kelmadi" >&2; exit 1; }
  bash "$cfg/backup.sh"
elif [[ -e "$cfg/compose.yaml" ]] || (command -v docker >/dev/null && docker volume inspect pqc13_database >/dev/null 2>&1); then
  echo "Oldingi server topildi. Asl .env faylini tiklang." >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2 python3
fi
systemctl enable --now docker
if [[ ! -f "$cfg/.env" ]] && docker volume inspect pqc13_database >/dev/null 2>&1; then
  echo "Eski baza bor. Asl .env kerak." >&2; exit 1
fi
install -d -m 0755 "$cfg" "$dest/mobile/android-lan"
install -m 0644 mobile/android-lan/pqc_{net,lan}.py "$dest/mobile/android-lan/"
install -m 0644 server/phase13/{Caddyfile,Dockerfile,Dockerfile.dockerignore,compose.yaml,relay.py,README-UZ.md} "$cfg/"
install -m 0755 server/phase13/{deploy.sh,backup.sh,init.sh} "$cfg/"
bash "$cfg/deploy.sh" "$domain"
cat > /etc/systemd/system/pqc13-backup.service <<'UNIT'
[Unit]
Description=PQC local database snapshot
After=docker.service
[Service]
Type=oneshot
UMask=0077
ExecStart=/bin/bash /opt/pqc13/server/phase13/backup.sh
UNIT
cat > /etc/systemd/system/pqc13-backup.timer <<'UNIT'
[Unit]
Description=PQC daily snapshot
[Timer]
OnCalendar=*-*-* 03:30:00
Persistent=true
RandomizedDelaySec=600
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now pqc13-backup.timer
