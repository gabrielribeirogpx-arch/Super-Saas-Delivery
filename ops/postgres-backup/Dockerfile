# syntax=docker/dockerfile:1
ARG BACKUP_POSTGRES_MAJOR=17
ARG TARGETARCH

FROM scratch AS age-download-amd64
ADD --checksum=sha256:63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd \
    https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-linux-amd64.tar.gz /age.tar.gz

FROM scratch AS age-download-arm64
ADD --checksum=sha256:2d6f8a8c3eb30f365103993601a71fce71e57eeccf6a4c43c42192f899eab436 \
    https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-linux-arm64.tar.gz /age.tar.gz

FROM age-download-${TARGETARCH} AS age-download

FROM postgres:${BACKUP_POSTGRES_MAJOR}-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates python3 python3-boto3 \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=bind,from=age-download,source=/age.tar.gz,target=/tmp/age.tar.gz \
    tar -xzf /tmp/age.tar.gz -C /usr/local/bin --strip-components=1 age/age

WORKDIR /opt/fomizero-backup
COPY --chown=postgres:postgres backup.py ./
USER postgres
ENTRYPOINT ["python3", "/opt/fomizero-backup/backup.py"]
