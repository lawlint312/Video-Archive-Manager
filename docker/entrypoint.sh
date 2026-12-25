#!/bin/sh
# Start VAM as PUID:PGID rather than root.
#
# Every file VAM writes into the media folders — an archived video, a
# converted copy, person_info.json — belongs to whoever the process runs as.
# As root they would be root's on the NAS and the owner could not delete
# them from their own account. 1000:1000 is the usual first user on Linux
# and on most NAS systems; set PUID/PGID to `id -u` / `id -g` of the account
# that owns the media.
set -e

PUID="${PUID:-1000}"
PGID="${PGID:-1000}"
umask "${UMASK:-022}"

mkdir -p "$VAM_DATA_DIR" "$VAM_CACHE_DIR" "$HOME"

if [ "$(id -u)" = "0" ] && [ "$PUID" != "0" ]; then
  # Only VAM's own folders are handed over, never the media: those are the
  # owner's, and a recursive chown over a NAS would take hours and change
  # files that are not VAM's. Only when the top is someone else's, so a
  # normal restart does not walk the whole thumbnail cache.
  for d in "$VAM_DATA_DIR" "$VAM_CACHE_DIR"; do
    if [ "$(stat -c %u:%g "$d")" != "$PUID:$PGID" ]; then
      echo "vam: giving $d to $PUID:$PGID"
      chown -R "$PUID:$PGID" "$d"
    fi
  done
  exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups -- "$@"
fi

exec "$@"
