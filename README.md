# Cloud Cost Guard

Finds AWS resources that students and small startups are paying for but not using, and shows the waste in rupees.

**Status:** in development.

## Run it on your laptop

You need Git and Docker.

```
cp .env.example .env
docker compose up --build
```

Then open:

- http://localhost:5173 for the website
- http://localhost:8025 for the emails it sends (they stay on your laptop)
- http://localhost:8000/docs for the API

Press Ctrl+C to stop.

If you made your `.env` before December 26, 2026, add a line with a password of your own: `APP_DB_PASSWORD=...`. The app now has its own database login, which cannot change tables or erase the history.

### Try a scan without an AWS account

Your laptop also runs a pretend AWS account with sample waste in it. It is free, and nothing leaves your laptop.

1. Sign up, open the link in the email at http://localhost:8025, and choose a password. Log in, then choose **Connect AWS account**.
2. Skip the AWS step and type this account number: `123456789012`
3. Choose **Check connection**, then go to your dashboard. The scan takes about 20 seconds.
4. Open http://localhost:8025 to read the alert email. You get at most one a day.

### Try a cleanup

Cleanup uses a second, separate role, and nothing happens until you approve it.

1. On your dashboard, choose **Stop it** on the idle server, then **Switch cleanup on**.
2. Skip the AWS steps and paste this role: `arn:aws:iam::123456789012:role/CloudCostGuardCleanup`
3. Go back to your dashboard, choose **Stop it** again, read the preview, then **Approve and stop the server**.
4. Deleting something for good, such as the disk, also asks for your password.
5. Open **History** to see who approved it and what happened.

### See the admin page

It shows totals for everyone together: users, waste found and money saved. Nobody can become an admin through the website, only in the database:

```
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
UPDATE users SET role = 'admin', is_internal = true WHERE email = 'you@example.com';
```

Load the website again and choose **Admin**. `is_internal` leaves your own account out of the totals, so they count real users only.

### The live demo

http://localhost:5173/demo runs in the browser only, on invented data in `frontend/src/demo`. It never talks to the server.

## Run the API tests

With the app running, in a second terminal:

```
docker compose run --rm -v ./backend:/work -w /work --user root migrate \
  sh -c "pip install -q -r requirements-dev.txt && ruff check . && pytest -p no:cacheprovider"
```

## Scan a real AWS account

The app has no AWS account and no AWS keys. It signs a short pass with a private key, and a user's AWS checks the pass against the public key on our website. So the website has to be online first.

Make the keys once, with the address of the live website:

```
./go-live.sh https://OUR-SITE.netlify.app
```

This writes the public keys into `frontend/public/aws`, to commit and publish with the website. The private keys and the other secrets of the live site go into files that are never committed: `render.env` for the server, `jenkins/secrets.properties` for Jenkins, and `.env.aws` for the test below. Never make new keys or change the address after people have connected, because every role they made depends on both.

When the public keys are online, stop the pretend setup, then start the real one:

```
docker compose down
docker compose --env-file .env --env-file .env.aws up --build
```

It has its own empty database, so sign up again and follow **Connect AWS account**.

Cleanup stays off for real accounts for now. The app only reads them.

## How a change goes live

Netlify hosts the website, Render runs the server, and Neon holds the database. All three are on their free plans.

1. A change arrives on `main`. Netlify builds and publishes the website by itself.
2. Jenkins sees the change within 5 minutes. It tests everything, builds the server's image and uploads it to GitHub's package registry.
3. Jenkins updates the database tables, tells Render to use the new image, and waits until the server answers with the new version.
4. If the new version does not work, Jenkins puts the old one back.

The old and the new version share one database, and the website can be ahead of the server for some minutes. So a change must keep working with the version before it: add a column first, and remove an old one in a later change.

### Run Jenkins on your laptop

```
cd jenkins
docker compose up --build -d
```

First fill in `jenkins/secrets.properties`, which `go-live.sh` made (see `secrets.example.properties` for what each line is). It is never committed. Then open http://localhost:8081, log in as `admin`, open **cloud-cost-guard** and choose **Build Now**. That first run also switches on the check every 5 minutes.

To go back to an earlier version, choose **Build with Parameters** and give the 12 characters that the earlier run shows in its name. The tables stay as they are.

### Logs and dashboard

The live server sends its logs to Grafana Cloud, which keeps them in Loki. `grafana/dashboard.json` is the dashboard: in Grafana, choose **Dashboards**, **New**, **Import** and upload it. The log has no names or email addresses of users in it.
