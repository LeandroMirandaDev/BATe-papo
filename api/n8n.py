"""Cliente dos fluxos do n8n (automação local, sem Docker: `npx n8n`). Os fluxos estão em n8n/*.json.

Privacidade: o que sai daqui para o n8n é montado campo a campo (lista branca). Nunca vai o relato, o nome do
paciente nem texto livre: só termos de busca fixos e, nos avisos, o código do paciente e o estado do documento."""
import httpx

from . import config as C
from .externas import ExternaIndisponivel


def _post(url: str, corpo: dict) -> dict:
    try:
        cab = {"X-Pre-Consulta-Token": C.N8N_TOKEN} if C.N8N_TOKEN else {}
        r = httpx.post(url, json=corpo, headers=cab, timeout=C.N8N_TIMEOUT)
    except httpx.HTTPError as e:
        raise ExternaIndisponivel(f"n8n inacessível ({type(e).__name__})") from e
    if r.status_code != 200:
        raise ExternaIndisponivel(f"n8n respondeu {r.status_code} (o fluxo está ativo? veja n8n/LEIA-ME.md)")
    try:
        return r.json()
    except ValueError as e:
        raise ExternaIndisponivel("resposta inesperada do n8n") from e


def pesquisar(consultas: list[dict], max_artigos: int, anos: int) -> dict:
    """Fluxo 'Pesquisa PubMed': recebe só termos de busca e devolve os artigos (mesmo formato de pubmed.baixar)."""
    corpo = {"consultas": [{"dimensao": str(c.get("dimensao", "geral"))[:40], "termo": str(c["termo"])[:600]} for c in consultas],
             "max_artigos": int(max_artigos), "anos": int(anos), "tool": C.NCBI_TOOL, "email": C.NCBI_EMAIL}
    r = _post(C.N8N_WEBHOOK_PESQUISA, corpo)
    artigos = [a for a in r.get("artigos", []) if isinstance(a, dict) and a.get("pmid") and a.get("resumo")]
    return {"artigos": artigos, "origem": "n8n → PubMed", "erro": r.get("erro", "")}


def avisar(evento: str, codigo: str, docs_estado: str | None = None, risco: bool = False) -> dict:
    """Fluxo 'Aviso à profissional': só código do paciente, evento e estado. Falha em silêncio (não derruba nada)."""
    if not C.N8N_ATIVO:
        return {"enviado": False, "motivo": "n8n desligado"}
    corpo = {"evento": str(evento)[:40], "codigo": str(codigo)[:40], "docs_estado": (docs_estado or "")[:20], "risco": bool(risco)}
    try:
        _post(C.N8N_WEBHOOK_AVISO, corpo)
        return {"enviado": True}
    except Exception as e:
        return {"enviado": False, "motivo": str(e)[:120]}
