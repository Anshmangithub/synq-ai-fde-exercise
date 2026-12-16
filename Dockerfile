FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app app
COPY migrations migrations
COPY scripts scripts
COPY events.jsonl .
RUN useradd -r app && chown -R app /srv
USER app
EXPOSE 8000
# Migrations are a separate release step (python -m app.migrate), not run on every boot.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
