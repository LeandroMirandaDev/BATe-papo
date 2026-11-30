# Capturas de tela

Telas do BATe-papo em funcionamento (dados fictícios; relato de teste).

## Aplicativo (profissional)

**Resumo de pré-consulta**, com o aviso de que não é documento psicológico nem diagnóstico:

![Resumo de pré-consulta](img/app-resumo-preconsulta.png)

**Agentes trabalhando juntos** (segurança → analista → léxico regional → questionário). O léxico reconhece gírias e baixo calão como intensidade, nunca como risco:

![Linha do tempo dos agentes](img/app-agentes-linha-do-tempo.png)

## MCP (inspetor)

Servidor MCP do projeto conectado por stdio (o identificador interno `pre-consulta` foi mantido):

![Servidor MCP conectado](img/mcp-servidor-conectado.png)

As quatro ferramentas expostas (`buscar_normas`, `buscar_ciencia`, `interpretar_linguagem`, `buscar_pubmed`):

![Ferramentas MCP](img/mcp-ferramentas.png)

Chamada de `buscar_ciencia`, com trechos da literatura-base e a similaridade de cada um:

![Resultado de buscar_ciencia](img/mcp-buscar-ciencia-resultado.png)

## n8n

Fluxo de pesquisa no PubMed (webhook → ESearch → EFetch → mapeamento dos artigos):

![Fluxo Pesquisa PubMed](img/n8n-fluxo-pesquisa-pubmed.png)

Fluxo de aviso à profissional (marca prioridade alta quando há sinal de risco):

![Fluxo Aviso à profissional](img/n8n-fluxo-aviso-profissional.png)
