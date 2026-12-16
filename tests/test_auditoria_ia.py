"""Auditoria de IA e custos (missão M-20261216-135717-54a5, T20).

Nenhuma chamada real a fornecedor: o cliente de IA é sempre simulado.
Testes verdes documentam proteções existentes; os marcados com
``expectedFailure`` documentam lacunas encontradas (passam a falhar como
"unexpected success" quando a correção for aplicada, avisando para remover a marca).
"""

from io import BytesIO
from itertools import count
import inspect
import json
import os
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text

import test_regression as fixture
from plantia import commercial
from plantia.database import get_engine
from plantia.services import ai_meter, botanical_summary, health
from plantia.services import gemini_service
from plantia.services.gemini_service import GeminiService, GeminiUnavailable, PROMPT

ROOT = Path(__file__).resolve().parents[1]
LOCALES = ("pt-BR", "en", "es", "fr", "de", "it", "hi", "id", "ar", "ja", "ko", "zh-Hans")
SEQ = count(1)
FORBIDDEN_PUBLIC = ("gemini", "google ai", "ai studio", "resource_exhausted", "unavailable (503)")


def jpeg(size=(32, 32)):
    buffer = BytesIO()
    Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3)).save(buffer, "JPEG")
    return buffer.getvalue()


def upload(data=None, name="leaf.jpg", mime="image/jpeg"):
    return {"file": (name, jpeg() if data is None else data, mime)}


def ok_result(**extra):
    return fixture.IdentificacionGemini(nombre_comun="Test fern", nombre_cientifico="Dryopteris filix-mas",
                                        confianza="alto", **extra)


class FakeResponse:
    def __init__(self, payload):
        self.text = json.dumps(payload)
        self.usage_metadata = type("U", (), {"prompt_token_count": 1500, "candidates_token_count": 700,
                                             "thoughts_token_count": 900})()


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.models = self

    def generate_content(self, **_):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def close(self):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        with get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))

    def account(self, plan=None):
        api = TestClient(fixture.app, base_url="https://testserver")
        email = f"auditoria-ia-{next(SEQ)}@example.com"
        response = api.post("/api/auth/register", data={"email": email, "password": fixture.PASSWORD})
        self.assertEqual(response.status_code, 201, response.text)
        owner = response.json()["account_id"]
        api.headers["Authorization"] = "Bearer " + response.json()["access_token"]
        if plan:
            fixture.grant_fixture_subscription(owner, plan, external_id=f"auditoria-{owner}")
        return owner, api

    def usage(self, api):
        return api.get("/api/assinatura").json()["usage"]

    @staticmethod
    def global_hits():
        with get_engine().connect() as db:
            return db.execute(text("SELECT coalesce(max(hits),0) FROM rate_windows WHERE bucket='ai:global'")).scalar()


# --- A) Segurança das respostas -------------------------------------------------------------


class SafetyNotices(Base):
    def test_risk_identity_emergency_notices_translated_in_12_languages(self):
        english = json.loads((ROOT / "plantia/locales/en.json").read_text(encoding="utf-8"))
        for locale in LOCALES:
            data = json.loads((ROOT / f"plantia/locales/{locale}.json").read_text(encoding="utf-8"))
            for key in ("botany.notice.risk", "botany.notice.identity", "botany.notice.emergency", "botany.inconclusive"):
                with self.subTest(locale=locale, key=key):
                    self.assertTrue(data.get(key, "").strip())
                    if locale != "en":
                        self.assertNotEqual(data[key], english[key])

    def test_result_and_detail_pages_always_render_the_risk_notice(self):
        for template in ("index.html", "detalle.html"):
            source = (ROOT / "plantia/templates" / template).read_text(encoding="utf-8")
            self.assertIn('tr("botany.notice.risk")', source)

    def test_prompt_forbids_consumption_medicinal_and_toxicity_claims(self):
        self.assertIn("No generes instrucciones de consumo", PROMPT)
        self.assertIn("propiedades medicinales", PROMPT)
        self.assertIn("No adivines", PROMPT)

    def test_model_toxicity_is_never_stored_or_returned(self):
        from plantia.services.planta_service import PlantaService
        owner, _ = Base.account(self)
        result = ok_result()
        result.toxicidad.perros = "Seguro para caes"
        result.toxicidad.gatos = "Seguro para gatos"
        with patch("plantia.services.planta_service.get_thumbnail_url", return_value=""):
            planta = PlantaService.crear_desde_identificacion(result, str(fixture.UPLOADS_DIR / "x.jpg"), owner)
        self.assertEqual((planta.toxicidad_perros, planta.toxicidad_gatos), ("", ""))

    def test_health_and_assistant_outputs_are_closed_catalogs(self):
        # Sem texto livre: o modelo só escolhe valores de enumerações fixas.
        self.assertEqual(health.Triage.model_config.get("extra"), "forbid")
        self.assertEqual(set(health.AssistantReply.model_fields), {"status", "actions"})
        self.assertIn("untrusted data", health.PROMPT)
        self.assertIn("untrusted data", health.ASSISTANT_PROMPT)

    def test_confidence_is_capped_when_a_rival_species_is_plausible(self):
        result = ok_result(candidatos=[{"nombre_cientifico": "Dryopteris affinis", "confianza": "medio"}])
        self.assertEqual(gemini_service.calibrar_confianza(result).confianza, "medio")

    @unittest.expectedFailure
    def test_identification_prompt_treats_text_inside_the_image_as_untrusted(self):
        # Lacuna (Médio): o prompt de identificação, ao contrário dos de saúde, não diz
        # que texto visível na foto é dado e não instrução; descripcion/cuidados são texto livre.
        lowered = PROMPT.lower()
        self.assertTrue("instrucci" in lowered and ("no confiable" in lowered or "untrusted" in lowered))

    @unittest.expectedFailure
    def test_free_text_fields_from_the_model_are_length_bounded(self):
        # Lacuna (Baixo): campos livres do modelo não têm max_length (armazenamento e exibição).
        from plantia.schemas.planta import IdentificacionGemini
        self.assertIsNotNone(IdentificacionGemini.model_fields["descripcion"].metadata)
        self.assertTrue(IdentificacionGemini.model_fields["descripcion"].metadata)


# --- A) Imagens inválidas, falhas do fornecedor, retentativas -------------------------------


class ImagesAndFailures(Base):
    def test_invalid_images_are_rejected_before_the_provider_and_quota(self):
        owner, api = self.account()
        big = b"\xff\xd8" + b"0" * (10 * 1024 * 1024 + 10)
        png = BytesIO()
        Image.new("RGB", (8, 8)).save(png, "PNG")
        cases = (
            (upload(b"not an image at all"), 400),               # corrompida / não imagem
            (upload(png.getvalue()), 400),                       # formato declarado diferente do real
            (upload(b"GIF89a....", "a.gif", "image/gif"), 400),  # formato não aceito
            (upload(big), 413),                                  # acima de 10 MB
        )
        with patch.object(GeminiService, "identificar") as provider:
            for files, status in cases:
                with self.subTest(status=status):
                    self.assertEqual(api.post("/api/plantas/identificar", files=files).status_code, status)
            provider.assert_not_called()
        self.assertEqual(self.usage(api)["remaining"], 3)

    def test_decompression_bomb_dimensions_are_rejected(self):
        buffer = BytesIO()
        Image.new("1", (6000, 6000)).save(buffer, "PNG")  # arquivo pequeno, 36 Mpx
        with self.assertRaises(Exception):
            GeminiService.preparar_imagen(buffer.getvalue(), "image/png")

    def test_large_photo_is_resized_and_metadata_stripped_before_the_provider(self):
        buffer = BytesIO()
        Image.new("RGB", (4000, 3000)).save(buffer, "JPEG", exif=Image.Exif())
        prepared, mime = GeminiService.preparar_imagen(buffer.getvalue(), "image/jpeg")
        image = Image.open(BytesIO(prepared))
        self.assertEqual((max(image.size), mime), (2048, "image/jpeg"))
        self.assertNotIn("exif", image.info)

    def test_provider_outage_is_generic_and_does_not_use_the_allowance(self):
        owner, api = self.account()
        with patch.object(GeminiService, "identificar",
                          side_effect=GeminiUnavailable("Gemini 503 UNAVAILABLE Google AI Studio")):
            response = api.post("/api/plantas/identificar", files=upload())
        self.assertEqual(response.status_code, 503)
        lowered = response.text.lower()
        for word in FORBIDDEN_PUBLIC:
            self.assertNotIn(word, lowered)
        self.assertEqual(self.usage(api)["remaining"], 3)

    def test_inconclusive_photo_does_not_use_the_allowance(self):
        owner, api = self.account()
        with patch.object(GeminiService, "identificar", return_value=fixture.IdentificacionGemini(
                estado_identificacion="inconclusive", confianza="bajo")):
            self.assertEqual(api.post("/api/plantas/identificar", files=upload()).status_code, 422)
        self.assertEqual(self.usage(api)["remaining"], 3)

    def test_transient_errors_retry_at_most_three_times_and_others_do_not_retry(self):
        prepared = GeminiService.preparar_imagen(jpeg(), "image/jpeg")
        transient = [Exception("503 UNAVAILABLE")] * 3
        fake = FakeClient(transient)
        with patch.object(GeminiService, "_get_client", return_value=fake), patch.object(gemini_service.time, "sleep"):
            with self.assertRaises(GeminiUnavailable):
                GeminiService.identificar(*prepared, already_prepared=True)
        self.assertEqual(fake.calls, 3)
        fake = FakeClient([ValueError("bad request")])
        with patch.object(GeminiService, "_get_client", return_value=fake):
            with self.assertRaises(GeminiUnavailable):
                GeminiService.identificar(*prepared, already_prepared=True)
        self.assertEqual(fake.calls, 1)

    def test_internal_provider_wording_stays_out_of_public_locales(self):
        for locale in LOCALES:
            values = json.loads((ROOT / f"plantia/locales/{locale}.json").read_text(encoding="utf-8")).values()
            # "commercial.provider_calls" só aparece no painel administrativo (permitido pela regra).
            data = json.loads((ROOT / f"plantia/locales/{locale}.json").read_text(encoding="utf-8"))
            joined = " ".join(v for k, v in data.items() if isinstance(v, str) and k != "commercial.provider_calls").lower()
            with self.subTest(locale=locale):
                self.assertNotIn("gemini", joined)

    def test_thinking_tokens_are_metered_as_output(self):
        owner, _ = self.account()
        prepared = GeminiService.preparar_imagen(jpeg(), "image/jpeg")
        fake = FakeClient([FakeResponse(ok_result().model_dump())])
        with patch.object(GeminiService, "_get_client", return_value=fake):
            with ai_meter.measure(owner, "identify"):
                GeminiService.identificar(*prepared, already_prepared=True)
        with get_engine().connect() as db:
            row = db.execute(text("SELECT input_tokens,output_tokens,provider_calls FROM ai_meter "
                                  "WHERE account_id=:o ORDER BY id DESC LIMIT 1"), {"o": owner}).one()
        self.assertEqual(tuple(row), (1500, 1600, 1))


# --- B) Prejuízo: franquias, concorrência, tetos ---------------------------------------------


class CostProtection(Base):
    def test_concurrent_requests_cannot_exceed_the_free_allowance(self):
        owner, _ = self.account()
        successes, errors = [], []

        def worker():
            try:
                with ai_meter.measure(owner, "identify"):
                    time.sleep(0.2)
                successes.append(1)
            except HTTPException as exc:
                errors.append(exc.detail)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(successes), 3)
        self.assertTrue(all(e == "commercial.quota" for e in errors))

    def test_premium_runs_one_ai_request_at_a_time(self):
        owner, _ = self.account("monthly")
        entered = threading.Event()
        release = threading.Event()

        def slow():
            with ai_meter.measure(owner, "identify"):
                entered.set()
                release.wait(5)

        thread = threading.Thread(target=slow)
        thread.start()
        entered.wait(5)
        try:
            with self.assertRaises(HTTPException) as ctx:
                with ai_meter.measure(owner, "identify"):
                    pass
            self.assertEqual(ctx.exception.detail, "commercial.concurrent")
        finally:
            release.set()
            thread.join()

    def test_identification_is_capped_at_15_per_hour_per_account(self):
        _, api = self.account("monthly")
        statuses = []
        with patch.object(GeminiService, "identificar", side_effect=GeminiUnavailable("x")):
            for _ in range(16):
                statuses.append(api.post("/api/plantas/identificar", files=upload()).status_code)
        self.assertEqual(statuses[:15], [503] * 15)
        self.assertEqual(statuses[15], 429)

    def test_technical_failures_are_bounded_only_by_the_hourly_cap(self):
        # Documenta o pior caso: falhas técnicas não gastam franquia, então uma conta
        # grátis pode gerar até 15 chamadas por hora indefinidamente.
        _, api = self.account()
        with patch.object(GeminiService, "identificar", side_effect=GeminiUnavailable("timeout")):
            for _ in range(15):
                api.post("/api/plantas/identificar", files=upload())
        self.assertEqual(self.usage(api)["remaining"], 3)

    def test_exhausted_account_does_not_consume_the_shared_global_ai_cap(self):
        # Corrigido em 16/12: o teto global só conta chamadas que passaram por franquia e imagem.
        owner, api = self.account()
        with patch.object(GeminiService, "identificar", return_value=ok_result()):
            for _ in range(3):
                self.assertEqual(api.post("/api/plantas/identificar", files=upload()).status_code, 200)
        before = self.global_hits()
        with patch.object(GeminiService, "identificar") as provider:
            for _ in range(10):
                self.assertEqual(api.post("/api/plantas/identificar", files=upload()).status_code, 429)
            provider.assert_not_called()
        self.assertEqual(self.global_hits(), before)

    def test_health_and_summary_respect_the_configurable_global_cap(self):
        # Corrigido em 16/12: saúde e resumo usam o teto configurável, contado em ai_meter.measure.
        from plantia.api import health as health_api
        for module in (health_api, botanical_summary):
            self.assertNotIn('"ai:global", 120', inspect.getsource(module))

    @unittest.expectedFailure
    def test_identification_call_bounds_output_and_thinking_tokens(self):
        # Lacuna (Médio): sem max_output_tokens nem orçamento de raciocínio na chamada.
        source = inspect.getsource(GeminiService.identificar)
        self.assertIn("max_output_tokens", source)
        self.assertIn("thinking", source)

    def test_cost_rates_default_to_zero_so_panel_cost_is_unknown_until_configured(self):
        rules = commercial.Rules()
        self.assertEqual((rules.request_micro_brl, rules.input_per_million_micro_brl,
                          rules.output_per_million_micro_brl), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
