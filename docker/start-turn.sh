#!/bin/sh
set -eu
: "${TURN_USERNAME:?}" "${TURN_PASSWORD:?}"
exec turnserver -c /etc/coturn/turnserver.conf --user "$TURN_USERNAME:$TURN_PASSWORD"
