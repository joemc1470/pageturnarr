#!/bin/sh
set -eu

case "${PUID:-1000}" in *[!0-9]*|'') echo "PUID must be a numeric user ID" >&2; exit 1;; esac
case "${PGID:-1000}" in *[!0-9]*|'') echo "PGID must be a numeric group ID" >&2; exit 1;; esac

if [ "${PUID}" -eq 0 ] || [ "${PGID}" -eq 0 ]; then
    echo "PUID and PGID must be non-zero so Pageturnarr does not run as root" >&2
    exit 1
fi

if [ -e "/usr/share/zoneinfo/${TZ:-Etc/UTC}" ]; then
    ln -snf "/usr/share/zoneinfo/${TZ:-Etc/UTC}" /etc/localtime
    echo "${TZ:-Etc/UTC}" >/etc/timezone
else
    echo "Invalid TZ: ${TZ:-}" >&2
    exit 1
fi

if ! getent group "${PGID}" >/dev/null 2>&1; then
    groupadd --gid "${PGID}" pageturnarr
fi
group_name="$(getent group "${PGID}" | cut -d: -f1)"

if ! getent passwd "${PUID}" >/dev/null 2>&1; then
    useradd --uid "${PUID}" --gid "${PGID}" --home-dir /config --shell /usr/sbin/nologin pageturnarr
fi
user_name="$(getent passwd "${PUID}" | cut -d: -f1)"

mkdir -p /config/backups /config/settings /books/ebooks /books/audiobooks /downloads
chown -R "${PUID}:${PGID}" /config
# Own the CONFIGURED media roots (BOOKS_ROOT/AUDIOBOOKS_ROOT may point
# anywhere inside the mounts), not just the compose defaults.
mkdir -p "${BOOKS_ROOT:-/books/ebooks}" "${AUDIOBOOKS_ROOT:-/books/audiobooks}"
chown "${PUID}:${PGID}" /books /downloads "${BOOKS_ROOT:-/books/ebooks}" "${AUDIOBOOKS_ROOT:-/books/audiobooks}"

export HOME=/config USER="${user_name}" LOGNAME="${user_name}"
exec gosu "${user_name}:${group_name}" "$@"
