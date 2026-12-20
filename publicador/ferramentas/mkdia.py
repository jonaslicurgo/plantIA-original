"""Gera pecas_<dia>.py a partir de pecas_21_12.py aplicando trocas (lista em JSON). Uso: python3 mkdia.py trocas.json saida.py"""
import json, sys
d = open("pecas_21_12.py").read()
for o, n in json.load(open(sys.argv[1])):
    if o not in d:
        if n not in d:
            raise SystemExit(f"trecho não encontrado: {o[:70]}")
        continue
    d = d.replace(o, n)
open(sys.argv[2], "w").write(d)
print("ok", sys.argv[2])
