"""Agente pesquisador: busca no PubMed artigos recentes sobre as dimensões em destaque e entrega ao agente de apoio.

Pede os artigos pela ferramenta MCP `buscar_pubmed`, que usa o fluxo do n8n quando ativo (ou o PubMed direto).
Envia só termos fixos em inglês, montados a partir das dimensões (nunca o relato). Sem internet, usa os artigos já guardados."""
from sqlmodel import Session, select

from .. import config as C
from ..banco import Artigo, agora
from .. import ferramentas

BASE = '(burnout[tiab] OR "burnout, professional"[mh])'
TERMOS = {
    "Exaustão": '(exhaustion[tiab] OR fatigue[tiab] OR "energy depletion"[tiab] OR recovery[tiab])',
    "Distanciamento": '("mental distance"[tiab] OR depersonalization[tiab] OR cynicism[tiab] OR disengagement[tiab])',
    "Cognitivo": '("cognitive impairment"[tiab] OR "cognitive function"[tiab] OR concentration[tiab] OR memory[tiab])',
    "Emocional": '("emotional impairment"[tiab] OR "emotion regulation"[tiab] OR irritability[tiab] OR "emotional exhaustion"[tiab])',
}
GERAL = '("burnout assessment tool"[tiab] OR "occupational burnout"[tiab] OR intervention[tiab])'


def dimensoes_em_destaque(est: dict, maximo: int = 2) -> list[str]:
    """As dimensões mais altas acima da mediana da referência; se nenhuma, só a mais alta."""
    ordem = sorted(est["escores"], key=lambda d: -est["escores"][d])
    altas = [d for d in ordem if est["percentis"].get(d, 0) >= 50]
    return (altas or ordem[:1])[:maximo]


def consultas(dims: list[str]) -> list[tuple[str, str]]:
    return [(d, f"{BASE} AND {TERMOS[d]}") for d in dims] + [("geral", f"{BASE} AND {GERAL}")]


def _guardar(s: Session, artigo: dict, dim: str):
    a = s.get(Artigo, artigo["pmid"])
    if a is None:
        a = Artigo(**{k: artigo.get(k) for k in ("pmid", "titulo", "resumo", "ano", "revista", "autores", "tipo")})
    dims = set(filter(None, a.dimensoes.split(","))) | {dim}
    a.dimensoes, a.atualizado_em = ",".join(sorted(dims)), agora()
    s.add(a)


def _do_cache(s: Session, dims: list[str], maximo: int) -> list[dict]:
    saida = []
    for a in s.exec(select(Artigo).order_by(Artigo.ano.desc())):
        if any(d in a.dimensoes.split(",") for d in dims + ["geral"]):
            saida.append(a.model_dump())
        if len(saida) >= maximo:
            break
    return saida


def pesquisar(s: Session, est: dict) -> dict:
    """Devolve {"artigos", "dimensoes", "consultas", "origem", "erro", "via"}.
    Caminho: ferramenta MCP `buscar_pubmed` → (n8n, se ativo | PubMed direto). Se tudo falhar, usa artigos já guardados."""
    dims = dimensoes_em_destaque(est)
    qs = consultas(dims)
    if not C.PESQUISA_ATIVA:
        return {"artigos": [], "dimensoes": dims, "consultas": [], "origem": "desligada", "erro": "PESQUISA_ATIVA=nao", "via": ""}
    lista = [{"dimensao": d, "termo": q} for d, q in qs]
    try:
        r, via = ferramentas.buscar_pubmed(lista, C.PUBMED_MAX, C.PUBMED_ANOS)
    except Exception as e:
        r, via = {"artigos": [], "origem": "indisponível", "erro": f"{type(e).__name__}: {e}"}, "erro"
    artigos = r.get("artigos") or []
    if not artigos:
        cache = _do_cache(s, dims, C.PUBMED_MAX)
        return {"artigos": cache, "dimensoes": dims, "consultas": [q for _, q in qs], "via": via,
                "origem": "artigos já guardados (PubMed indisponível)" if cache else "indisponível",
                "erro": r.get("erro") or "nenhum resultado"}
    for a in artigos:
        _guardar(s, a, a.get("dimensao", "geral"))
        cache = s.get(Artigo, a["pmid"])
        a.update({k: getattr(cache, k) for k in ("titulo_pt", "resumo_pt", "traducao_origem")})
    s.commit()
    return {"artigos": artigos, "dimensoes": dims, "consultas": [q for _, q in qs], "origem": r.get("origem", "PubMed"),
            "erro": r.get("erro", ""), "via": via, **({"aviso": r["aviso"]} if r.get("aviso") else {})}
