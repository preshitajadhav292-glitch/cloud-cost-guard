FROM python:3.13-slim AS app
WORKDIR /srv

# Installed before the code is copied, so a code change does not reinstall everything.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app

# Run as a normal user, not root.
RUN useradd --uid 10001 --no-create-home appuser
USER 10001

# Jenkins puts the commit here, so that we can see which version is live.
ARG APP_VERSION=laptop
ENV APP_VERSION=$APP_VERSION

# A pretend AWS for your laptop. It is never part of the image that goes live.
FROM app AS fake-aws
USER root
COPY dev ./dev
RUN pip install --no-cache-dir -r dev/requirements.txt
USER 10001
ENV PYTHONPATH=/srv
CMD ["python", "dev/fake_aws.py"]

# Checks and tests the code. Jenkins builds and runs this one.
FROM fake-aws AS tests
USER root
COPY requirements-dev.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests ./tests
CMD ["sh", "-c", "ruff check . && pytest -p no:cacheprovider"]

# The last stage is the one that is built by default.
FROM app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
