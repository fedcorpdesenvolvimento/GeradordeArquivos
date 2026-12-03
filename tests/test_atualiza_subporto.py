"""Testes da atualização de SUBPORTO na entrada de Vida (sem banco)."""
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("FB_HOST", "x"); os.environ.setdefault("FB_DATABASE", "x")
os.environ.setdefault("FB_USER", "x"); os.environ.setdefault("FB_PASSWORD", "x")
os.environ.setdefault("SFTP_USER", "x"); os.environ.setdefault("SFTP_PASSWORD", "x")

from modulos import atualiza_subporto as asp  # noqa: E402

CONFLITO = RuntimeError("('Error while executing SQL statement:\\n- SQLCODE: -913\\n- deadlock\\n"
                        "- update conflicts with concurrent update', -913, 335544336)")


def _arquivo(texto):
    f = tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False, encoding="cp1252")
    f.write(texto); f.close()
    return f.name


class CarregarTests(unittest.TestCase):
    def test_comentarios_acentos_e_ponto_e_virgula_faltando(self):
        texto = ("update apolices ap set ap.subporto = '1' where ap.apolice in ('301','111');\n"
                 "/* cipa corretora */\n"
                 "update apolices ap set ap.subporto = '2' where ap.apolice = '4802' and ap.seq = 3 ;\n"
                 "UPDATE APOLICES APO SET APO.subporto = '3' WHERE APO.apolice = '4803' AND APO.administradora = '0000000756'\n"
                 "\n/* SÃO PAULO */\n"
                 "UPDATE APOLICES APO SET APO.subporto = '4' WHERE APO.apolice in ('4803','6800')\n"
                 "AND APO.ADMINISTRADORA in ('0000002130','0000006834')\n"
                 "\n-- fim\nupdate apolices ap set ap.subporto = '5' where ap.apolice = 'X'; /* g */\n")
        cmds = asp.carregar_comandos(_arquivo(texto))
        self.assertEqual(len(cmds), 5)
        self.assertTrue(all(c.lower().startswith("update apolices") for c in cmds))
        self.assertNotIn("/*", " ".join(cmds)); self.assertNotIn("--", " ".join(cmds))
        self.assertEqual(cmds[3], "UPDATE APOLICES APO SET APO.subporto = '4' WHERE APO.apolice in ('4803','6800') "
                                  "AND APO.ADMINISTRADORA in ('0000002130','0000006834')")
        self.assertTrue(all(ord(ch) < 128 for c in cmds for ch in c))   # conexão ASCII de Vida

    def test_recusa_qualquer_coisa_que_nao_seja_update_apolices(self):
        for ruim in ("delete from apolices;", "update faturas set x = 1;", "drop table apolices;",
                     "update apolices set subporto='1'; select 1 from rdb$database;"):
            with self.assertRaises(ValueError):
                asp.carregar_comandos(_arquivo(ruim))

    def test_arquivo_real_do_projeto_e_valido(self):
        cmds = asp.carregar_comandos()
        self.assertGreater(len(cmds), 200)
        self.assertTrue(all(c.lower().startswith("update apolices") for c in cmds))


class ExecutarTests(unittest.TestCase):
    def _conn(self, rowcounts=None, falha_em=None, conflitos=None):
        """conflitos: {indice_do_comando: quantas vezes dá -913 antes de passar}"""
        conn = mock.Mock(spec=["cursor", "commit", "rollback", "close"])
        cur = mock.Mock()
        conn.cursor.return_value = cur
        chamadas = []
        restantes = dict(conflitos or {})

        def execute(cmd):
            chamadas.append(cmd)
            idx = CMDS.index(cmd) + 1 if cmd in CMDS else len(chamadas)
            if falha_em is not None and len(chamadas) == falha_em:
                raise RuntimeError("boom")
            if restantes.get(idx, 0) > 0:
                restantes[idx] -= 1
                raise CONFLITO
            cur.rowcount = (rowcounts or {}).get(idx, 0)
        cur.execute.side_effect = execute
        return conn, cur, chamadas

    def test_executa_na_ordem_soma_linhas_e_comita(self):
        conn, cur, chamadas = self._conn(rowcounts={1: 3, 2: 0, 3: 7})
        self.assertEqual(asp.executar(conn, CMDS, dormir=lambda s: None), (3, 10, []))
        self.assertEqual(chamadas, CMDS)
        conn.commit.assert_called_once(); conn.rollback.assert_not_called()

    def test_conflito_passageiro_e_repetido_e_passa(self):
        pausas = []
        conn, cur, chamadas = self._conn(rowcounts={2: 5}, conflitos={2: 2})
        n_cmd, linhas, pulados = asp.executar(conn, CMDS, dormir=pausas.append)
        self.assertEqual((n_cmd, linhas, pulados), (3, 5, []))
        self.assertEqual(chamadas.count(CMDS[1]), 3)       # 2 conflitos + 1 sucesso
        self.assertEqual(pausas, [asp.PAUSA_CONFLITO_S] * 2)
        conn.commit.assert_called_once()

    def test_conflito_persistente_pula_o_comando_e_grava_o_resto(self):
        conn, cur, chamadas = self._conn(rowcounts={1: 1, 3: 1}, conflitos={2: 99})
        n_cmd, linhas, pulados = asp.executar(conn, CMDS, dormir=lambda s: None)
        self.assertEqual((n_cmd, linhas), (3, 2))
        self.assertEqual(pulados, [CMDS[1]])
        self.assertEqual(chamadas.count(CMDS[1]), asp.TENTATIVAS_CONFLITO)
        conn.commit.assert_called_once(); conn.rollback.assert_not_called()
        self.assertIn("ATENÇÃO: 1 comando(s) pulado(s)", asp.resumo((n_cmd, linhas, pulados)))
        self.assertTrue(asp.houve_pulados((n_cmd, linhas, pulados)))

    def test_erro_que_nao_e_conflito_faz_rollback_e_sobe(self):
        conn, cur, chamadas = self._conn(falha_em=2)
        with self.assertRaises(RuntimeError):
            asp.executar(conn, CMDS, dormir=lambda s: None)
        self.assertEqual(len(chamadas), 2)
        conn.rollback.assert_called_once(); conn.commit.assert_not_called()

    def test_atualizar_abre_e_fecha_a_conexao(self):
        conn, cur, chamadas = self._conn()
        with mock.patch.object(asp.db, "conectar", return_value=conn), \
             mock.patch.object(asp, "carregar_comandos", return_value=[CMDS[0]]):
            self.assertEqual(asp.atualizar(), (1, 0, []))
        conn.close.assert_called_once()
        self.assertIn("1 comandos", asp.resumo((1, 0, [])))
        self.assertFalse(asp.houve_pulados((1, 0, [])))


CMDS = ["update apolices set subporto='1' where apolice='A'",
        "update apolices set subporto='2' where apolice='B'",
        "update apolices set subporto='3' where apolice='C'"]


if __name__ == "__main__":
    unittest.main()
