FROM postgres:18-bookworm

ARG BACKUP_POSTGRES_MAJOR=17
ENV PATH="/usr/lib/postgresql/${BACKUP_POSTGRES_MAJOR}/bin:${PATH}"

RUN set -eu; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        "postgresql-client-${BACKUP_POSTGRES_MAJOR}" ca-certificates curl python3 python3-boto3; \
    rm -rf /var/lib/apt/lists/*; \
    case "$(dpkg --print-architecture)" in \
        amd64) arch=amd64; checksum=63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd ;; \
        arm64) arch=arm64; checksum=2d6f8a8c3eb30f365103993601a71fce71e57eeccf6a4c43c42192f899eab436 ;; \
        *) echo "Unsupported architecture for age" >&2; exit 1 ;; \
    esac; \
    archive="$(mktemp)"; \
    curl --fail --silent --show-error --location --retry 3 \
        "https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-linux-${arch}.tar.gz" \
        --output "$archive"; \
    printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check; \
    tar -xzf "$archive" -C /usr/local/bin --strip-components=1 age/age; \
    rm "$archive"; \
    pg_dump --version; \
    age --version

WORKDIR /opt/fomizero-backup
COPY --chown=postgres:postgres backup.py ./
USER postgres
ENTRYPOINT ["python3", "/opt/fomizero-backup/backup.py"]
