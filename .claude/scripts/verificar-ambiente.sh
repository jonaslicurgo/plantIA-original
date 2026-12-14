#!/usr/bin/env bash
# Compatibilidade: este comando agora é fornecido pelo claude-central.
exec bash "$(dirname "$0")/../central/scripts/verificar-ambiente.sh" "$@"
