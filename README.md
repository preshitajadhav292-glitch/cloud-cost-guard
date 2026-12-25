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

### Try a scan without an AWS account

Your laptop also runs a pretend AWS account with sample waste in it. It is free, and nothing leaves your laptop.

1. Sign up, then choose **Connect AWS account**.
2. Skip the AWS steps and paste this role: `arn:aws:iam::123456789012:role/CloudCostGuardScan`
3. Choose **Check connection**, then go to your dashboard. The scan takes about 20 seconds.

## Run the API tests

With the app running, in a second terminal:

```
docker compose run --rm -v ./backend:/work -w /work --user root api \
  sh -c "pip install -q -r requirements-dev.txt && ruff check . && pytest -p no:cacheprovider"
```
