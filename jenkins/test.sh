#!/bin/sh
# Tests the server and builds the website, in containers that are gone afterwards.
set -eu
cd "$(dirname "$0")/.."

NAME=cloud-cost-guard-test
clean_up() {
    docker rm -f "$NAME-db" >/dev/null 2>&1 || true
    docker network rm "$NAME" >/dev/null 2>&1 || true
    docker image rm "$NAME" "$NAME-website" >/dev/null 2>&1 || true
}
trap clean_up EXIT
clean_up

docker build --target tests -t "$NAME" backend
docker network create "$NAME" >/dev/null
# tmpfs: this database lives in memory, so it leaves nothing on the disk.
docker run -d --name "$NAME-db" --network "$NAME" --tmpfs /var/lib/postgresql/data \
    -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=test postgres:16-alpine >/dev/null
# -h: while it is setting up, the database only answers inside itself.
until docker exec "$NAME-db" pg_isready -q -h "$NAME-db" -U test; do sleep 1; done
docker run --rm --network "$NAME" -e DB_HOST="$NAME-db" -e DB_NAME=test \
    -e DB_OWNER=test -e DB_OWNER_PASSWORD=test -e DB_USER=test_app -e DB_PASSWORD=test_app \
    -e FRONTEND_ORIGIN=http://localhost:5173 "$NAME"

docker build -t "$NAME-website" frontend
docker run --rm "$NAME-website" npm run build
