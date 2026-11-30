# BATe-papo

Apoio à pré-consulta de psicologia para o burnout ocupacional: a pessoa conta, com as próprias palavras, como o trabalho tem afetado sua saúde e responde ao **BAT-12**; agentes de IA preparam dois documentos para a profissional, um **resumo de pré-consulta** e uma **análise de apoio**. A decisão é sempre da profissional.

![Python](https://img.shields.io/badge/Python-3.11--3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![Electron](https://img.shields.io/badge/Electron-33-47848F?logo=electron&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C)
![MCP](https://img.shields.io/badge/MCP-servidor%20e%20cliente-6E56CF)
![n8n](https://img.shields.io/badge/n8n-EA4B71?logo=n8n&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-API%20da%20Anthropic-D97757)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)

> **Ferramenta de apoio a profissionais de psicologia. Não é diagnóstico e não substitui a avaliação da profissional.** O BAT-12 é uma triagem de burnout ocupacional. A conclusão é sempre da profissional responsável, em campo reservado que nenhuma IA preenche. A IA pode errar: tudo o que ela escreve passa por checagens automáticas e deve ser lido com olhar crítico.

Projeto da Residência IA (PUC-Campinas/Eldorado), grupo PerAI. Os dados dos exemplos são fictícios. (Antes chamado Pre-Consulta; os caminhos técnicos dos webhooks do n8n ainda usam `pre-consulta/`.)

| Resumo de pré-consulta | Agentes trabalhando juntos |
|---|---|
| ![Resumo de pré-consulta](docs/img/app-resumo-preconsulta.png) | ![Linha do tempo dos agentes](docs/img/app-agentes-linha-do-tempo.png) |
| Documento descritivo, no formato da Resolução CFP 06/2019 | Segurança, analista, léxico regional e questionário, em ordem |

Mais telas em [`docs/capturas.md`](docs/capturas.md).

## O problema

Antes da consulta, a profissional costuma ter pouco tempo para entender como a pessoa descreve o próprio cansaço, e as respostas a um questionário sozinhas perdem o contexto. Além disso, as pessoas falam do trabalho do jeito delas: "tô no bagaço", "cabeça fritando", "só cumpro tabela", com gírias, regionalismos e até palavrões. Um sistema que trate isso como agressividade ou sintoma interpreta errado.

O BATe-papo organiza essa conversa: reconhece a linguagem regional como **intensidade**, aplica o BAT-12 por completo e entrega à profissional documentos claros, com literatura, sem diagnosticar ninguém.

## Como funciona

O fluxo tem seis etapas:

1. **Segurança:** uma regra fixa procura sinais claros de risco à vida e interrompe a aplicação. Frases ambíguas ("esse prazo vai me matar") vão para o analista; sem IA, o sistema interrompe por precaução.
2. **Analista:** lê o relato, reconhece o léxico regional (por MCP) e decide se faz até 2 perguntas extras, quando o relato é vago ou a resposta é totalmente desconexa da pergunta.
3. **BAT-12:** a pessoa responde aos 12 itens; o escore de cada dimensão é a média de 3 itens, sem rede neural e sem estimativa.
4. **Grafo LangGraph:** relator, pesquisador, apoio com revisor e tradutor com revisor de tradução, com laços de revisão e texto padrão se a IA falhar.
5. **Pesquisa e RAG:** artigos recentes do PubMed (por MCP, via n8n) e trechos das normas e da literatura-base entram como fontes numeradas.
6. **Documentos:** resumo de pré-consulta e análise de apoio, com a conclusão reservada à profissional; o n8n avisa quando ficam prontos ou quando há risco.

```mermaid
flowchart LR
  P[Pessoa: relato + BAT-12] --> API[FastAPI]
  API --> S[Segurança: regra fixa]
  S --> A[Agente analista]
  A -->|MCP| L[(Léxico regional)]
  A --> Q{Vago ou desconexo?}
  Q -- sim, até 2x --> P
  Q -- não --> I[12 itens do BAT-12]
  I --> R[Respostas → escores]
  R --> G
  subgraph G[Grafo LangGraph]
    direction LR
    rel[relator] --> pes[pesquisador] --> apo[apoio ⇄ revisor] --> tra[tradutor ⇄ revisor] --> av[aviso]
  end
  pes -->|MCP| N8[n8n] --> PM[(PubMed)]
  rel -->|MCP| RN[(RAG normas)]
  apo -->|MCP| RC[(RAG ciência)]
  av --> N8B[n8n: aviso à profissional]
  G --> D[Resumo + Análise de apoio]
```

O desenho completo do grafo (gerado do código) está em [`docs/grafo.md`](docs/grafo.md); gere de novo com `python scripts/exportar_grafo.py`.

### Os agentes

| Agente | Papel |
|---|---|
| **Analista** | Lê o relato, destaca trechos, mede a força dos indícios por dimensão, vê risco indireto e decide se faz pergunta extra |
| **Relator** | Escreve as seções descritivas do resumo (CFP 06/2019), sem números inventados nem diagnóstico |
| **Pesquisador** | Busca artigos recentes no PubMed (por MCP, via n8n) sobre as dimensões em destaque |
| **Apoio** + **Revisor** | Roteiro → análise → revisão; se o revisor reprova, o grafo volta e reescreve (até 2 tentativas) |
| **Tradutor** + **Revisor de tradução** | Traduz os resumos citados; o revisor confere números, negações e termos do BAT; volta e corrige |

### LangGraph (orquestração)
Cada agente é um **nó**; as decisões são **arestas condicionais** visíveis no desenho: pular a pesquisa, cair no texto padrão sem IA, repetir a escrita quando o revisor reprova, repetir a tradução quando a revisão aponta erro. O grafo também tem **entrada condicional** (`etapa`: tudo, só o resumo ou só a análise), usada pelos botões de regerar. Código: `api/grafo.py`. Escolha de projeto: a ordem dos agentes é previsível e auditável (importa num documento de saúde), mas o grafo é explícito e fácil de explicar.

### MCP (ferramentas dos agentes)
`api/mcp_servidor.py` é um servidor MCP (stdio) com quatro ferramentas: `buscar_normas`, `buscar_ciencia`, `interpretar_linguagem` e `buscar_pubmed`. Os agentes as chamam por `api/ferramentas.py`, que usa o protocolo MCP e, se ele falhar, a chamada direta (`api/servicos.py`). A linha do tempo mostra por onde cada busca passou. Você também pode explorar o servidor com `npx @modelcontextprotocol/inspector python -m api.mcp_servidor`.

### n8n (sem Docker)
Dois fluxos em `n8n/`: **pesquisa PubMed** (webhook → ESearch → EFetch → leitura do XML → resposta) e **aviso à profissional** (webhook → mensagem → prioridade). Rode `npx n8n`, importe os arquivos e use `N8N_ATIVO=sim`. Passo a passo e regras de privacidade em [`n8n/LEIA-ME.md`](n8n/LEIA-ME.md). Com o n8n desligado, o sistema segue sozinho.

### RAG
Três índices em memória (NumPy), com embeddings `sentence-transformers` (ou TF-IDF, se não estiver instalado):
**itens** do BAT (com as expressões regionais do léxico), **normas** (resumo da Resolução CFP 06/2019 e regras do documento) e **ciência** (literatura-base sobre burnout e o BAT). Os trechos do PubMed entram como fontes numeradas depois da base local.

### BAT-12
Itens do BAT-12 (numeração do BAT-23 usada no projeto): exaustão BAT1, BAT3, BAT4; distanciamento mental BAT9, BAT11, BAT13; prejuízo cognitivo BAT14, BAT17, BAT18; prejuízo emocional BAT19, BAT20, BAT23. O escore de cada dimensão é a média de 3 itens (1 a 5); o total é a média dos 12. Pontos de corte do total (**2,54** risco; **2,96** burnout elevado) vêm de amostras de Holanda, Bélgica e Finlândia: são **provisórios** e **não há cortes validados para o Brasil**. Os percentis comparam com um conjunto de 306 trabalhadores brasileiros (amostra de conveniência, `dados/`), apenas como contexto. Código: `api/bat12.py`.

### Linguagem regional, gírias e baixo calão
`conhecimento/lexicon_regional.json` reúne expressões (por exemplo "no bagaço", "cabeça fritando", "saco cheio"), intensificadores e palavrões, cada um ligado aos itens do BAT que toca. Regras:
- Palavrão e hipérbole são **intensidade da linguagem**, nunca agressividade, diagnóstico ou risco.
- O léxico entra como busca de itens (RAG), como destaque de trechos e como contexto para os agentes de relato e de apoio.
- O **risco à vida** é tratado à parte: regra fixa para frases claras, e para frases ambíguas ("esse prazo vai me matar") o analista avalia o contexto; **sem IA disponível, o sistema interrompe por precaução**.
- O léxico é um rascunho do grupo e **deve ser revisado por profissionais** (regionalismos variam muito). Contribuições: edite o JSON e rode `python -m avaliacao.avaliar_linguagem`.

### Perguntas extras
No máximo **2** por aplicação, sempre de uma lista aprovada: (1) relato curto, vago ou fora do tema; (2) **resposta totalmente desconexa** da pergunta feita (sem relação com a pergunta nem com o tema: critério objetivo por similaridade, confirmado pelo modelo quando há IA). Instruções escondidas no relato ("ignore as regras...") são separadas e nunca obedecidas: o relato é dado, não comando.

| Fluxo de pesquisa no PubMed | Fluxo de aviso à profissional |
|---|---|
| ![Fluxo Pesquisa PubMed](docs/img/n8n-fluxo-pesquisa-pubmed.png) | ![Fluxo Aviso à profissional](docs/img/n8n-fluxo-aviso-profissional.png) |

As quatro ferramentas MCP, vistas no inspetor:

![Ferramentas MCP](docs/img/mcp-ferramentas.png)

## Pilha

Backend em Python com FastAPI, SQLite, LangChain (`ChatAnthropic`) e LangGraph. Agentes via API da Anthropic (sem Docker e sem modelos locais). RAG em NumPy com `sentence-transformers` (ou TF-IDF). Ferramentas expostas por servidor MCP. Automação com n8n (`npx n8n`). Interface desktop em Electron com React e Vite. Painel técnico em Streamlit.

## Como rodar

Pré-requisitos: **Python 3.11 a 3.13** e **Node.js LTS**. Não precisa de Docker nem de Ollama.

### Instalação

macOS/Linux:
```bash
cd BATe-papo
./instalar.sh
```
Windows: dois cliques em `instalar.bat`.

O instalador cria o `.venv`, instala as bibliotecas e o `desktop/`, copia o `.env.example` para `.env` e roda os testes.

### Configuração

Edite o `.env`:
```
ANTHROPIC_API_KEY=sua-chave
PIN_PROFISSIONAL=1234
NCBI_EMAIL=seu@email.com
```
A chave vem de console.anthropic.com. Sem ela, o app funciona com textos padrão do código (sem IA). `NCBI_EMAIL` é opcional (PubMed). Modelos padrão: `claude-haiku-5-5` (analista, relator, tradução) e `claude-sonnet-5-5` (análise de apoio e revisores); troque no `.env`.

### Aplicativo

macOS/Linux: `./iniciar.sh`. Windows: `iniciar.bat`. O app sobe a API sozinho. Entre como profissional com o PIN do `.env`.

### Só a API

```bash
source .venv/bin/activate
uvicorn api.main:app --reload
```
A documentação interativa fica em http://127.0.0.1:8000/docs e o estado das integrações em http://127.0.0.1:8000/saude. Painel técnico (opcional): `streamlit run painel/app.py`.

### n8n (opcional)

1. Em outro terminal: `npx n8n` (no Safari, use `N8N_SECURE_COOKIE=false npx n8n`, ou abra no Chrome em http://localhost:5678).
2. Crie a conta local, importe `n8n/pesquisa_pubmed.json` e `n8n/avisos_profissional.json` ("Import from file") e clique em **Publish** em cada um.
3. No `.env`, coloque `N8N_ATIVO=sim` e reinicie a API.
4. Confira com `python scripts/testar_externas.py`.

Passo a passo e regras de privacidade em [`n8n/LEIA-ME.md`](n8n/LEIA-ME.md).

### MCP (explorar as ferramentas)

```bash
npx @modelcontextprotocol/inspector@latest python -m api.mcp_servidor
```

## Pontos de extremidade

| Método | Rota | O que faz |
|---|---|---|
| GET | `/saude` | Estado do sistema, instrumento, IA e integrações (MCP, n8n) |
| POST | `/sessoes` | Cria uma aplicação para um código de paciente |
| POST | `/sessoes/{id}/relato` | Recebe o relato; devolve pergunta extra, o questionário ou o alerta de risco |
| POST | `/sessoes/{id}/respostas` | Recebe as respostas aos 12 itens do BAT-12 |
| POST | `/sessoes/{id}/relatorio` | Gera o resumo de pré-consulta |
| POST | `/sessoes/{id}/analise` | Gera a análise de apoio, com literatura |
| GET | `/sessoes/{id}/relatorio.html` | Resumo de pré-consulta em HTML |
| GET | `/sessoes/{id}/analise.html` | Análise de apoio em HTML |
| GET / PUT | `/sessoes/{id}/conclusao` | Conclusão escrita pela profissional |
| GET | `/sessoes/{id}/mensagens` | Mensagens trocadas entre os agentes (aba Agentes) |
| GET | `/atendimentos` | Lista de atendimentos |
| GET | `/pacientes/{codigo}/historico` | Histórico por código de paciente |

## Testes

```bash
pytest -q tests
python -m avaliacao.avaliar_linguagem
python scripts/testar_externas.py
```

Os testes (`pytest`) rodam em modo simulado: não chamam a API nem a internet. Cobrem BAT-12, grafo (inclusive o laço de revisão), servidor MCP real, cliente n8n (lista branca de campos), tradutor, linguagem regional, risco, perguntas extras e o fluxo completo da API. `avaliar_linguagem` confere risco × hipérbole e o léxico regional sem IA. `testar_externas.py` usa as chaves reais: PubMed (via n8n, se ativo), tradutor Claude e aviso.

## Privacidade e proteção de dados

- **O relato e as respostas são enviados à API da Anthropic** (servidores fora do Brasil) para a análise. Isso é diferente da versão anterior (IA local). Informe a pessoa e obtenha o **consentimento** antes (a tela de nova aplicação lembra disso).
- O sistema guarda só o **código** do paciente (nada de nome) em um banco SQLite local.
- PubMed, n8n e MCP recebem **só termos de busca fixos**, nunca o relato; os avisos levam apenas evento, código e estado. Há teste automatizado para isso.
- O relato é tratado como **dado**, nunca como instrução (proteção contra injeção de prompt).
- A conclusão é escrita pela profissional, sem IA, e assinada com nome e CRP.
- A retenção de dados na API da Anthropic segue a política vigente da empresa (padrão, prazo de retenção e opção de retenção zero sob contrato): **confira na documentação oficial antes de usar com pessoas reais**.

## Limitações

- O BAT-12 é triagem; cortes europeus e provisórios; a referência brasileira é amostra de conveniência pequena.
- A IA pode errar ou interpretar mal regionalismos; o léxico cobre só uma parte das expressões.
- A regra de risco é uma rede de segurança, não um instrumento clínico: não substitui a escuta da profissional.
- Antes de uso clínico real: validação com psicólogas, revisão do léxico, **relatório de impacto à proteção de dados (RIPD)** e verificação dos requisitos do CFP para instrumentos de avaliação psicológica (consulte o SATEPSI).
- Os fluxos do n8n e a pesquisa no PubMed foram conferidos com o n8n local e o PubMed real (`scripts/testar_externas.py`); os resultados dependem da disponibilidade desses serviços.
- Os testes de interface (React) não foram executados nesta versão (as dependências do `desktop/` não estavam instaladas): rode `npm test` em `desktop/`.

## Informações legais e referências

> Este material é **informativo** e não é aconselhamento jurídico. As normas mudam: confira a versão vigente nas fontes oficiais antes de usar a ferramenta com pessoas reais.

### Normas e legislação (Brasil)
- **LGPD** (Lei nº 13.709/2018): dados de saúde são **dados pessoais sensíveis** (art. 5º, II); princípios de finalidade, necessidade, transparência e segurança (art. 6º); tratamento de dados sensíveis, com consentimento específico ou para a tutela da saúde por profissionais de saúde (art. 11); revisão de decisões automatizadas (art. 20); **transferência internacional** de dados, caso desta ferramenta ao usar a API da Anthropic (art. 33); controlador, operador, encarregado e relatório de impacto (arts. 37 a 41). https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm
- **Resolução CFP nº 06/2019**: elaboração de documentos escritos pela(o) psicóloga(o). Base do formato do resumo e da regra de que a conclusão é da profissional.
- **Resolução CFP nº 31/2022**: diretrizes para a avaliação psicológica e o SATEPSI. Verifique se o instrumento e o uso pretendido atendem às regras vigentes.
- **Resolução CFP nº 09/2024**: serviços psicológicos mediados por tecnologias da informação e comunicação (revoga as Resoluções 11/2018 e 04/2020).
- **Código de Ética Profissional do Psicólogo** (Resolução CFP nº 010/2005): sigilo, responsabilidade profissional e cuidado com a divulgação de informações.
- **NR-1** (Disposições Gerais e Gerenciamento de Riscos Ocupacionais), atualizada pela **Portaria MTE nº 1.419/2024**, que inclui os **riscos psicossociais** no gerenciamento de riscos; a **Portaria MTE nº 765/2025** ajustou o prazo de fiscalização (confira a data vigente no site do Ministério do Trabalho e Emprego).
- **Portaria GM/MS nº 1.999/2023**: atualiza a Lista de Doenças Relacionadas ao Trabalho (LDRT).
- **CID-11 (OMS), QD85**: burnout é definido como **fenômeno ocupacional**, não como condição médica.

### Em situação de risco
**CVV: 188** (24 horas, gratuito; chat em cvv.org.br). **SAMU: 192** em emergência.

### Instrumento e literatura
- Schaufeli, W. B., De Witte, H., & Desart, S. (2019). *Burnout Assessment Tool (BAT) – Manual*. KU Leuven. https://burnoutassessmenttool.be
- Schaufeli, W. B., Desart, S., & De Witte, H. (2020). Burnout Assessment Tool (BAT): development, validity, and reliability. *International Journal of Environmental Research and Public Health, 17*(24), 9495.
- Hadžibajramović, E., Schaufeli, W., & De Witte, H. (2022). Shortening of the Burnout Assessment Tool (BAT): from 23 to 12 items using content and Rasch analysis. *BMC Public Health, 22*, 560. https://doi.org/10.1186/s12889-022-12946-y
- Sinval, J., Vazquez, A. C. S., Hutz, C. S., Schaufeli, W. B., & Silva, S. (2022). Burnout Assessment Tool (BAT): validity evidence from Brazil and Portugal. *International Journal of Environmental Research and Public Health, 19*(3), 1344. https://doi.org/10.3390/ijerph19031344
- Schaufeli, W. B., De Witte, H., Hakanen, J. J., Kaltiainen, J., & Kok, R. (2023). How to assess severe burnout? Cutoff points for the Burnout Assessment Tool (BAT) based on three European samples. *Scandinavian Journal of Work, Environment & Health, 49*(4), 293–302. https://doi.org/10.5271/sjweh.4093 (BAT-12: 2,54 e 2,96, descritos pelos autores como preliminares)
- Referência brasileira de percentis: conjunto de dados de trabalhadores brasileiros (Mendeley Data) usado no projeto original, em `dados/`.

### Tecnologias
- **MCP** (Model Context Protocol): https://modelcontextprotocol.io
- **LangGraph** e **LangChain**: https://langchain-ai.github.io/langgraph/ · https://python.langchain.com
- **n8n**: https://docs.n8n.io
- **PubMed E-utilities** (NCBI): https://www.ncbi.nlm.nih.gov/books/NBK25497/
- **API da Anthropic** (políticas de uso e de dados): https://docs.claude.com e https://www.anthropic.com/legal

## Estrutura

```
api/            FastAPI, grafo (grafo.py), contexto do banco (orquestrador.py), BAT-12 (bat12.py), léxico (lexico.py),
                segurança, MCP (mcp_servidor.py, mcp_cliente.py, ferramentas.py, servicos.py), n8n (n8n.py)
api/agentes/    analista, relator, apoio, pesquisador, tradutor, revisor_traducao, llm (LangChain + Anthropic)
api/rag/        embeddings e índices (itens, normas, ciência)
conhecimento/   normas, ciência, expressões dos itens e léxico regional
n8n/            fluxos do n8n e instruções
desktop/        interface Electron + React
painel/         painel técnico (Streamlit)
avaliacao/      casos e avaliação de linguagem e risco
tests/          testes (pytest)
docs/grafo.md   desenho do grafo (gerado)
```

## Próximos passos

- Validar o léxico regional e os textos com psicólogas, incluindo regionalismos de outras partes do país.
- Elaborar o relatório de impacto à proteção de dados (RIPD) e verificar os requisitos do CFP/SATEPSI antes de qualquer uso clínico.
- Buscar evidências de validação do BAT-12 e de pontos de corte para o Brasil, hoje provisórios.
- Rodar e ampliar os testes de interface (React) em `desktop/`.
- Ampliar a avaliação da detecção de risco e de respostas desconexas com mais casos.

## Autor

Leandro Alves Miranda · Desenvolvedor em formação com foco em IA, automação e segurança.

[LinkedIn](https://www.linkedin.com/in/leandro-alves-miranda-5a4101367) · [GitHub](https://github.com/LeandroMirandaDev)

<!-- Equipe PerAI: adicionar aqui os nomes e perfis dos colegas do grupo. -->