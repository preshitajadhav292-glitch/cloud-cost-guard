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

## Run the API tests

With the app running, in a second terminal:

```
docker compose run --rm -v ./backend:/work -w /work --user root migrate \
  sh -c "pip install -q -r requirements-dev.txt && ruff check . && pytest -p no:cacheprovider"
```

## Scan a real AWS account

The app needs its own AWS identity: an IAM user called `ccg-scanner` with an access key. Its only permissions are in [scanner-policy.json](backend/app/aws/scanner-policy.json): borrow scan roles, and read public AWS prices. Never use root keys.

```
cp .env.aws.example .env.aws
```

Fill in the three values in `.env.aws`, stop the pretend setup, then start the real one:

```
docker compose down
docker compose --env-file .env --env-file .env.aws up --build
```

It has its own empty database, so sign up again and follow **Connect AWS account**. Create the `ccg-scanner` user before the role, because AWS refuses a role that names a user who does not exist.

Cleanup stays off for real accounts for now. The app only reads them.
