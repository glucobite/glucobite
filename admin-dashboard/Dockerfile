FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /opt/glucobite-dashboard

COPY requirements-runtime.lock ./requirements-runtime.lock
RUN python -m pip install --no-cache-dir --requirement requirements-runtime.lock \
    && groupadd --system --gid 10001 dashboard \
    && useradd --system --uid 10001 --gid dashboard --home-dir /nonexistent dashboard

# Explicit copies keep tests, docs, secrets, local environments and build output
# outside the image even if the build context contains them.
COPY --chown=dashboard:dashboard app ./app

USER 10001:10001
EXPOSE 8876

HEALTHCHECK --interval=30s --timeout=4s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8876/ready', timeout=3).read()"]

# The process must listen on the container interface. The BFU runbook publishes
# it exclusively as 127.0.0.1:8876:8876 on the host.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8876", "--workers", "1", "--no-access-log"]

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
