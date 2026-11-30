# BATe-papo · apoio a profissionais de psicologia (BAT-12)

_(antes chamado Pre-Consulta; por compatibilidade, os caminhos técnicos dos webhooks do n8n ainda usam `pre-consulta/`)_

**Ferramenta de apoio a profissionais de psicologia** (e de outras áreas da saúde). Antes da consulta, a pessoa conta com as próprias palavras como o trabalho tem afetado sua saúde e responde ao **BAT-12**. Um conjunto de agentes de IA lê o relato, reconhece a linguagem regional e coloquial, calcula os escores, e prepara dois documentos para a profissional: um **resumo de pré-consulta** (descritivo, seguindo a Resolução CFP 06/2019) e uma **análise de apoio** (hipóteses e perguntas para a consulta, com literatura).

> **Não é diagnóstico e não substitui a avaliação da profissional.** O BAT-12 é uma triagem de burnout ocupacional. A conclusão é sempre da profissional responsável, em campo reservado que nenhuma IA preenche. A IA pode errar: tudo o que ela escreve passa por checagens automáticas e deve ser lido com olhar crítico.

Projeto da Residência IA (PUC-Campinas/Eldorado), grupo PerAI. Roda no computador da profissional, **sem Docker e sem modelos locais**: usa a API da Anthropic para os agentes.

## O que mudou na versão 4.0

| Antes (3.x) | Agora (4.0) |
|---|---|
| 8 itens escolhidos + rede neural com máscara estimando 4 escores | **BAT-12 aplicado por completo** (12 itens fixos, 3 por dimensão); escore = média dos itens. Sem rede neural, sem estimativa |
| Orquestrador em código (`if`s) | **LangGraph**: grafo com nós, arestas condicionais e dois laços de revisão |
| Ferramentas chamadas direto | **MCP**: RAG, léxico regional e PubMed expostos como ferramentas de um servidor MCP |
| API Google Translate | **Agente tradutor (Claude)** + agente revisor de tradução |
| PubMed direto | PubMed **via n8n** (fluxo visual), com plano B direto |
| Ollama (IA local) | **API da Anthropic** (LangChain `ChatAnthropic`) |
| — | **Análise de linguagem regional, gírias e baixo calão** (léxico + RAG) |
| Pergunta extra só se o relato fosse vago | Também se a resposta for **totalmente desconexa** da pergunta |

## Como funciona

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

## Instalação e uso

Pré-requisitos: **Python 3.11 a 3.13** e **Node.js LTS**. Não precisa de Docker nem de Ollama.

1. **Windows:** dois cliques em `instalar.bat`; depois `iniciar.bat`. **macOS/Linux:** `./instalar.sh`; depois `./iniciar.sh`.
2. Edite o `.env` (copie de `.env.example`): informe `ANTHROPIC_API_KEY` (console.anthropic.com), o `PIN_PROFISSIONAL` e, se quiser, `NCBI_EMAIL`. Sem a chave, o app funciona com textos padrão do código (sem IA).
3. (Opcional) n8n: `npx n8n`, importe `n8n/*.json`, publique e use `N8N_ATIVO=sim`.

Só a API: `uvicorn api.main:app --reload` (documentação em http://127.0.0.1:8000/docs). Painel técnico: `streamlit run painel/app.py`.

Modelos padrão: `claude-haiku-5-5` (analista, relator, tradução) e `claude-sonnet-5-5` (análise de apoio e revisores); troque no `.env`.

## Testes

```bash
pytest -q tests                       # 53 testes, em modo simulado: não chamam a API nem a internet
python -m avaliacao.avaliar_linguagem # risco × hipérbole e léxico regional, sem IA
python scripts/testar_externas.py     # com chaves reais: PubMed (via n8n, se ativo), tradutor Claude, aviso
```

Os testes cobrem BAT-12, grafo (inclusive o laço de revisão), servidor MCP real, cliente n8n (lista branca de campos), tradutor, linguagem regional, risco, perguntas extras e o fluxo completo da API.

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
- O fluxo de pesquisa do n8n foi testado com um PubMed simulado (o PubMed real não era acessível no ambiente de desenvolvimento): rode `scripts/testar_externas.py` na sua máquina.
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
