# -*- coding: utf-8 -*-
"""Atualização do SUBPORTO das apólices na entrada de SUBGRUPOS DE VIDA.

Pedido do usuário em 03/12/2026: o script de UPDATEs que amarra cada
apólice/administradora ao seu subgrupo Porto (queries/atualiza_subporto.sql,
antes rodado à mão) passa a rodar toda vez que a opção SUBGRUPOS DE VIDA é
aberta — desktop e web —, para diminuir ao máximo o risco de alguma
administradora ficar fora da relação.

Regras de segurança deste módulo:
- só executa comandos que começam com UPDATE APOLICES; qualquer outra coisa
  no arquivo (DELETE, DROP, INSERT...) faz a execução inteira ser recusada;
- comentários /* */ e -- são descartados (o arquivo tem acentos neles e a
  conexão de Vida é ASCII);
- comandos sem ';' no fim são aceitos: um novo UPDATE no começo da linha
  também separa comandos;
- tudo numa transação só, com commit no fim; erro inesperado faz rollback;
- a ordem do arquivo é respeitada — o último UPDATE que atinge uma apólice
  é o que vale.

Concorrência (descoberto no primeiro uso, 03/12/2026): o sistema Delphi
mantém transações abertas enquanto alguém edita uma apólice, e aí o UPDATE
daquela linha devolve -913 "update conflicts with concurrent update" (ou
"lock conflict"). Para a tela não ficar pendurada esperando o outro usuário,
a transação é aberta em NO WAIT (quando o driver é o fdb); o comando em
conflito é repetido algumas vezes com pausa e, se continuar bloqueado, é
PULADO e listado no resultado — os demais seguem e são gravados. Quem pulou
aparece no aviso da tela para o usuário decidir (rodar de novo depois).

Para atualizar as regras, basta trocar o conteúdo de
queries/atualiza_subporto.sql (mesmo nome de arquivo).
"""
import os
import re
import time

import db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARQUIVO = os.path.join(BASE_DIR, "queries", "atualiza_subporto.sql")

_INICIO_PERMITIDO = re.compile(r"^\s*update\s+apolices\b", re.IGNORECASE)
TENTATIVAS_CONFLITO = 3
PAUSA_CONFLITO_S = 2


def _sem_comentarios(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"--[^\n]*", " ", sql)


def carregar_comandos(caminho: str = ARQUIVO) -> list[str]:
    """Lê o arquivo (Windows-1252) e devolve os UPDATEs na ordem, limpos.
    Levanta ValueError se houver qualquer comando que não seja UPDATE APOLICES."""
    with open(caminho, "r", encoding="cp1252") as f:
        texto = _sem_comentarios(f.read())
    partes = re.split(r";|\n(?=\s*update\b)", texto, flags=re.IGNORECASE)
    comandos = [" ".join(p.split()) for p in partes if p.strip()]
    estranhos = [c for c in comandos if not _INICIO_PERMITIDO.match(c)]
    if estranhos:
        raise ValueError(
            f"{os.path.basename(caminho)} contém {len(estranhos)} comando(s) que não são "
            f"UPDATE APOLICES — nada foi executado. Primeiro: {estranhos[0][:80]!r}")
    return comandos


def e_conflito(erro: Exception) -> bool:
    """-913 do Firebird: deadlock / update conflicts / lock conflict."""
    msg = str(erro).lower()
    return "-913" in msg or "conflict" in msg or "deadlock" in msg


def _abrir_transacao_sem_espera(conn) -> None:
    """Com o fdb, abre a transação em NO WAIT (lock conflict volta na hora em
    vez de esperar o outro usuário terminar a edição). Outros drivers ficam
    no padrão deles."""
    try:
        import fdb
        real = getattr(conn, "_conn", conn)
        if isinstance(real, fdb.Connection):
            tpb = bytes([fdb.isc_tpb_version3, fdb.isc_tpb_write, fdb.isc_tpb_nowait,
                         fdb.isc_tpb_read_committed, fdb.isc_tpb_rec_version])
            conn.begin(tpb=tpb)
    except Exception:  # noqa: BLE001 - sem NO WAIT ainda funciona, só espera mais
        pass


def executar(conn, comandos=None, log=None, dormir=time.sleep,
             tentativas=TENTATIVAS_CONFLITO, pausa=PAUSA_CONFLITO_S) -> tuple[int, int, list]:
    """Roda os comandos na conexão dada, numa transação só.
    Devolve (quantidade_de_comandos, linhas_afetadas, comandos_pulados).
    Conflito de concorrência (-913) é repetido `tentativas` vezes com `pausa`;
    persistindo, o comando é pulado e vai para a lista. Qualquer outro erro
    faz rollback e sobe."""
    comandos = carregar_comandos() if comandos is None else comandos
    _abrir_transacao_sem_espera(conn)
    cur = conn.cursor()
    linhas = 0
    pulados = []
    try:
        for i, cmd in enumerate(comandos, 1):
            for tentativa in range(1, tentativas + 1):
                try:
                    cur.execute(cmd)
                    n = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
                    linhas += n
                    if log and n:
                        log(f"  [{i}/{len(comandos)}] {n} apólice(s): {cmd[:90]}")
                    break
                except Exception as e:  # noqa: BLE001 - decide abaixo se é conflito
                    if not e_conflito(e):
                        raise
                    if tentativa < tentativas:
                        if log:
                            log(f"  [{i}/{len(comandos)}] em edição por outro usuário; "
                                f"tentativa {tentativa}/{tentativas} em {pausa}s")
                        dormir(pausa)
                    else:
                        pulados.append(cmd)
                        if log:
                            log(f"  [{i}/{len(comandos)}] PULADO (conflito persistente): {cmd[:90]}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        try:
            cur.close()
        except Exception:
            pass
    return len(comandos), linhas, pulados


def atualizar(log=None, **kw) -> tuple[int, int, list]:
    """Abre a conexão padrão, executa e fecha. Mesmo retorno de executar()."""
    conn = db.conectar()
    try:
        return executar(conn, log=log, **kw)
    finally:
        conn.close()


def resumo(resultado) -> str:
    n_cmd, n_linhas, pulados = resultado
    texto = (f"SUBPORTO das apólices atualizado na entrada: {n_cmd} comandos, "
             f"{n_linhas} apólice(s) alterada(s).")
    if pulados:
        texto += (f" ATENÇÃO: {len(pulados)} comando(s) pulado(s) porque a apólice estava em "
                  f"edição por outro usuário — feche a tela e abra de novo mais tarde. "
                  f"Primeiro: {pulados[0][:100]}")
    return texto


def houve_pulados(resultado) -> bool:
    return bool(resultado[2])
