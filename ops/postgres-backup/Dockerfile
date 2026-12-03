ARG BACKUP_POSTGRES_MAJOR=17
FROM postgres:${BACKUP_POSTGRES_MAJOR}-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends age ca-certificates python3 python3-boto3 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/fomizero-backup
COPY --chown=postgres:postgres backup.py ./
USER postgres
ENTRYPOINT ["python3", "/opt/fomizero-backup/backup.py"]
