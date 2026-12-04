"""Classify supplied metadata. This module performs no I/O or scheduling."""

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Execution:
    reference: str
    started_at: datetime | None
    scheduled_at: datetime | None


@dataclass(frozen=True)
class Result:
    execution_reference: str
    succeeded: bool


@dataclass(frozen=True)
class Observation:
    observed_at: datetime | None
    schedule_configured: bool | None = None
    expected_at: datetime | None = None
    execution: Execution | None = None
    storage: Result | None = None
    restore: Result | None = None
    observer_error: bool = False
    read_complete: bool = False


def _classify_result(result: Result | None, execution: Execution | None, success: str) -> str:
    if result is None or execution is None or result.execution_reference != execution.reference:
        return "sem_evidencia"
    return success if result.succeeded else "falha_observada"


def _with_timezone(value: datetime | None) -> bool:
    return value is not None and value.utcoffset() is not None


def classify(observation: Observation, *, grace: timedelta) -> dict[str, str]:
    """Classify offline evidence for one expected slot, without making inferences from incomplete reads."""
    if grace < timedelta(0):
        raise ValueError("A tolerância não pode ser negativa")
    schedule = {True: "configurado", False: "ausente", None: "sem_evidencia"}[
        observation.schedule_configured
    ]
    observer = "consulta_concluida" if observation.read_complete else "leitura_incompleta"
    if observation.observer_error:
        observer = "erro_do_observador"

    expected, observed = observation.expected_at, observation.observed_at
    has_window = _with_timezone(expected) and _with_timezone(observed)
    execution = observation.execution
    invalid_execution = execution is not None and (
        not has_window or not _with_timezone(execution.scheduled_at)
        or not _with_timezone(execution.started_at)
        or not execution.scheduled_at <= execution.started_at <= observed
    )
    if invalid_execution or (execution is not None and execution.scheduled_at != expected):
        execution = None

    timing = "sem_evidencia"
    if has_window and not invalid_execution:
        deadline = expected + grace
        if execution is not None:
            timing = "inicio_atrasado" if execution.started_at > deadline else "inicio_no_prazo"
        elif observer == "consulta_concluida":
            timing = "evidencia_atrasada" if observed > deadline else "dentro_da_janela"

    execution_status = "sem_evidencia"
    if execution is not None:
        execution_status = "identificada"
    elif invalid_execution:
        execution_status = "evidencia_temporal_invalida"
    elif not has_window or observer != "consulta_concluida":
        execution_status = "leitura_incompleta"

    return {
        "observador": observer,
        "agenda": schedule,
        "execucao": execution_status,
        "armazenamento": _classify_result(observation.storage, execution, "sucesso_observado"),
        "restauracao": _classify_result(observation.restore, execution, "verificada"),
        "prazo": timing,
    }
