# Fluxos do n8n (automação local, sem Docker)

O n8n roda direto no computador, com Node.js: `npx n8n` (abre em http://localhost:5678). Não precisa de Docker.
O sistema funciona sem o n8n; com ele, ganha dois fluxos visuais que você pode abrir, ler e alterar no editor.

| Arquivo | O que faz | Quem chama |
|---|---|---|
| `pesquisa_pubmed.json` | Webhook `POST /webhook/pre-consulta/pesquisa-pubmed`: recebe só termos de busca em inglês, consulta o PubMed (ESearch → EFetch), lê o XML e devolve os artigos (título, resumo, revista, ano, autores, tipo). | Agente pesquisador, pela ferramenta MCP `buscar_pubmed` |
| `avisos_profissional.json` | Webhook `POST /webhook/pre-consulta/aviso-profissional`: recebe evento, código do paciente e estado, monta a mensagem e marca a prioridade (alta para risco). Entregue o aviso ligando um nó de e-mail, Telegram ou Slack. | Orquestrador (grafo), ao terminar os documentos ou ao detectar risco |

## Como ligar
1. `npx n8n` e abra http://localhost:5678 (crie a conta local na primeira vez).
2. Menu **Workflows → Import from file** e importe os dois arquivos desta pasta.
3. Em cada fluxo, clique em **Publish** (ativar). Os endereços acima passam a valer (e não `/webhook-test/`).
4. No `.env` do projeto: `N8N_ATIVO=sim` (e, se mudou a porta, `N8N_URL=http://localhost:PORTA`).
5. Teste: `python scripts/testar_externas.py`.

Por linha de comando (opcional): `n8n import:workflow --input=n8n/pesquisa_pubmed.json` e `n8n publish:workflow --id=<id>`
(em versões 1.x, `n8n update:workflow --id=<id> --active=true`); reinicie o n8n depois.

## Privacidade (regra do projeto)
- O que o sistema envia ao n8n é montado campo a campo (lista branca em `api/n8n.py`): termos de busca fixos e, nos avisos, evento, código do paciente e estado. **Nunca o relato, nunca o nome.**
- Os dois fluxos repetem a validação por lista branca no primeiro nó (Code), então um erro do chamador não vaza texto livre.
- Se o n8n estiver desligado ou falhar, o sistema avisa na linha do tempo e segue: pesquisa direto no PubMed e, sem aviso, nada trava.
- Para exigir um segredo, defina `N8N_TOKEN` no `.env`: o sistema envia o cabeçalho `X-Pre-Consulta-Token`. Valide-o no nó Webhook (Authentication → Header Auth).

## O que foi testado
Os dois fluxos foram importados e executados em um n8n 2.35 local: o de avisos com o sistema real (webhook → mensagem → prioridade) e o de pesquisa com um servidor PubMed **simulado** (neste ambiente, o PubMed real não era acessível). O XML é lido como texto, e não convertido para JSON, de propósito: a conversão perde a ordem de trechos como `<i>not</i>` e poderia deslocar uma negação. Teste com o PubMed real antes de apresentar (`python scripts/testar_externas.py`).
