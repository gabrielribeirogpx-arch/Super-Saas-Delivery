from datetime import datetime, timedelta, timezone
import unittest

from observer import Execution, Observation, Result, classify


SLOT = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)
GRACE = timedelta(minutes=20)


class ObserverTest(unittest.TestCase):
    def observe(self, **updates):
        values = {"observed_at": SLOT + timedelta(minutes=11), "read_complete": True, **updates}
        return classify(Observation(**values), grace=GRACE)

    def test_schedule_only_never_implies_execution_or_storage(self):
        self.assertEqual(self.observe(schedule_configured=True, expected_at=SLOT), {
            "observador": "consulta_concluida", "agenda": "configurado",
            "execucao": "sem_evidencia", "armazenamento": "sem_evidencia",
            "restauracao": "sem_evidencia", "prazo": "dentro_da_janela",
        })

    def test_overdue_evidence_is_not_execution_failure(self):
        result = self.observe(expected_at=SLOT, observed_at=SLOT + timedelta(minutes=21))
        self.assertEqual(result["prazo"], "evidencia_atrasada")
        self.assertEqual(result["execucao"], "sem_evidencia")

    def test_omission_and_confirmed_absence_are_separate(self):
        self.assertEqual(self.observe()["agenda"], "sem_evidencia")
        self.assertEqual(self.observe(schedule_configured=False)["agenda"], "ausente")

    def test_previous_slot_does_not_establish_current_execution(self):
        previous = SLOT - timedelta(days=1)
        result = self.observe(
            expected_at=SLOT, execution=Execution("older-fixture", previous, previous),
            storage=Result("older-fixture", True),
        )
        self.assertEqual(result["execucao"], "sem_evidencia")
        self.assertEqual(result["armazenamento"], "sem_evidencia")

    def test_observer_error_does_not_claim_a_late_run(self):
        result = self.observe(expected_at=SLOT, observer_error=True, observed_at=SLOT + timedelta(hours=1))
        self.assertEqual(result["observador"], "erro_do_observador")
        self.assertEqual(result["prazo"], "sem_evidencia")
        self.assertEqual(result["execucao"], "leitura_incompleta")

    def test_late_started_job_can_store_successfully(self):
        result = self.observe(
            expected_at=SLOT, observed_at=SLOT + timedelta(minutes=30),
            execution=Execution("fixture", SLOT + timedelta(minutes=21), SLOT),
            storage=Result("fixture", True),
        )
        self.assertEqual(result["prazo"], "inicio_atrasado")
        self.assertEqual(result["execucao"], "identificada")
        self.assertEqual(result["armazenamento"], "sucesso_observado")
        self.assertEqual(result["restauracao"], "sem_evidencia")

    def test_restore_requires_matching_evidence(self):
        execution = Execution("fixture", SLOT, SLOT)
        result = self.observe(expected_at=SLOT, execution=execution, restore=Result("old-fixture", True))
        self.assertEqual(result["prazo"], "inicio_no_prazo")
        self.assertEqual(result["restauracao"], "sem_evidencia")
        result = self.observe(expected_at=SLOT, execution=execution, restore=Result("fixture", True))
        self.assertEqual(result["restauracao"], "verificada")

    def test_explicit_storage_failure_differs_from_missing_metadata(self):
        result = self.observe(expected_at=SLOT, execution=Execution("fixture", SLOT, SLOT), storage=Result("fixture", False))
        self.assertEqual(result["armazenamento"], "falha_observada")
        self.assertEqual(self.observe(storage=Result("unmatched", True))["armazenamento"], "sem_evidencia")


    def test_incomplete_read_does_not_make_claim_about_overdue_evidence(self):
        result = self.observe(expected_at=SLOT, observed_at=SLOT + timedelta(hours=1), read_complete=False)
        self.assertEqual(result["observador"], "leitura_incompleta")
        self.assertEqual(result["execucao"], "leitura_incompleta")
        self.assertEqual(result["prazo"], "sem_evidencia")

    def test_impossible_or_incomplete_times_do_not_prove_a_slot(self):
        confirmed = Result("fixture", True)
        naive = SLOT.replace(tzinfo=None)
        for expected, observed, scheduled, started in [
            (SLOT, SLOT, SLOT, SLOT + timedelta(seconds=1)),
            (SLOT, SLOT, SLOT, SLOT - timedelta(seconds=1)),
            (None, SLOT, SLOT, SLOT),
            (SLOT, None, SLOT, SLOT),
            (SLOT, SLOT, None, SLOT),
            (SLOT, SLOT, SLOT, None),
            (naive, SLOT, SLOT, SLOT),
            (SLOT, naive, SLOT, SLOT),
            (SLOT, SLOT, naive, SLOT),
            (SLOT, SLOT, SLOT, naive),
        ]:
            with self.subTest(expected=expected, observed=observed, scheduled=scheduled, started=started):
                result = self.observe(
                    expected_at=expected, observed_at=observed,
                    execution=Execution("fixture", started, scheduled), storage=confirmed, restore=confirmed,
                )
                self.assertEqual(result["execucao"], "evidencia_temporal_invalida")
                for key in ("prazo", "armazenamento", "restauracao"):
                    self.assertEqual(result[key], "sem_evidencia")

    def test_absent_window_without_execution_is_incomplete(self):
        result = self.observe(schedule_configured=True)
        self.assertEqual(result["execucao"], "leitura_incompleta")
        self.assertEqual(result["prazo"], "sem_evidencia")


if __name__ == "__main__":
    unittest.main()
