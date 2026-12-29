#!/bin/bash
# Encrypted copies of the database in ./backups.
#
#   docker compose run --rm backup now              make one now
#   docker compose run --rm backup check FILE       restore it into a spare database, count what is in it, and drop that again
#   docker compose stop app && docker compose run --rm backup restore FILE && docker compose start app
set -eu -o pipefail
umask 077
export TRESEN_BACKUP_PASSWORD
[ -n "${TRESEN_BACKUP_PASSWORD:-}" ] || { echo "TRESEN_BACKUP_PASSWORD is empty."; exit 1; }
locked() { openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -pass env:TRESEN_BACKUP_PASSWORD "$@"; }

now() {
  file="/backups/tresen-$(date -u +%Y-%m-%dT%H%M%SZ).dump.enc"
  pg_dump -Fc tresen | locked -salt > "$file.part" && mv "$file.part" "$file" || { echo "Not saved."; return 1; }
  find /backups -name 'tresen-*.dump.enc*' -mtime "+${TRESEN_BACKUP_DAYS:-14}" -delete
  echo "Saved $(basename "$file"), $(wc -c < "$file") bytes"
}

into() { # database, file
  locked -d -in "/backups/$(basename "$2")" > /tmp/copy || { echo "Wrong password or damaged file. Nothing was changed."; exit 1; }
  pg_restore -l /tmp/copy > /dev/null || { echo "Damaged file. Nothing was changed."; exit 1; }
  psql -q -v ON_ERROR_STOP=1 -d postgres -c "DROP DATABASE IF EXISTS $1" -c "CREATE DATABASE $1 OWNER tresen"
  pg_restore --exit-on-error -d "$1" /tmp/copy
  rm /tmp/copy
}

case "${1:-}" in
  daily) while :; do now || echo "BACKUP FAILED"; sleep 86400; done ;;
  now) now ;;
  check)
    into tresen_check "$2"
    psql -At -F ' ' -d tresen_check -c "SELECT count(*), 'companies' FROM companies UNION ALL SELECT count(*), 'contacts' FROM contacts UNION ALL SELECT count(*), 'messages' FROM messages UNION ALL SELECT count(*), 'appointments' FROM bookings"
    psql -q -d postgres -c "DROP DATABASE tresen_check"
    echo "This backup can be restored." ;;
  restore) into tresen "$2"; echo "Restored." ;;
  *) sed -n '2,6p' "$0"; exit 1 ;;
esac
