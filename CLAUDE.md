# SISTEMA DE ENVIO PORTO SEGURO

Sistema desktop Python/customtkinter do Grupo Fedcorp que reúne as rotinas
de geração e envio de planilhas para a Porto Seguro. O usuário (Alberto) é
o dono do produto; idioma de trabalho: **português**.

**Leia `docs/DOCUMENTACAO.md` antes de mexer no código** — tem o objetivo,
o fluxo e as pegadinhas de cada módulo. Mantenha essa documentação
atualizada a cada mudança: ela é o material dos futuros programadores.

## Regras e decisões já alinhadas (não reabrir sem o usuário pedir)

- **Estilo**: customtkinter, fontes Arial, botão de ação principal em verde,
  cada módulo é uma `CTkToplevel` aberta pelo menu (`main.py`). Comentários
  e identificadores em português. Exceção de cor: produtos não-Porto usam
  azul pastel `#7A9CC6` (hoje só o SEMPRE ODONTO) para diferenciar o tipo.
- **Conexão**: sempre via `db.conectar()` (nunca `fdb.connect` direto).
  Desde 27/08/2026 segue o modelo do **FedHub-Backend** (repo privado
  `Fedcorp-Desenvolvimentos/FedHub-Backend`): credenciais no `.env`
  (variáveis `FB_*`, mesmos nomes do FedHub; nunca commitar) e pool de
  conexões em `db.py` (um pool por charset). Os módulos não devem depender
  de detalhes da conexão. Firebird 2.5 em 192.168.0.6, `FATURA.GDB`.
  Charset: Vida usa ASCII (comportamento herdado validado), Porto
  Assistência usa WIN1252.
- **Rumo web**: decisão de 27/08/2026 — todos os módulos (inclusive os
  placeholders Dental) migrarão para o FedHub-Backend como módulo FastAPI,
  com página simples servida pelo próprio backend. Este desktop continua
  em uso até a versão web ser validada.
- **SUBGRUPOS DE VIDA**: lógica migrada intacta de
  `U:\--2021\02-gerador_planilhas_firebird\main.py` — não "melhorar" queries
  nem fluxo sem o usuário pedir.
- **PORTO ASSISTÊNCIA**: desde 19/11/2026 gera UM arquivo **CSV** no layout
  enviado pela Porto (`status;codigoPlano;inicioVigencia;finalVigencia;
  tipoDocumento;documento;cpfCnpj;nome;nomeSocial`, `;` e Windows-1252),
  nome `relacaoenvioportoMMYYYY.csv` (sem espaços nem traços — exigência da
  Porto), status sempre `A`, vigência de 1 ano. As queries continuam as
  mesmas (`queries/*.sql`, parâmetro `:inivig`); só NOME e CPF_CNPJ são
  usados. O .xlsx de três abas é histórico (os nomes das abas, com os
  espaços originais, ficaram só como rótulo em `PRODUTOS`). Ver
  DOCUMENTACAO.md §5.
- **Datas**: calendários abrem pré-configurados com o **dia 01 do mês
  anterior** (padrão de vigência), sempre editáveis.
- **SFTP Porto**: o DNS da rede local NÃO resolve `sftp.portoseguro.com.br`;
  o código usa fallback pelo IP (config.py). Upload sempre com `.part` +
  verificação de tamanho + rename; o rename é repetido por até 3 min
  quando o servidor responde "Resource busy / in progress" (13/11/2026), e
  um `.part` completo que sobrou é só renomeado no próximo envio.
  Nunca enviar arquivo de teste para
  `/Porto/Remessa` sem o usuário confirmar — tudo que cai lá pode ser
  processado pela seguradora.
- **GERA PORTO DENTAL**: implementado em 27/08/2026 — fluxo de DUAS etapas
  obrigatórias: consultar (query 1, :inivig → log + total de vidas) libera
  o botão de gerar (query 2 alimentada pelas faturas da query 1 via
  marcador :faturas). Planilha `portodental-MMYYYY.xlsx` no formato exato
  da query 2. Queries reais em `queries/portodental_*.sql` (instaladas e
  testadas em 27/08/2026). Ver DOCUMENTACAO.md §7.
- **GERAR DENTAL SEMPRE ODONTO**: implementado em 28/08/2026 como clone
  parametrizado do Porto Dental (subclasse trocando atributos de classe):
  `tipo_dental = 'S'` na query 1, nome SEMPRE ODONTO no título/aba/arquivo
  (`sempreodonto-MMYYYY.xlsx`). Não há mais módulos placeholder no menu.

- **ROBÔ DE VIDA** (07/10/2026): botão roxo em SUBGRUPOS DE VIDA agenda a
  geração de todos os subgrupos via `after()` + thread + `queue`; a thread
  nunca toca em widgets nem chama `self.after()`. Exige o programa aberto.
  TEMP_RELATORIO_VIDA* são compartilhadas: ninguém usa Vida enquanto roda.
- **COBERTURA PROVISÓRIA** (09/10/2026): só no subgrupo 1317377 (constante
  `SUBGRUPOS_COB_PROV`), fatura temporária 99 em VIDA_COBERTURA_PROV /
  VIDA_SEGURADOS_MOV / VIDA_SEGURADO_FIN, procedure GERA_REL_PLA_SISTEMA99,
  tudo numa transação única com limpeza igual ao Delphi; **nunca pode
  sobrar 99 no banco**. MOV com STATUS 'C' não é marcado (trigger AU0).
  Linhas 99 saem em amarelo na coluna FATURA. Lacunas em DOCUMENTACAO §4.
  Falha na procedure 99 não derruba o subgrupo (sai sem provisórios +
  aviso). Procedure corrigida no banco em 03/11/2026 (COBERTURA e BAIRRO
  varchar 30→50); `queries/alter_gera_rel_pla_sistema99.sql` guarda a
  versão aplicada e nunca é executado pelo sistema.
- **ATUALIZAÇÃO DE SUBPORTO NA ENTRADA** (03/12/2026): ao abrir SUBGRUPOS
  DE VIDA (desktop e web), `modulos/atualiza_subporto.py` roda o script
  `queries/atualiza_subporto.sql` (UPDATEs de APOLICES.SUBPORTO por
  apólice/administradora, antes rodado à mão) numa transação única. Só
  aceita `UPDATE APOLICES`; comentários são descartados; a ordem do arquivo
  vale (o último UPDATE ganha). Falha avisa e a tela abre mesmo assim. Para
  mudar as regras, trocar o conteúdo do .sql (mesmo nome).
- **CHECAGEM DE INCONSISTÊNCIAS** (03/11/2026): antes da geração manual de
  Vida, apólices do subgrupo sem SUBPORTO na vigência são listadas e o
  usuário decide continuar ou não. O robô agendado NÃO faz a checagem.
- **GERAR ARQUIVO FUNERAL** (03/11/2026): coberturas identificadas pelo
  NOME em COBERTURAS contendo FUNERAL ou CERIMONIAL (lista dinâmica);
  faturas ramo V ativas na vigência; sem CPF repetido; colunas
  administradora, apólice, nome, CPF, nascimento. Query `queries/funeral.sql`.
- **CRITÉRIO DE VIGÊNCIA** (03/11/2026, todos os geradores): entra o que
  tem vigência em curso contendo a data informada, além do que começa
  nela (apólices anuais / N MESES). Sempre superconjunto do critério
  antigo; ver DOCUMENTACAO §7c antes de mexer em qualquer query.
- **Manuais**: `docs/MANUAL-OPERACAO.md` (usuário) e
  `docs/MANUAL-INSTALACAO.md` (replicar ambiente) — manter junto com a
  DOCUMENTACAO.md a cada mudança.
- **Agentes especialistas**: registram cada análise em
  `docs/equipe/DIARIO.md`; o dba é somente leitura por padrão.

- **BRANCHES** (03/11/2026): `main` = versão desktop em uso
  (`U:\--2021-EnvioPorto`); `web-render` = versão web (FastAPI) em
  pasta própria `U:\--2021-EnvioPorto-web`, deploy no Render via
  Docker + `render.yaml` (ver `docs/DEPLOY-RENDER.md`). Correções de
  negócio nascem na `main` e são trazidas para a `web-render` com
  `git merge main`; a lógica de Vida vive em `modulos/gerador_vida.py`,
  usado pelas duas telas.
- **LOGIN WEB**: dois usuários fixos em `WEB_USUARIOS`, senha em
  `WEB_SENHA` (.env local / Environment do Render). Sem cadastro em banco.

## Como rodar / testar

```
python main.py
```

Testes unitários: `python -m unittest discover -s tests` (sem banco).
Web local: `uvicorn web.app:app --reload --port 8000` (branch web-render).
Integração com o Firebird real: definir `PORTO_TESTE_INTEGRACAO=1` antes.

Testes de geração sem dados reais: apontar as queries para `RDB$RELATIONS`
com CAST + aliases (ver histórico) ou usar limite pequeno (5 linhas) com as
queries reais — leitura é inofensiva; o que não pode é enviar ao SFTP.
