#!/usr/bin/env python3
"""Trilhas do PLANET-IA Video Studio: registro de licença, entrada manual e análise de batidas.

    python3 trilhas.py listar
    python3 trilhas.py compor                       # gera as trilhas originais (musica.py) e as registra
    python3 trilhas.py registrar ARQUIVO --titulo T --autor A --origem meta-sound-collection \
            --licenca "Meta Sound Collection: uso comercial em produtos da Meta" \
            --comprovante "URL ou caminho do print da tela da biblioteca" --plataformas instagram,facebook
    python3 trilhas.py analisar ARQUIVO             # BPM e primeira batida, sem registrar

Regras:
- Nenhuma trilha entra num Reel sem registro completo: título, autor, origem, licença, comprovante e plataformas.
- Músicas populares (gravadoras, sucessos do momento) não são aceitas: a origem precisa ser uma biblioteca com licença
  comercial (Meta Sound Collection, por exemplo) ou composição própria.
- Faixas da Meta Sound Collection só valem para Instagram e Facebook. Elas ficam em trilhas/entrada/, que o git ignora:
  a licença não permite redistribuir os arquivos num repositório público.
"""
import argparse, hashlib, json, shutil, subprocess, sys, wave
from datetime import date
from pathlib import Path
import numpy as np

AQUI = Path(__file__).resolve().parent
PASTA = AQUI / "trilhas"
ENTRADA = PASTA / "entrada"
REGISTRO = PASTA / "registro.json"
ORIGENS = {
    "composicao-propria": "composição própria do estúdio",
    "meta-sound-collection": "Meta Sound Collection",
    "biblioteca-licenciada": "outra biblioteca com licença comercial (anexar o contrato ou a página da licença)",
}
SR = 22050


def ler_registro():
    return json.loads(REGISTRO.read_text()) if REGISTRO.exists() else []


def salvar_registro(r):
    PASTA.mkdir(exist_ok=True)
    REGISTRO.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n")


def para_wav(arquivo, sr=SR, canais=1):
    """Decodifica qualquer áudio (mp3, m4a, wav…) para um vetor float32."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(arquivo), "-f", "s16le", "-ac", str(canais), "-ar", str(sr), "-"],
                       capture_output=True, check=True)
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768
    return x.reshape(-1, canais) if canais > 1 else x


def envelope(x, hop=256, n=1024):
    """Envelope de ataques: fluxo espectral positivo, comprimido em log."""
    janela = np.hanning(n).astype(np.float32)
    quadros = 1 + (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(quadros)[:, None]
    mag = np.log1p(100 * np.abs(np.fft.rfft(x[idx] * janela, axis=1)))
    fluxo = np.maximum(0, np.diff(mag, axis=0)).sum(axis=1)
    fluxo = fluxo - np.convolve(fluxo, np.ones(16) / 16, mode="same")
    return np.maximum(0, fluxo), SR / hop


def analisar(arquivo):
    """BPM (70–180) por autocorrelação do envelope e a fase da batida (primeira batida, em segundos)."""
    x = para_wav(arquivo)
    env, fps = envelope(x)
    env = env[: int(fps * 60)]  # até 1 minuto basta
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    bpms = np.arange(70, 180.5, 0.5)
    lags = 60 * fps / bpms
    pontos = np.interp(lags, np.arange(len(ac)), ac) + 0.5 * np.interp(2 * lags, np.arange(len(ac)), ac)
    prior = np.exp(-0.5 * (np.log2(bpms / 110) / 0.6) ** 2)  # leve preferência por andamentos de 90 a 130
    bpm0 = float(bpms[np.argmax(pontos * prior)])
    # ajuste fino conjunto de andamento e fase: maximiza a energia do envelope sobre a grade de batidas
    ti = np.arange(len(env))
    melhor = (-1, bpm0, 0.0)
    for bpm in np.arange(bpm0 - 1, bpm0 + 1.001, 0.02):
        periodo = 60 * fps / bpm
        for fase in np.arange(0, periodo, 0.25):
            grade = np.arange(fase, len(env) - 1, periodo)
            v = np.interp(grade, ti, env).sum() / len(grade)
            if v > melhor[0]:
                melhor = (v, bpm, fase)
    _, bpm, fase = melhor
    periodo = 60 * fps / bpm
    atraso = (1024 / 2 + 256) / SR  # centro da janela + diferença entre quadros
    batidas = np.arange(fase, len(env) - 1, periodo)
    forca = [np.interp(batidas[k::4], ti, env).sum() for k in range(4)]
    primeira = float(fase / fps + atraso) % (60 / bpm)
    forte = float(batidas[int(np.argmax(forca))] / fps + atraso)
    duracao = len(x) / SR
    return {"bpm": round(float(bpm), 2), "primeira_batida_s": round(primeira, 3), "tempo_forte_s": round(forte, 3), "duracao_s": round(duracao, 2)}


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def registrar(arquivo, titulo, autor, origem, licenca, comprovante, plataformas, observacao="", copiar=True):
    if origem not in ORIGENS:
        raise SystemExit(f"origem inválida: {origem}. Use: {', '.join(ORIGENS)}")
    for campo, valor in (("título", titulo), ("autor", autor), ("licença", licenca), ("comprovante", comprovante)):
        if not str(valor or "").strip():
            raise SystemExit(f"registro recusado: falta {campo}. Sem licença comprovada a trilha não entra nos Reels.")
    plats = [p.strip().lower() for p in plataformas.split(",") if p.strip()]
    if origem == "meta-sound-collection" and set(plats) - {"instagram", "facebook"}:
        raise SystemExit("faixas da Meta Sound Collection só podem ser usadas no Instagram e no Facebook")
    arquivo = Path(arquivo)
    if not arquivo.exists():
        raise SystemExit(f"arquivo não encontrado: {arquivo}")
    destino = arquivo
    if copiar and origem != "composicao-propria":
        ENTRADA.mkdir(parents=True, exist_ok=True)
        destino = ENTRADA / arquivo.name
        if arquivo.resolve() != destino.resolve():
            shutil.copy(arquivo, destino)
    a = analisar(destino)
    tid = Path(titulo.lower().replace(" ", "-")).stem[:40]
    reg = [r for r in ler_registro() if r["id"] != tid]
    reg.append({"id": tid, "titulo": titulo, "autor": autor, "origem": origem, "origem_descricao": ORIGENS[origem],
                "licenca": licenca, "comprovante": comprovante, "plataformas": plats, "uso_comercial": True,
                "arquivo": str(destino.relative_to(AQUI)) if destino.is_relative_to(AQUI) else str(destino),
                "sha256": sha256(destino), "registrada_em": date.today().isoformat(), "observacao": observacao, **a})
    salvar_registro(reg)
    print(f"registrada: {tid} · {a['bpm']} BPM · primeira batida {a['primeira_batida_s']} s · {a['duracao_s']} s")
    return tid


def obter(tid, plataforma="instagram"):
    """Devolve a trilha registrada, conferindo licença, plataforma e integridade do arquivo."""
    for r in ler_registro():
        if r["id"] == tid:
            if plataforma not in r["plataformas"]:
                raise SystemExit(f"a licença de {tid} não cobre {plataforma} (cobre: {', '.join(r['plataformas'])})")
            p = AQUI / r["arquivo"] if not Path(r["arquivo"]).is_absolute() else Path(r["arquivo"])
            if r["origem"] == "composicao-propria" and not p.exists():
                compor()
            if not p.exists():
                raise SystemExit(f"arquivo da trilha {tid} ausente: coloque-o em {p}")
            if sha256(p) != r["sha256"] and r["origem"] != "composicao-propria":
                raise SystemExit(f"o arquivo de {tid} mudou depois do registro: registre de novo")
            return dict(r, caminho=p)
    raise SystemExit(f"trilha {tid} não registrada. Veja: python3 trilhas.py listar")


def compor():
    """Renderiza as composições originais (musica.py) em trilhas/originais/ e as registra."""
    out = PASTA / "originais"
    subprocess.run([sys.executable, str(AQUI / "musica.py"), str(out)], check=True, capture_output=True)
    for nome, titulo in (("trilha-calendula", "Calêndula (tema original)"), ("trilha-duas-fichas", "Duas fichas (tema original)")):
        meta = json.loads((out / f"{nome}.json").read_text())
        reg = [r for r in ler_registro() if r["id"] != nome]
        reg.append({"id": nome, "titulo": titulo, "autor": "PLANET-IA (composição própria)", "origem": "composicao-propria",
                    "origem_descricao": ORIGENS["composicao-propria"],
                    "licenca": "obra própria; timbres do banco FluidR3_GM (licença MIT, pacote fluid-soundfont-gm)",
                    "comprovante": "ferramentas/estudio/musica.py e trilhas/originais/*.mid (partitura no repositório)",
                    "plataformas": ["instagram", "facebook", "tiktok", "youtube", "site"], "uso_comercial": True,
                    "arquivo": f"trilhas/originais/{nome}.wav", "sha256": sha256(out / f"{nome}.wav"),
                    "registrada_em": date.today().isoformat(), "observacao": "regenerável a partir do MIDI",
                    "bpm": meta["bpm"], "primeira_batida_s": 0.0, "duracao_s": round(meta["duracao_musical_s"], 2)})
        salvar_registro(reg)
    print("trilhas originais registradas")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="cmd", required=True)
    s.add_parser("listar"); s.add_parser("compor")
    x = s.add_parser("analisar"); x.add_argument("arquivo")
    x = s.add_parser("registrar"); x.add_argument("arquivo")
    for c in ("--titulo", "--autor", "--licenca", "--comprovante"):
        x.add_argument(c, required=True)
    x.add_argument("--origem", choices=ORIGENS, required=True); x.add_argument("--plataformas", default="instagram,facebook")
    x.add_argument("--observacao", default="")
    a = ap.parse_args()
    if a.cmd == "listar":
        for r in ler_registro():
            print(f"{r['id']:28} {r['bpm']:>6} BPM  {r['origem']:22} {','.join(r['plataformas']):34} {r['licenca'][:60]}")
    elif a.cmd == "compor":
        compor()
    elif a.cmd == "analisar":
        print(json.dumps(analisar(a.arquivo), ensure_ascii=False))
    else:
        registrar(a.arquivo, a.titulo, a.autor, a.origem, a.licenca, a.comprovante, a.plataformas, a.observacao)


if __name__ == "__main__":
    main()
