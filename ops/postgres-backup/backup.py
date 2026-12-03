"""Encrypt a logical PostgreSQL dump and upload it to an independent bucket."""

import hashlib
import logging
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger("postgres-backup")


class BackupError(RuntimeError):
    pass


def required(name: str) -> str:
    value = os.getenv(name, "")
    if not value.strip():
        raise BackupError(f"Configure {name}.")
    return value


def database_environment() -> dict[str, str]:
    host = required("PGHOST")
    testing = os.getenv("BACKUP_TEST_LOOPBACK") == "1"
    if testing and host not in {"127.0.0.1", "::1"}:
        raise BackupError("O modo de teste exige um PostgreSQL local.")
    if not testing and not re.fullmatch(r"[A-Za-z0-9.-]+\.railway\.internal", host):
        raise BackupError("PGHOST deve identificar o PostgreSQL na rede privada do Railway.")
    ssl_mode = os.getenv("PGSSLMODE", "require")
    if not testing and ssl_mode not in {"require", "verify-ca", "verify-full"}:
        raise BackupError("Configure TLS na conexão PostgreSQL.")
    env = {
        "PATH": os.getenv("PATH", os.defpath),
        "PGHOST": host, "PGPORT": os.getenv("PGPORT", "5432"),
        "PGDATABASE": required("PGDATABASE"), "PGUSER": required("PGUSER"),
        "PGPASSWORD": required("PGPASSWORD"), "PGSSLMODE": ssl_mode,
        "PGCONNECT_TIMEOUT": "10", "PGAPPNAME": "fomizero-encrypted-backup",
        "PGOPTIONS": "-c default_transaction_read_only=on",
    }
    if os.getenv("PGSSLROOTCERT"):
        env["PGSSLROOTCERT"] = os.environ["PGSSLROOTCERT"]
    return env


def encrypted_dump(destination: Path, recipient: str, env: dict[str, str], timeout: int) -> None:
    pg_dump = [
        "pg_dump", "--format=custom", "--compress=1", "--no-password",
        "--lock-wait-timeout=5s",
    ]
    age = ["age", "--encrypt", "--recipient", recipient]
    start = time.monotonic()
    try:
        with destination.open("xb") as output, subprocess.Popen(
            pg_dump, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ) as dump:
            try:
                with dump.stdout:
                    encrypted = subprocess.run(
                        age, env={"PATH": env["PATH"]}, stdin=dump.stdout, stdout=output,
                        stderr=subprocess.DEVNULL, timeout=timeout, check=False,
                    )
                if encrypted.returncode:
                    raise BackupError("A criptografia do backup falhou.")
                if dump.wait(timeout=max(0.1, timeout - (time.monotonic() - start))):
                    raise BackupError("O pg_dump terminou com falha. Nenhum arquivo foi enviado.")
            finally:
                if dump.poll() is None:
                    dump.kill()
    except subprocess.TimeoutExpired:
        raise BackupError("O tempo limite para gerar o backup foi excedido.") from None
    except OSError:
        raise BackupError("Falha ao executar o pg_dump, age ou escrever o arquivo local.") from None
    if not destination.stat().st_size:
        raise BackupError("O arquivo criptografado ficou vazio.")


def https_url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        return parts.scheme == "https" and bool(parts.hostname) and parts.username is None and parts.password is None
    except ValueError:
        return False


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def report_completed(url: str) -> None:
    if not url:
        return
    try:
        with build_opener(NoRedirect()).open(Request(url, data=b"", method="POST"), timeout=10):
            pass
    except OSError:
        raise BackupError("Backup enviado, mas a confirmação ao monitor falhou.") from None


def storage_client(endpoint: str, region: str):
    is_r2 = (urlsplit(endpoint).hostname or "").endswith(".r2.cloudflarestorage.com")
    if is_r2 and region != "auto":
        raise BackupError("Configure BACKUP_S3_REGION=auto para o Cloudflare R2.")
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=endpoint or None,
        config=Config(
            connect_timeout=10,
            read_timeout=60,
            retries={"max_attempts": 3},
            signature_version="s3v4",
            s3={"addressing_style": "path"} if is_r2 else None,
        ),
    )


def run() -> str:
    env = database_environment()
    recipient = required("BACKUP_AGE_RECIPIENT").strip()
    if not re.fullmatch(r"age1(?:[a-z0-9]{58}|pq1[a-z0-9]{1,2048})", recipient):
        raise BackupError("Configure apenas a chave pública age no executor.")
    bucket = required("BACKUP_BUCKET")
    prefix = required("BACKUP_PREFIX").strip("/")
    if not re.fullmatch(r"[a-z0-9_-]+(?:/[a-z0-9_-]+)*", prefix):
        raise BackupError("BACKUP_PREFIX deve ser um caminho simples e exclusivo dos backups.")
    endpoint = os.getenv("BACKUP_S3_ENDPOINT", "").strip()
    heartbeat = os.getenv("BACKUP_HEARTBEAT_URL", "").strip()
    if (endpoint and not https_url(endpoint)) or (heartbeat and not https_url(heartbeat)):
        raise BackupError("O armazenamento e o monitor devem usar HTTPS.")
    try:
        timeout = int(os.getenv("BACKUP_DUMP_TIMEOUT_SECONDS", "1800"))
    except ValueError:
        raise BackupError("Tempo limite de backup inválido.") from None
    if not 60 <= timeout <= 7200:
        raise BackupError("Configure o tempo limite do backup entre 60 e 7200 segundos.")

    stamp = datetime.now(timezone.utc)
    object_key = f"{prefix}/{stamp:%Y/%m/%d}/{stamp:%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}.dump.age"
    try:
        client = storage_client(endpoint, required("BACKUP_S3_REGION"))
        with tempfile.TemporaryDirectory(prefix="fomizero-backup-") as directory:
            archive = Path(directory) / "postgres.dump.age"
            encrypted_dump(archive, recipient, env, timeout)
            with archive.open("rb") as data:
                digest = hashlib.file_digest(data, "sha256").hexdigest()
            client.upload_file(
                str(archive), bucket, object_key,
                ExtraArgs={"ContentType": "application/octet-stream", "Metadata": {"sha256": digest}},
                Config=TransferConfig(max_concurrency=2),
            )
            logger.info("Backup criptografado enviado: %s (%d bytes)", object_key, archive.stat().st_size)
    except (BotoCoreError, ClientError, OSError, boto3.exceptions.S3UploadFailedError):
        raise BackupError("Falha ao armazenar o backup criptografado.") from None
    report_completed(heartbeat)
    return object_key


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        run()
    except BackupError as error:
        logger.error("%s", error)
        raise SystemExit(1) from None
