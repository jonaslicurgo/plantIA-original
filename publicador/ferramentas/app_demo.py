"""Aplicativo local para gravar telas de demonstração. Nenhum serviço externo é chamado."""
import os, sys, tempfile
data = tempfile.mkdtemp(prefix="planet-demo-")
os.environ.update({
    "PLANET_DATA_DIR": data, "GEMINI_API_KEY": "demo", "PLANET_BOTANICAL_ENRICHMENT": "0",
    "PLANET_PUBLIC_ORIGIN": "http://127.0.0.1:8010", "PLANET_ADMIN_ORIGIN": "http://admin.localhost:8010",
    "PLANET_INSECURE_LOCAL_HTTP": "1", "PLANET_REQUIRE_VERIFIED_EMAIL": "0",
    "PLANET_STRIPE_KEY": "", "PLANET_RESEND_API_KEY": "", "PLANET_RESEND_FROM": "", "PLANET_TIKTOK_PIXEL": "0",
})
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
from plantia import accounts
from plantia.services.gemini_service import GeminiService
from plantia.schemas.planta import IdentificacionGemini
accounts.send_verification = lambda *a, **k: None
accounts.send_email = lambda *a, **k: None
JIBOIA = IdentificacionGemini(
    estado_identificacion="identified", confianza="alto",
    nombre_comun="Jiboia", nombre_cientifico="Epipremnum aureum", familia="Araceae", tipo="Trepadeira / pendente",
    descripcion="Planta tropical de folhas em formato de coração, verdes com manchas amarelo-creme. Muito usada em vasos suspensos e prateleiras.",
    cuidados={"riego": "Regue quando os 2–3 cm superiores do substrato estiverem secos; evite encharcar.",
              "luz": "Luz indireta abundante; tolera meia-sombra, mas perde as manchas com pouca luz.",
              "temperatura": "Entre 18 °C e 30 °C; proteja de frio abaixo de 12 °C.",
              "humedad": "Média a alta; aprecia borrifos em dias secos.",
              "suelo": "Substrato leve, rico em matéria orgânica e bem drenado.",
              "fertilizacion": "Adubação leve a cada 30–45 dias na primavera e no verão.",
              "problemas_comunes": "Folhas amarelas por excesso de água; pontas secas por ar muito seco.",
              "plagas_habituales": "Cochonilhas, ácaros e pulgões."},
    caracteristicas={"dificultad": "Fácil", "tamano_adulto": "Ramos de 1 a 3 m em vaso", "crecimiento": "Rápido",
                     "floracion": "Raramente floresce em ambiente interno", "epoca_poda": "Primavera",
                     "epoca_trasplante": "Primavera", "senales_trasplante": "Raízes saindo pelos furos do vaso",
                     "maceta_y_sustrato": "Vaso com furos de drenagem e substrato aerado"},
    toxicidad={"perros": "Tóxica se ingerida (cristais de oxalato de cálcio): mantenha fora do alcance.",
               "gatos": "Tóxica se ingerida (cristais de oxalato de cálcio): mantenha fora do alcance."},
    taxonomia={"reino": "Plantae", "orden": "Alismatales", "familia": "Araceae", "genero": "Epipremnum", "especie": "Epipremnum aureum"},
    rasgos_observados=["Folhas cordiformes", "Variegação amarelo-creme", "Hábito pendente"],
)
GeminiService.identificar = staticmethod(lambda *a, **k: JIBOIA)
import uvicorn
from main import app
uvicorn.run(app, host="127.0.0.1", port=8010, log_level="warning")
