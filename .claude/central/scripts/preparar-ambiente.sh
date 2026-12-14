#!/usr/bin/env bash
# Instala dependências do projeto somente se faltarem (idempotente). Nunca falha a sessão.
. "$(dirname "$0")/lib.sh"
[ -z "$PREP_VERIFICAR" ] && { echo "dependencias: sem verificacao configurada"; exit 0; }
if bash -c "$PREP_VERIFICAR" >/dev/null 2>&1; then echo "dependencias: ok"; exit 0; fi
[ -z "$PREP_INSTALAR" ] && { echo "dependencias: FALTANDO (configure PREP_INSTALAR)"; exit 0; }
if bash -c "$PREP_INSTALAR" >/dev/null 2>&1 && bash -c "$PREP_VERIFICAR" >/dev/null 2>&1; then
  echo "dependencias: instaladas agora"; else echo "dependencias: FALHA na instalacao ($PREP_INSTALAR)"; fi
exit 0
