#!/bin/sh
# Prepares the secrets of the live site, once, on your laptop:
#
#   ./go-live.sh https://OUR-SITE.netlify.app
#
# It makes the keys and the passwords that we choose ourselves, and leaves an empty place for each
# value that comes from another website. None of the files it writes with a secret in it is committed.
set -eu
cd "$(dirname "$0")"

site=$(printf '%s' "${1:-}" | sed 's|/*$||')
if ! printf '%s' "$site" | grep -qE '^https://[a-z0-9-]+\.netlify\.app$'; then
    echo "Give the address of the site, for example: ./go-live.sh https://my-site.netlify.app"
    exit 1
fi
# New keys would break the connection of every user, so nothing is ever replaced.
for file in render.env jenkins/secrets.properties .env.aws cleanup.key frontend/public/aws; do
    if [ -e "$file" ]; then
        echo "$file is already there. Nothing was changed."
        exit 1
    fi
done
umask 077 # only you can read the files below

random() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }

echo "Preparing. This takes a minute the first time."
docker build -q -t cloud-cost-guard-backend backend >/dev/null
mkdir -p frontend/public
keys=$(docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/frontend/public:/public" \
    -e DB_USER=unused -e DB_PASSWORD=unused -e DB_NAME=unused -e EMAIL_FROM=unused \
    -e FRONTEND_ORIGIN="$site" -e AWS_ISSUER="$site/aws" \
    cloud-cost-guard-backend python -m app.aws.new_keys "$site/aws" /public/aws)
chmod -R a+rX frontend/public/aws # these are public
scan_key=$(echo "$keys" | sed -n 's/^SCAN_KEY=//p')
db_password=$(random)

cat > render.env <<END
DB_HOST=
DB_NAME=neondb
DB_USER=ccg_app
DB_PASSWORD=$db_password
PGSSLMODE=verify-full
PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt
FRONTEND_ORIGIN=$site
NETLIFY_PROXY_SECRET=$(random)
AWS_ISSUER=$site/aws
SCAN_KEY=$scan_key
EMAIL_FROM=
GMAIL_CLIENT_ID=
GMAIL_CLIENT_SECRET=
GMAIL_REFRESH_TOKEN=
OTEL_EXPORTER_OTLP_ENDPOINT=
OTEL_EXPORTER_OTLP_HEADERS=
END

sed -e "s|^JENKINS_PASSWORD=.*|JENKINS_PASSWORD=$(random)|" \
    -e "s|^DB_PASSWORD=.*|DB_PASSWORD=$db_password|" \
    jenkins/secrets.example.properties > jenkins/secrets.properties

sed -e "s|^AWS_ISSUER=.*|AWS_ISSUER=$site/aws|" -e "s|^SCAN_KEY=.*|SCAN_KEY=$scan_key|" \
    .env.aws.example > .env.aws
echo "$keys" | sed -n 's/^CLEANUP_KEY=//p' > cleanup.key # for later, when cleanup goes live

echo
echo "Done. Everything below is public, so you can share it:"
echo
for job in scan cleanup; do
    for file in about keys; do
        echo "--- frontend/public/aws/$job/$file.json"
        cat "frontend/public/aws/$job/$file.json"
    done
done
