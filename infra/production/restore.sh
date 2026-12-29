#!/bin/sh
# Puts a backup back. EVERYTHING in the present database and resume folder is replaced, so it asks first.
#
#   restore.sh /var/backups/recruito/recruito-2027-01-05-0215
set -eu
cd "$(dirname "$0")"
name=${1:?Give the backup name without its ending, for example /var/backups/recruito/recruito-2027-01-05-0215}
test -s "$name.dump" && test -s "$name.resumes.tar.gz" || { echo "Both files of this backup are needed."; exit 1; }
printf 'Replace the present database and resumes with %s? Type yes: ' "$name"
read -r answer
[ "$answer" = yes ] || { echo "Nothing was changed."; exit 1; }

docker compose up -d --wait db
docker compose stop web api worker
docker compose exec -T db dropdb -U recruito --if-exists --force --maintenance-db postgres recruito
docker compose exec -T db createdb -U recruito --maintenance-db postgres recruito
docker compose exec -T db pg_restore -U recruito -d recruito --no-owner --exit-on-error < "$name.dump"
docker compose run --rm -T --no-deps --entrypoint sh api -c 'find /srv/app/uploads -mindepth 1 -delete; tar -C /srv/app/uploads -xzf -' < "$name.resumes.tar.gz"
docker compose up -d --wait
echo "Restored $name"
