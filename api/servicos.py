"""Funções de conhecimento e pesquisa usadas pelos agentes.

São as MESMAS funções que o servidor MCP expõe como ferramentas (api/mcp_servidor.py). Os agentes as chamam pelo
protocolo MCP (api/ferramentas.py) e, se o MCP estiver desligado ou falhar, chamam direto daqui.
Regra de privacidade das buscas externas: só saem termos de busca fixos, nunca o relato nem dados do paciente."""
from . import config as C
from . import lexico
from .externas import ExternaIndisponivel, pubmed
from .rag.indice import indice_ciencia, indice_normas

REVISOES = '(review[pt] OR "systematic review"[pt] OR meta-analysis[pt]) AND hasabstract'


def buscar_normas(consulta: str, k: int = 4) -> dict:
    """RAG de normas: trechos da Resolução CFP 06/2019 e das regras do resumo de pré-consulta."""
    return {"resultados": indice_normas().buscar(consulta, k=max(1, min(int(k), 10)))}


def buscar_ciencia(consulta: str, k: int = 3) -> dict:
    """RAG científico: literatura-base sobre burnout e o BAT."""
    return {"resultados": indice_ciencia().buscar(consulta, k=max(1, min(int(k), 10)))}


def interpretar_linguagem(texto: str) -> dict:
    """Léxico regional: gírias, hipérboles e baixo calão ligados aos itens do BAT (e o que é só intensificador)."""
    return lexico.detectar(texto)


def _termo_valido(t) -> bool:
    return isinstance(t, str) and 0 < len(t) <= 600


def buscar_pubmed(consultas: list[dict], max_artigos: int = 5, anos: int = 5) -> dict:
    """consultas: [{"dimensao": "Exaustão", "termo": "<consulta PubMed em inglês>"}]. Devolve os artigos (título, resumo,
    revista, ano, autores, tipo) e de onde vieram ("n8n" ou "PubMed"). Usa o n8n quando ativo; senão, direto no PubMed."""
    consultas = [c for c in consultas if isinstance(c, dict) and _termo_valido(c.get("termo"))]
    if not consultas:
        return {"artigos": [], "origem": "sem consultas", "erro": "nenhuma consulta válida"}
    max_artigos, anos = max(1, min(int(max_artigos), 10)), max(1, min(int(anos), 20))
    if C.N8N_ATIVO:
        from . import n8n
        try:
            return n8n.pesquisar(consultas, max_artigos, anos)
        except Exception as e:                       # n8n desligado ou com erro: segue direto no PubMed
            direto = _pubmed_direto(consultas, max_artigos, anos)
            return {**direto, "aviso": f"n8n indisponível ({type(e).__name__}); pesquisa feita direto no PubMed"}
    return _pubmed_direto(consultas, max_artigos, anos)


def _pubmed_direto(consultas: list[dict], max_artigos: int, anos: int) -> dict:
    pmids, dim_de = [], {}
    try:
        por_busca = max(2, max_artigos // len(consultas) + 1)
        for c in consultas:
            achados = pubmed.buscar(f"{c['termo']} AND {REVISOES}", por_busca, anos)
            if len(achados) < 2:                     # poucas revisões: aceita outros tipos de estudo
                achados += pubmed.buscar(f"{c['termo']} AND hasabstract", por_busca, anos)
            for p in achados:
                if p not in dim_de:
                    dim_de[p] = c.get("dimensao", "geral"); pmids.append(p)
        artigos = pubmed.baixar(pmids[:max_artigos + 2])[:max_artigos]
    except ExternaIndisponivel as e:
        return {"artigos": [], "origem": "indisponível", "erro": str(e)}
    for a in artigos:
        a["dimensao"] = dim_de.get(a["pmid"], "geral")
    return {"artigos": artigos, "origem": "PubMed", "erro": ""}
