#!/bin/sh
# Saves the database and the uploaded resumes. Run it every night on the server, for example with `crontab -e`:
#   15 2 * * *  /opt/recruito/infra/production/backup.sh >> /var/log/recruito-backup.log 2>&1
#
#   backup.sh [folder] [days to keep]        standard: /var/backups/recruito, 14 days
#
# The files hold personal data. Copy them to a second, private place: a backup on the same server is lost with it.
set -eu
umask 077
cd "$(dirname "$0")"
folder=${1:-/var/backups/recruito}
days=${2:-14}
mkdir -p "$folder"
name="$folder/recruito-$(date +%Y-%m-%d-%H%M)"
trap 'rm -f "$name".*.part' EXIT

docker compose exec -T db pg_dump -U recruito -d recruito -Fc > "$name.dump.part"
docker compose exec -T db pg_restore --list < "$name.dump.part" > /dev/null      # Readable, or stop here.
mv "$name.dump.part" "$name.dump"
docker compose exec -T api tar -C /srv/app/uploads -czf - . > "$name.resumes.part"
gzip -t "$name.resumes.part"
mv "$name.resumes.part" "$name.resumes.tar.gz"

find "$folder" -maxdepth 1 -type f -name 'recruito-*' -mtime +"$days" -delete
echo "$(date '+%F %T') saved $name ($(du -ch "$name".* | tail -1 | cut -f1))"
