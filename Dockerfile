FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=production

WORKDIR /srv/phishguard

COPY requirements-runtime.txt ./
RUN python -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r requirements-runtime.txt \
    && groupadd --system --gid 10001 phishguard \
    && useradd --system --uid 10001 --gid phishguard --no-create-home --shell /usr/sbin/nologin phishguard

COPY gunicorn.conf.py healthcheck.py ./
COPY app/*.py ./app/
COPY app/detector/*.py ./app/detector/
COPY app/templates/index.html ./app/templates/
COPY app/static/*.css app/static/*.js app/static/*.svg ./app/static/

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "healthcheck.py"]

CMD ["gunicorn", "--config", "gunicorn.conf.py", "app:create_app()"]
