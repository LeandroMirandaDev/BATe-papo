"""Configurações lidas do .env (com valores padrão seguros para rodar localmente)."""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")


def _sim(nome: str, padrao: str) -> bool:
    return os.getenv(nome, padrao).strip().lower() in ("sim", "s", "1", "true", "yes")


BANCO = os.getenv("BANCO", str(RAIZ / "dados" / "bat.db"))
PASTA_CONHECIMENTO = RAIZ / "conhecimento"

# ---------------------------------------------------------------- modelos de linguagem (só a API da Anthropic)
# Modo do modelo de linguagem:
#   "anthropic" → agentes chamam o Claude pela API (precisa de ANTHROPIC_API_KEY e internet)
#   "simulado"  → sem modelo de linguagem: textos padrão escritos pelo código (testes e plano B)
# Sem chave, o sistema funciona em modo simulado, mesmo com LLM_MODO=anthropic.
LLM_MODO = os.getenv("LLM_MODO", "anthropic").lower().replace("â", "a")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
# Modelo rápido (analista, relator, tradutor); modelo mais forte para a análise de apoio e os revisores
ANTHROPIC_MODELO = os.getenv("ANTHROPIC_MODELO", "claude-haiku-5-5")
ANTHROPIC_MODELO_APOIO = os.getenv("ANTHROPIC_MODELO_APOIO", "claude-sonnet-5-5")
ANTHROPIC_TIMEOUT = float(os.getenv("ANTHROPIC_TIMEOUT", "120"))

# Modelo de embeddings local (baixado na primeira execução pelo sentence-transformers)
EMBEDDINGS_MODELO = os.getenv("EMBEDDINGS_MODELO", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")

MAX_PERGUNTAS_EXTRAS = 2

# PIN local para sair do modo paciente (não é segurança de verdade: evita acesso acidental na demonstração)
PIN_PROFISSIONAL = os.getenv("PIN_PROFISSIONAL", "1234")

# ---------------------------------------------------------------- pesquisa no PubMed
# Só saem do computador termos de busca fixos e textos de artigos públicos: nada do relato nem do paciente.
PESQUISA_ATIVA = _sim("PESQUISA_ATIVA", "sim")
NCBI_EMAIL = os.getenv("NCBI_EMAIL", "")                 # e-mail do DESENVOLVEDOR (pedido pelo NCBI), nunca do paciente
NCBI_API_KEY = os.getenv("NCBI_API_KEY", "")             # opcional: aumenta o limite de 3 para 10 req/s
NCBI_TOOL = "pre-consulta-residencia"
PUBMED_ANOS = int(os.getenv("PUBMED_ANOS", "5"))         # só artigos dos últimos N anos
PUBMED_MAX = int(os.getenv("PUBMED_MAX", "5"))           # artigos enviados ao agente de apoio
TIMEOUT_EXTERNAS = float(os.getenv("TIMEOUT_EXTERNAS", "20"))
TRADUCAO_MAX = int(os.getenv("TRADUCAO_MAX", "3"))       # resumos traduzidos por relatório (só os citados)

# ---------------------------------------------------------------- n8n (automação local, sem Docker: `npx n8n`)
# Fluxos em n8n/*.json. Com N8N_ATIVO=nao, ou se o n8n estiver desligado, o sistema segue sem ele
# (pesquisa direto no PubMed e não envia avisos).
N8N_ATIVO = _sim("N8N_ATIVO", "nao")
N8N_URL = os.getenv("N8N_URL", "http://localhost:5678").rstrip("/")
N8N_WEBHOOK_PESQUISA = os.getenv("N8N_WEBHOOK_PESQUISA", f"{N8N_URL}/webhook/pre-consulta/pesquisa-pubmed")
N8N_WEBHOOK_AVISO = os.getenv("N8N_WEBHOOK_AVISO", f"{N8N_URL}/webhook/pre-consulta/aviso-profissional")
N8N_TOKEN = os.getenv("N8N_TOKEN", "")                   # segredo compartilhado (cabeçalho X-Pre-Consulta-Token)
N8N_TIMEOUT = float(os.getenv("N8N_TIMEOUT", "60"))

# ---------------------------------------------------------------- MCP (servidor de ferramentas local, via stdio)
# Pesquisa científica, normas, linguagem regional e PubMed são ferramentas MCP consumidas pelos agentes.
# Com MCP_ATIVO=nao, os agentes chamam as mesmas funções direto, sem o protocolo.
MCP_ATIVO = _sim("MCP_ATIVO", "sim")
MCP_TIMEOUT = float(os.getenv("MCP_TIMEOUT", "90"))
