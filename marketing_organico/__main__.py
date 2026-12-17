"""Linha de comando: python -m marketing_organico <comando>. Padrão: modo simulação."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta

from .config import BRASILIA, Config
from .orquestrador import FRASE_ATIVACAO, Central


def _dia(texto):
    if texto in (None, "hoje"):
        return datetime.now(BRASILIA).date()
    if texto == "amanha":
        return datetime.now(BRASILIA).date() + timedelta(days=1)
    return date.fromisoformat(texto)


def _fotos(args):
    """Banco de fotos: não depende da Central nem das redes sociais; nunca publica nada."""
    from pathlib import Path

    from .banco_imagens import BancoFotos, ErroFotos
    banco = BancoFotos.from_env()
    try:
        if args.acao == "status":
            saida = {"configurado": banco.configurado, "modo": "cofre de rede" if banco.proxy else "variável de ambiente",
                     "limite": "50/h (demonstração) ou 5.000/h (produção)"}
        elif args.acao == "buscar":
            fotos = banco.buscar(" ".join(args.termos), None if args.orientacao == "qualquer" else args.orientacao,
                                 args.cor, args.quantidade)
            saida = {"limite_restante": banco.limite_restante,
                     "fotos": [{"id": f.id, "descricao": f.descricao, "autor": f.autor, "dimensoes": f"{f.largura}x{f.altura}",
                                "cor": f.cor, "pagina": f.pagina, "previa": f.url_regular} for f in fotos]}
        else:
            destino = Path(args.destino or banco.cache / "fotos")
            saida = {"arquivos": [str(banco.baixar(i, destino, args.largura)) for i in args.termos],
                     "manifesto": str(destino / "LICENCAS-FOTOS.json"), "limite_restante": banco.limite_restante}
    except ErroFotos as e:
        print(json.dumps({"erro": e.tipo, "mensagem": str(e)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(saida, ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="marketing_organico", description=__doc__)
    sub = p.add_subparsers(dest="comando", required=True)
    pl = sub.add_parser("planejar", help="pesquisa, copy, mídia e revisão de um ou mais dias")
    pl.add_argument("--dia", default="amanha")
    pl.add_argument("--dias", type=int, default=1)
    sub.add_parser("publicar", help="processa a fila (simulação, ou real se autorizado)")
    sub.add_parser("verificar", help="confere token, permissões, IDs e contas (somente leitura)")
    tk = sub.add_parser("token", help="monitora validade e permissões dos tokens, separadamente por rede")
    tk.add_argument("--rede", choices=("instagram", "facebook"))
    rn = sub.add_parser("renovar-token", help="renovação oficial do token (Instagram: refresh; Facebook: token de Página)")
    rn.add_argument("--rede", choices=("instagram", "facebook"), default="instagram")
    sub.add_parser("rotina-tokens", help="diária: renova o token do Instagram perto do vencimento e monitora as redes")
    au = sub.add_parser("autorizar", help="PROPRIETÁRIO: gera o link oficial de autorização da Meta")
    au.add_argument("--rede", choices=("instagram", "facebook"), required=True)
    ca = sub.add_parser("concluir-autorizacao", help="PROPRIETÁRIO: cola o código e o state devolvidos pela Meta")
    ca.add_argument("--rede", choices=("instagram", "facebook"), required=True)
    gt = sub.add_parser("guardar-token", help="PROPRIETÁRIO: guarda no cofre 0600 o token gerado no painel do app")
    gt.add_argument("--rede", choices=("instagram",), default="instagram")
    sub.add_parser("relatorio", help="relatório de desempenho por rede e formato")
    sub.add_parser("metricas", help="coleta métricas das publicações")
    pn = sub.add_parser("painel", help="gera o painel HTML (calendário, fila, métricas)")
    pn.add_argument("--saida")
    ap = sub.add_parser("aprovar", help="aprova um conteúdo revisado")
    ap.add_argument("id")
    ap.add_argument("--por", required=True)
    rj = sub.add_parser("rejeitar")
    rj.add_argument("id")
    rj.add_argument("--por", required=True)
    rj.add_argument("--motivo", required=True)
    sub.add_parser("fila", help="lista a fila")
    sub.add_parser("auditoria", help="últimos registros de auditoria")
    at = sub.add_parser("ativar", help="SOMENTE O PROPRIETÁRIO: libera a publicação real")
    at.add_argument("--por", required=True)
    at.add_argument("--autoaprovar", action="store_true")
    de = sub.add_parser("desativar", help="interrompe a publicação real imediatamente")
    de.add_argument("--por", required=True)
    fo = sub.add_parser("fotos", help="banco de fotos licenciadas (API oficial gratuita): status, buscar, baixar")
    fo.add_argument("acao", choices=("status", "buscar", "baixar"))
    fo.add_argument("termos", nargs="*", help="buscar: palavras da busca; baixar: IDs das fotos")
    fo.add_argument("--orientacao", default="portrait", choices=("portrait", "landscape", "squarish", "qualquer"))
    fo.add_argument("--cor", default=None)
    fo.add_argument("--quantidade", type=int, default=20)
    fo.add_argument("--destino", default=None)
    fo.add_argument("--largura", type=int, default=2160)
    args = p.parse_args(argv)

    if args.comando == "fotos":
        return _fotos(args)
    central = Central(Config.from_env())
    saida = None
    if args.comando == "planejar":
        inicio = _dia(args.dia)
        saida = [central.planejar(inicio + timedelta(days=i)) for i in range(max(1, args.dias))]
    elif args.comando == "publicar":
        saida = central.publicar()
    elif args.comando == "verificar":
        saida = central.verificar()
    elif args.comando == "token":
        saida = central.monitorar_token(args.rede)
    elif args.comando == "renovar-token":
        saida = central.renovar_token(args.rede)
    elif args.comando == "rotina-tokens":
        saida = central.rotina_tokens()
    elif args.comando == "autorizar":
        saida = {"abra_no_seu_navegador": central.iniciar_oauth(args.rede),
                 "depois": f"python -m marketing_organico concluir-autorizacao --rede {args.rede}"}
    elif args.comando == "concluir-autorizacao":
        if not sys.stdin.isatty():
            raise SystemExit("execute no seu terminal: o código não pode vir de arquivo nem de histórico")
        import getpass
        # Lidos sem eco: o código e o state não aparecem na tela, no histórico do shell nem em logs.
        codigo = getpass.getpass("Código (parâmetro code= do endereço de retorno): ").strip().removesuffix("#_")
        estado = getpass.getpass("State (parâmetro state= do endereço de retorno): ").strip()
        saida = central.concluir_oauth(args.rede, codigo, estado)
    elif args.comando == "guardar-token":
        if not sys.stdin.isatty():
            raise SystemExit("execute no seu terminal: o token não pode vir de arquivo nem de histórico")
        import getpass
        token = getpass.getpass("Token do Instagram (não aparece na tela): ").strip()
        saida = central.guardar_token(args.rede, token)
    elif args.comando == "relatorio":
        saida = central.relatorio()
    elif args.comando == "metricas":
        saida = central.coletar_metricas()
    elif args.comando == "painel":
        saida = str(central.gerar_painel(args.saida and __import__("pathlib").Path(args.saida)))
    elif args.comando == "aprovar":
        central.aprovar(args.id, args.por)
        saida = "aprovado e enfileirado"
    elif args.comando == "rejeitar":
        central.rejeitar(args.id, args.por, args.motivo)
        saida = "rejeitado"
    elif args.comando == "fila":
        saida = [{k: p[k] for k in ("id", "conteudo_id", "rede", "status", "agendado_para", "tentativas", "erro")}
                 for p in central.db.publicacoes()]
    elif args.comando == "auditoria":
        saida = central.db.auditoria(50)
    elif args.comando == "ativar":
        print(f"Publicação REAL no Instagram e na Página do Facebook.\nDigite exatamente: {FRASE_ATIVACAO}")
        frase = input("> ") if sys.stdin.isatty() else ""
        central.ativar(args.por, frase, sys.stdin.isatty() and sys.stdout.isatty(), args.autoaprovar)
        saida = "publicação real ativada"
    elif args.comando == "desativar":
        central.desativar(args.por)
        saida = "publicação real desativada"
    print(json.dumps(saida, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
