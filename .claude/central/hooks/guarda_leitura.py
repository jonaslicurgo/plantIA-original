"""Guarda de leitura: recebe o JSON do hook PreToolUse pela entrada padrão.
Saída 2 = bloqueia e explica ao Claude; saída 0 = libera."""
import json, os, sys

MIDIA = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".mp3", ".wav", ".zip", ".gz", ".tar",
         ".7z", ".apk", ".aab", ".ipa", ".so", ".dll", ".exe", ".bin", ".sqlite", ".db"}
try:
    dados = json.load(sys.stdin)
    entrada = dados.get("tool_input") or {}
    caminho = entrada.get("file_path") or ""
    if not caminho or not os.path.isfile(caminho):
        sys.exit(0)
    ext = os.path.splitext(caminho)[1].lower()
    if ext in MIDIA:
        print(f"Leitura bloqueada pela central: '{caminho}' é binário/mídia ({ext}). "
              "Use metadados (tamanho, hash) via comando, não o conteúdo.", file=sys.stderr)
        sys.exit(2)
    limite = int(os.environ.get("LEITURA_LIMITE_KB") or 256) * 1024
    tamanho = os.path.getsize(caminho)
    if tamanho > limite and not entrada.get("limit") and ext not in {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ipynb"}:
        print(f"Leitura integral bloqueada pela central: '{caminho}' tem {tamanho // 1024} KB "
              f"(limite {limite // 1024} KB). Localize o trecho com Grep e leia com offset/limit.",
              file=sys.stderr)
        sys.exit(2)
except SystemExit:
    raise
except Exception:
    sys.exit(0)
sys.exit(0)
