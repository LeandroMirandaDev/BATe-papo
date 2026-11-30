"""Grafo LangGraph que coordena os agentes depois do questionário.

Por que um grafo (e não um script com ifs)? Cada agente é um NÓ; as decisões são ARESTAS CONDICIONAIS explícitas e
visíveis (veja docs/grafo.md, gerado por scripts/exportar_grafo.py). Dois laços de revisão aparecem no desenho:
  escrever → revisar → (reprovou?) → escrever            (agente de apoio ↔ agente revisor)
  traduzir → revisar_traducao → (reprovou?) → traduzir   (agente tradutor ↔ revisor de tradução)

                  ┌──────────── etapa=analise ───────────┐
  START → planejar → relator → [resumo? FIM] → pesquisar → preparar → roteiro → escrever ⇄ revisar → salvar_analise
                                                                  └─ sem IA ─→ padrao ──────────────┘
                     → preparar_traducao → traduzir ⇄ revisar_traducao → salvar_traducao → avisar → FIM

Os nós não falam com o banco diretamente: usam o objeto `ctx` (api/orquestrador.py), entregue em config["configurable"].
As ferramentas de conhecimento (RAG, léxico, PubMed) são chamadas pelos agentes via protocolo MCP (api/ferramentas.py)."""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import config as C
from .agentes import apoio, llm, pesquisador, relator, revisor_traducao, tradutor
from .documento import citados


class Estado(TypedDict, total=False):
    etapa: str                      # "tudo" | "resumo" | "analise"
    partes: list
    itens: list
    est: dict
    coer: dict
    linguagem: dict
    plano: list
    rel: dict
    artigos: list
    prep: dict
    roteiro: str
    conteudo: dict
    chk: dict
    rev: dict
    tentativas: int
    retorno: str
    tokens: list
    eventos_apoio: list
    falhou: bool
    aprovada: bool
    analise: dict
    pmids: list
    trad: dict
    trad_problemas: dict
    trad_ok: dict
    trad_hist: dict
    trad_volta: int


def _ctx(config):
    return config["configurable"]["ctx"]


# ------------------------------------------------------------------------------------------ nós
def planejar(estado: Estado, config):
    ctx = _ctx(config)
    est, coer = estado["est"], estado["coer"]
    dims = pesquisador.dimensoes_em_destaque(est)
    plano = []
    if estado["etapa"] != "analise":
        plano.append({"agente": "relator", "motivo": "resumo de pré-consulta (sempre)"})
    if estado["etapa"] != "resumo":
        plano.append({"agente": "pesquisador", "motivo": f"buscar artigos recentes sobre {', '.join(dims)}"}
                     if C.PESQUISA_ATIVA else {"agente": "pesquisador", "motivo": "desligado (PESQUISA_ATIVA=nao)", "pular": True})
        plano.append({"agente": "apoio", "motivo": "análise de apoio com revisão" +
                      (" — atenção: há divergência entre relato e respostas" if coer.get("divergencias") else "")})
        plano.append({"agente": "tradutor", "motivo": f"traduzir até {C.TRADUCAO_MAX} resumos do PubMed citados (Claude + revisor)"})
        if C.N8N_ATIVO:
            plano.append({"agente": "n8n", "motivo": "avisar a profissional (só código do paciente e estado)"})
    ctx.msg("orquestrador (LangGraph)", "todos", "plano: " + " → ".join(p["agente"] for p in plano if not p.get("pular")),
            {"plano": plano, "escores": est["escores"], "total": est["total"], "divergencia": bool(coer.get("divergencias"))})
    return {"plano": plano}


def relator_no(estado: Estado, config):
    ctx = _ctx(config)
    ctx.msg("orquestrador (LangGraph)", "relator", "redigir o resumo de pré-consulta")
    rel = relator.redigir(estado["partes"], estado["itens"], estado["est"], estado["coer"], estado.get("linguagem"))
    ctx.salvar_resumo(rel)
    return {"rel": rel}


def pesquisar(estado: Estado, config):
    ctx = _ctx(config)
    if not C.PESQUISA_ATIVA:
        return {"artigos": []}
    try:
        dims = pesquisador.dimensoes_em_destaque(estado["est"])
        ctx.msg("orquestrador (LangGraph)", "pesquisador", f"buscar literatura recente sobre {', '.join(dims)}")
        p = pesquisador.pesquisar(ctx.s, estado["est"])
    except Exception as e:                       # a pesquisa nunca derruba a análise
        ctx.s.rollback()
        ctx.msg("pesquisador", "orquestrador (LangGraph)", f"falha na pesquisa ({type(e).__name__}); seguir só com a base local")
        return {"artigos": []}
    ctx.reg("pesquisador", f"artigos: {len(p['artigos'])} ({p['origem']})",
            {"consultas": p["consultas"], "pmids": [a["pmid"] for a in p["artigos"]], "erro": p["erro"], "via": p.get("via")})
    if p["artigos"]:
        ctx.msg("pesquisador", p.get("via") or "PubMed", "consulta enviada (só termos de busca)", {"consultas": p["consultas"], "origem": p["origem"]})
        ctx.msg("pesquisador", "apoio", f"{len(p['artigos'])} artigo(s) ({p['origem']}): " + ", ".join(f"PMID {a['pmid']}" for a in p["artigos"]),
                {"artigos": [{k: a.get(k) for k in ("pmid", "titulo", "ano", "tipo")} for a in p["artigos"]]})
    else:
        ctx.msg("pesquisador", "orquestrador (LangGraph)", f"sem artigos ({p['erro'] or 'nenhum resultado'}); seguir só com a base local")
    return {"artigos": p["artigos"]}


def preparar(estado: Estado, config):
    ctx = _ctx(config)
    artigos = estado.get("artigos") or []
    ctx.msg("orquestrador (LangGraph)", "apoio", "escrever a análise de apoio" + (f" com {len(artigos)} artigo(s) recente(s)" if artigos else " com a base local"))
    pr = apoio.preparar(estado["partes"], estado["itens"], estado["est"], estado["coer"], artigos, estado.get("linguagem"))
    ctx.msg("apoio", "MCP" if pr["via_ferramentas"] == "MCP" else "ferramentas", f"literatura recuperada ({pr['via_ferramentas']})",
            {"fontes": [f["documento"][:80] for f in pr["fontes"]]})
    return {"prep": pr, "tentativas": 0, "retorno": "", "roteiro": "", "tokens": [0, 0], "rev": {}, "falhou": False,
            "eventos_apoio": [f"literatura recuperada via {pr['via_ferramentas']}"]}


def roteiro_no(estado: Estado, config):
    ctx = _ctx(config)
    tokens, eventos = list(estado["tokens"]), list(estado["eventos_apoio"])
    try:
        rot, plano, t = apoio.roteiro(estado["prep"]["dados"])
        apoio.somar_tokens(tokens, t)
        eventos.append(f"roteiro: {plano}")
        ctx.msg("apoio", "apoio", "roteiro da análise pronto", {"destaques": plano.get("destaques", [])})
        return {"roteiro": rot, "tokens": tokens, "eventos_apoio": eventos}
    except Exception as e:
        eventos.append(f"roteiro indisponível ({type(e).__name__})")
        return {"eventos_apoio": eventos}


def escrever(estado: Estado, config):
    tokens, eventos = list(estado["tokens"]), list(estado["eventos_apoio"])
    try:
        conteudo, t = apoio.escrever(estado["prep"]["dados"], estado.get("roteiro", ""), estado.get("retorno", ""))
        apoio.somar_tokens(tokens, t)
        return {"conteudo": conteudo, "tokens": tokens, "tentativas": estado["tentativas"] + 1, "falhou": False}
    except Exception as e:
        eventos.append(f"LLM indisponível ({type(e).__name__}: {e})")
        return {"falhou": True, "eventos_apoio": eventos}


def revisar(estado: Estado, config):
    ctx = _ctx(config)
    pr, tokens, eventos = estado["prep"], list(estado["tokens"]), list(estado["eventos_apoio"])
    chk, rev, t = apoio.revisar(pr["dados"], estado["conteudo"], pr["permitidos"], pr["validas"])
    apoio.somar_tokens(tokens, t)
    ok = bool(chk["aprovado"] and rev.get("aprovado"))
    n = estado["tentativas"]
    eventos.append(f"tentativa {n}: checagens {'ok' if chk['aprovado'] else chk}; revisor {rev}")
    ctx.msg("apoio", "revisor", f"versão {n} da análise para revisão",
            {"checagens_do_codigo": "ok" if chk["aprovado"] else [k for k, v in chk.items() if not v]})
    ctx.msg("revisor", "apoio", "aprovada" if ok else "reprovada: " + "; ".join(map(str, rev.get("problemas") or ["checagens do código"])), rev)
    update = {"chk": chk, "rev": rev, "tokens": tokens, "eventos_apoio": eventos, "aprovada": ok}
    if ok:
        update["analise"] = {"conteudo": estado["conteudo"], "checagens": chk, "revisao": rev, "fontes": pr["fontes"],
                             "tokens": tuple(tokens), "eventos": eventos,
                             "origem": f"{llm.nome_provedor(llm.ultimo_provedor())} (com revisão)"}
    else:
        update["retorno"] = apoio.retorno_da_reprovacao(chk, rev)
    return update


def padrao(estado: Estado, config):
    pr = estado["prep"]
    pd = apoio.padrao(estado["partes"], estado["itens"], estado["est"], pr["fontes"], estado["coer"], pr["permitidos"], pr["validas"])
    tokens = estado.get("tokens") or [0, 0]
    return {"analise": {**pd, "revisao": estado.get("rev") or {}, "fontes": pr["fontes"],
                        "tokens": tuple(tokens) if tokens[0] else (None, None),
                        "eventos": list(estado.get("eventos_apoio", [])) + ["texto padrão do código"], "origem": "código"}}


def salvar_analise(estado: Estado, config):
    _ctx(config).salvar_analise(estado["analise"], estado["coer"])
    return {}


def preparar_traducao(estado: Estado, config):
    ctx, a = _ctx(config), estado["analise"]
    nums = citados(a["conteudo"])
    pmids = [f["pmid"] for f in a["fontes"] if f.get("tipo") == "pubmed" and f["n"] in nums][:C.TRADUCAO_MAX]
    if not pmids:
        if any(f.get("tipo") == "pubmed" for f in a["fontes"]):
            ctx.msg("orquestrador (LangGraph)", "tradutor", "nenhum artigo do PubMed foi citado: nada a traduzir")
        return {"pmids": []}
    pendentes = ctx.pendentes_de_traducao(pmids)
    if not pendentes:
        ctx.msg("tradutor", "orquestrador (LangGraph)", "traduções já guardadas; nada a fazer")
        return {"pmids": []}
    if not llm.ativo():
        ctx.msg("tradutor", "orquestrador (LangGraph)", "IA indisponível: os resumos ficam em inglês")
        return {"pmids": []}
    ctx.msg("orquestrador (LangGraph)", "tradutor", f"traduzir {len(pendentes)} resumo(s) citado(s)", {"pmids": pendentes})
    return {"pmids": pendentes, "trad": {}, "trad_problemas": {}, "trad_ok": {}, "trad_hist": {}, "trad_volta": 0}


def traduzir(estado: Estado, config):
    ctx = _ctx(config)
    trad, volta = dict(estado["trad"]), estado["trad_volta"] + 1
    for pmid in estado["pmids"]:
        if estado["trad_ok"].get(pmid):
            continue
        a = ctx.artigo(pmid)
        try:
            titulo, resumo, _ = tradutor.traduzir_um(a["titulo"], a["resumo"], estado["trad_problemas"].get(pmid),
                                                     (estado["trad"].get(pmid) or {}).get("resumo", ""))
            trad[pmid] = {"titulo": titulo, "resumo": resumo}
            ctx.msg("tradutor", "revisor de tradução", f"PMID {pmid}: tradução {volta} pronta; confira", {"caracteres": len(resumo)})
        except Exception as e:
            ctx.msg("tradutor", "orquestrador (LangGraph)", f"PMID {pmid}: falha na tradução ({type(e).__name__}); fica em inglês")
            trad.pop(pmid, None)
    return {"trad": trad, "trad_volta": volta}


def revisar_traducao(estado: Estado, config):
    ctx = _ctx(config)
    ok, probs, hist = dict(estado["trad_ok"]), dict(estado["trad_problemas"]), {k: list(v) for k, v in estado["trad_hist"].items()}
    for pmid in estado["pmids"]:
        if ok.get(pmid):
            continue
        if pmid not in estado["trad"]:
            ok[pmid] = True                            # sem tradução (falhou): nada a revisar
            continue
        rev = revisor_traducao.revisar(ctx.artigo(pmid)["resumo"], estado["trad"][pmid]["resumo"])
        hist.setdefault(pmid, []).append(rev)
        ok[pmid] = rev["aprovado"]
        if rev["aprovado"]:
            probs.pop(pmid, None)
        else:
            probs[pmid] = rev["problemas"] or [{"trecho": "(resumo inteiro)", "problema": str(rev["checagens"]["detalhes"]),
                                                 "correcao": "refaça com atenção"}]
        ctx.msg("revisor de tradução", "tradutor", f"PMID {pmid}: " + ("aprovada" if rev["aprovado"] else "reprovada: " + "; ".join(
            f'"{p["trecho"]}" → {p["problema"]}' for p in rev["problemas"]) if rev["problemas"] else
            f"PMID {pmid}: reprovada pelas checagens do código"), {"por": rev["por"]})
    return {"trad_ok": ok, "trad_problemas": probs, "trad_hist": hist}


def salvar_traducao(estado: Estado, config):
    ctx = _ctx(config)
    try:
        for pmid, t in estado["trad"].items():
            ctx.salvar_traducao(pmid, t["titulo"], t["resumo"], bool(estado["trad_ok"].get(pmid)), estado["trad_hist"].get(pmid, []))
        ctx.reg("tradutor", "resumos traduzidos", {"artigos": [{"pmid": p, "revisada": bool(estado["trad_ok"].get(p))} for p in estado["trad"]]})
    except Exception as e:
        ctx.s.rollback()
        ctx.msg("tradutor", "orquestrador (LangGraph)", f"falha ao guardar a tradução ({type(e).__name__}); os resumos ficam em inglês")
    return {}


def avisar(estado: Estado, config):
    _ctx(config).notificar()
    return {}


# ------------------------------------------------------------------------------------------ arestas condicionais
def rota_inicial(estado: Estado) -> str:
    return "relator" if estado["etapa"] != "analise" else "pesquisar"


def depois_do_relator(estado: Estado) -> str:
    return END if estado["etapa"] == "resumo" else "pesquisar"


def depois_de_preparar(estado: Estado) -> str:
    return "roteiro" if llm.ativo() else "padrao"


def depois_de_escrever(estado: Estado) -> str:
    return "padrao" if estado.get("falhou") else "revisar"


def depois_de_revisar(estado: Estado) -> str:
    if estado["aprovada"]:
        return "salvar_analise"
    return "escrever" if estado["tentativas"] < apoio.MAX_TENTATIVAS else "padrao"


def depois_de_salvar_analise(estado: Estado) -> str:
    return "preparar_traducao"


def depois_de_preparar_traducao(estado: Estado) -> str:
    return "traduzir" if estado.get("pmids") else "avisar"


def depois_de_revisar_traducao(estado: Estado) -> str:
    todos = all(estado["trad_ok"].get(p) for p in estado["pmids"])
    return "salvar_traducao" if todos or estado["trad_volta"] >= tradutor.MAX_VOLTAS else "traduzir"


def montar():
    g = StateGraph(Estado)
    for nome, fn in [("planejar", planejar), ("relator", relator_no), ("pesquisar", pesquisar), ("preparar", preparar),
                     ("roteiro", roteiro_no), ("escrever", escrever), ("revisar", revisar), ("padrao", padrao),
                     ("salvar_analise", salvar_analise), ("preparar_traducao", preparar_traducao), ("traduzir", traduzir),
                     ("revisar_traducao", revisar_traducao), ("salvar_traducao", salvar_traducao), ("avisar", avisar)]:
        g.add_node(nome, fn)
    g.add_edge(START, "planejar")
    g.add_conditional_edges("planejar", rota_inicial, {"relator": "relator", "pesquisar": "pesquisar"})
    g.add_conditional_edges("relator", depois_do_relator, {END: END, "pesquisar": "pesquisar"})
    g.add_edge("pesquisar", "preparar")
    g.add_conditional_edges("preparar", depois_de_preparar, {"roteiro": "roteiro", "padrao": "padrao"})
    g.add_edge("roteiro", "escrever")
    g.add_conditional_edges("escrever", depois_de_escrever, {"revisar": "revisar", "padrao": "padrao"})
    g.add_conditional_edges("revisar", depois_de_revisar, {"salvar_analise": "salvar_analise", "escrever": "escrever", "padrao": "padrao"})
    g.add_edge("padrao", "salvar_analise")
    g.add_edge("salvar_analise", "preparar_traducao")
    g.add_conditional_edges("preparar_traducao", depois_de_preparar_traducao, {"traduzir": "traduzir", "avisar": "avisar"})
    g.add_edge("traduzir", "revisar_traducao")
    g.add_conditional_edges("revisar_traducao", depois_de_revisar_traducao, {"salvar_traducao": "salvar_traducao", "traduzir": "traduzir"})
    g.add_edge("salvar_traducao", "avisar")
    g.add_edge("avisar", END)
    return g.compile()


_GRAFO = None


def grafo():
    global _GRAFO
    if _GRAFO is None:
        _GRAFO = montar()
    return _GRAFO


def executar(estado_inicial: dict, ctx) -> dict:
    return grafo().invoke(estado_inicial, config={"configurable": {"ctx": ctx}, "recursion_limit": 40})
