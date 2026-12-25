# Cloud Cost Guard

Finds AWS resources that students and small startups are paying for but not using, and shows the waste in rupees.

**Status:** in development.

## Run it on your laptop

You need Git and Docker.

```
cp .env.example .env
docker compose up --build
```

Then open http://localhost:5173. The API is at http://localhost:8000/docs. Press Ctrl+C to stop.

## Run the API tests

With the app running, in a second terminal:

```
docker compose run --rm -v ./backend:/work -w /work --user root api \
  sh -c "pip install -q -r requirements-dev.txt && ruff check . && pytest -p no:cacheprovider"
```
