FROM python:3.13-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/server
COPY server/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY server/app ./app
COPY server/migrations ./migrations
COPY web /srv/web
RUN mkdir -p /veri && chown 10001 /veri

FROM base AS test
COPY server/requirements-test.txt ./
RUN pip install --no-cache-dir -r requirements-test.txt
COPY server/tests ./tests
USER 10001
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]

FROM base AS app
USER 10001
# Live connections are kept in memory: do not raise the worker count.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--timeout-graceful-shutdown", "5", "--proxy-headers", "--forwarded-allow-ips", "*"]
