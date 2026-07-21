# Blueprint web demo — container image.
# The app under web/ imports from sibling dirs (blueprint/, scripts/, patterns/), so the build
# context is the WHOLE repo, not just web/. Build from the repo root:
#   docker build -f web/Dockerfile -t blueprint-web .
FROM python:3.13-slim

WORKDIR /app

# Install boot dependencies first for better layer caching.
COPY web/requirements.txt web/requirements.txt
RUN pip install --no-cache-dir -r web/requirements.txt

# App source (whole repo — web/ needs blueprint/, scripts/, patterns/).
COPY . .

ENV PORT=8000 \
    PYTHONUNBUFFERED=1 \
    # Public demo safety: the in-app "deploy" button only ever simulates. A real azd up is never run
    # (this image has no azd/az CLI). Override to 0 only in a trusted, CLI-equipped environment.
    BLUEPRINT_DEPLOY_DRYRUN=1

EXPOSE 8000

# Single worker + threads on purpose: interview sessions live in an in-memory dict, so every request
# must be served by one process. Threads (not extra workers) give concurrency without splitting state.
CMD ["sh", "-c", "gunicorn --chdir web --bind 0.0.0.0:${PORT} --workers 1 --threads 8 --timeout 120 app:app"]
