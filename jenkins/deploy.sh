#!/bin/sh
# Puts one version live, and brings the old one back if the new one does not work.
#   deploy.sh VERSION
# Needs IMAGE, SERVER_URL and RENDER_DEPLOY_HOOK.
set -eu
new=$1
tries=${TRIES:-60} # 15 seconds each, so 15 minutes

live_version() {
    # The free server may be asleep, and then its first answer takes about a minute.
    curl -fsS --max-time 90 "$SERVER_URL/healthz" | sed -n 's/.*"version":"\([^"]*\)".*/\1/p'
}

put_live() {
    image=$(printf '%s:%s' "$IMAGE" "$1" | sed 's|/|%2F|g; s|:|%3A|g')
    curl -fsS --max-time 60 -o /dev/null -X POST "$RENDER_DEPLOY_HOOK&imgURL=$image" || return 1
    i=0
    while [ "$i" -lt "$tries" ]; do
        # readyz also checks the database.
        if [ "$(live_version 2>/dev/null)" = "$1" ] &&
            curl -fsS --max-time 60 -o /dev/null "$SERVER_URL/readyz"; then
            return 0
        fi
        i=$((i + 1))
        sleep "${WAIT:-15}"
    done
    return 1
}

old=$(live_version || true)
echo "Live now: ${old:-nothing}. Putting $new live."
if put_live "$new"; then
    echo "$new is live."
    exit 0
fi

echo "$new does not work."
if [ -z "$old" ] || [ "$old" = "$new" ]; then
    echo "There is no older version to go back to."
elif put_live "$old"; then
    echo "$old is live again."
else
    echo "$old did not come back either. Look at the service on render.com."
fi
exit 1
