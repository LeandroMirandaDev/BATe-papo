"""API do BATe-papo: ferramenta de APOIO a profissionais de psicologia (BAT-12, agentes LangGraph, RAG, MCP e n8n).
Não faz diagnóstico. Rode com:  uvicorn api.main:app --reload
Documentação interativa: http://127.0.0.1:8000/docs"""
import json
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from . import banco, bat12, coerencia, n8n, seguranca, trechos
from .agentes import analista, llm
from .banco import (AnaliseApoio, Artigo, Conclusao, Estimativa, Evento, ItemSelecionado, MensagemAgente, Relato, Relatorio,
                    Resposta, Sessao, mensagem, registrar, textos)
from . import config as C
from .config import MAX_PERGUNTAS_EXTRAS, PIN_PROFISSIONAL
from .documento import html_analise, html_resumo
from .rag.embeddings import tipo as tipo_embeddings
from .rag.indice import base_itens, indice_ciencia, indice_itens, indice_normas, itens_do_relato


@asynccontextmanager
async def ciclo(app):
    banco.criar_tabelas()
    indice_itens(); indice_normas(); indice_ciencia()                    # aquece os índices do RAG
    yield
    if C.MCP_ATIVO:                                                       # encerra o servidor MCP, se foi iniciado
        from .mcp_cliente import ponte
        ponte.parar()

app = FastAPI(title="BATe-papo (apoio a profissionais de psicologia)", version="4.0.0", lifespan=ciclo)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def sessao_bd():
    with Session(banco.motor) as s:
        yield s


def obter(s: Session, sid: int) -> Sessao:
    se = s.get(Sessao, sid)
    if not se:
        raise HTTPException(404, "Sessão não encontrada.")
    return se


class NovaSessao(BaseModel):
    codigo: str = Field(min_length=1, max_length=40)       # só o código: o sistema não recebe o nome do paciente


class Texto(BaseModel):
    texto: str = Field(min_length=1)


class Respostas(BaseModel):
    respostas: dict[str, int]


class TextoConclusao(BaseModel):
    texto: str = Field(min_length=1, max_length=8000)
    profissional_nome: str = Field(min_length=3, max_length=120)
    profissional_crp: str = Field(min_length=3, max_length=30)


class Pin(BaseModel):
    pin: str


class EdicaoSessao(BaseModel):
    codigo: str | None = Field(default=None, min_length=1, max_length=40)
    arquivada: bool | None = None


# ---------------------------------------------------------------- utilidades
from .sessao_dados import _blocos, _com_texto, _forcas, _itens, _linguagem, _partes, _respostas, _ultimo   # noqa: E402


# ---------------------------------------------------------------- configuração
@app.get("/saude")
def saude():
    return {"ok": True, "versao": app.version, "instrumento": "BAT-12", "llm": llm.situacao(), "embeddings": tipo_embeddings(),
            "agentes": "LangGraph", "mcp": "ativo" if C.MCP_ATIVO else "desligado",
            "externas": {"pubmed": "ativo" if C.PESQUISA_ATIVA else "desligado",
                         "n8n": "ativo" if C.N8N_ATIVO else "desligado",
                         "tradutor": "agente tradutor (Claude)" if llm.ativo() else "sem tradução (IA indisponível)"}}


@app.post("/config/pin")
def verificar_pin(dados: Pin):
    return {"ok": dados.pin == PIN_PROFISSIONAL}


# ---------------------------------------------------------------- fluxo do paciente
@app.post("/sessoes")
def criar(dados: NovaSessao, s: Session = Depends(sessao_bd)):
    se = Sessao(**dados.model_dump()); s.add(se); s.commit(); s.refresh(se)
    return {"id": se.id, "codigo": se.codigo, "estado": se.estado}


@app.post("/sessoes/{sid}/relato")
def relato(sid: int, dados: Texto, tarefas: BackgroundTasks, s: Session = Depends(sessao_bd)):
    """Recebe o relato inicial ou a resposta a uma pergunta extra. Devolve uma pergunta extra ou os 12 itens do BAT-12."""
    se = obter(s, sid)
    if se.estado not in ("relato", "perguntas"):
        raise HTTPException(409, f"A sessão está na etapa '{se.estado}'.")
    s.add(Relato(sessao_id=sid, tipo="inicial" if se.estado == "relato" else "resposta", texto=dados.texto))

    def interromper(origem, motivo, tokens=(None, None)):
        registrar(s, sid, origem, "risco detectado", {"motivo": motivo}, tokens)
        mensagem(s, sid, origem, "orquestrador", f"risco detectado ({motivo}): interromper e mostrar canais de ajuda")
        se.estado = "interrompida"; se.docs_estado = "interrompida"; se.finalizada_em = banco.agora(); s.commit()
        tarefas.add_task(n8n.avisar, "risco_detectado", se.codigo, "interrompida", True)     # n8n: só código e estado
        return {"estado": "interrompida", "mensagem": seguranca.MENSAGEM}

    if seguranca.risco_explicito(dados.texto):            # rede de segurança: regra fixa, instantânea
        return interromper("seguranca", "regra fixa")
    if seguranca.risco_ambiguo(dados.texto) and not llm.ativo():       # sem IA para avaliar o contexto: por precaução
        return interromper("seguranca", "frase ambígua e sem IA para avaliar o contexto (precaução)")

    mensagem(s, sid, "seguranca", "analista", "sem risco explícito pela regra fixa; analisar o relato")
    s.commit()                                              # libera o banco antes da chamada à IA
    partes = _partes(s, sid)
    a = analista.analisar(partes, se.perguntas_feitas)      # o analista também verifica risco (frases indiretas)
    registrar(s, sid, "rag_itens", "itens próximos do relato", {"itens": a["rag"][:8]})
    if a.get("instrucoes_ignoradas"):
        registrar(s, sid, "seguranca", "instrução ao sistema ignorada", {"frases": a["instrucoes_ignoradas"]})
        mensagem(s, sid, "seguranca", "analista", f"{len(a['instrucoes_ignoradas'])} frase(s) com ordens ao sistema ignorada(s): "
                 "o relato é dado, nunca instrução", {"frases": a["instrucoes_ignoradas"]})
    if a.get("risco"):
        return interromper("analista", a.get("motivo_risco") or "indicado pelo analista", a["tokens"])
    registrar(s, sid, "analista", f"indícios ({a['modo']})", {"forcas": a["forcas"], "trechos_itens": a["trechos_itens"],
              "pergunta": a["pergunta"], "risco": False, "linguagem": a.get("linguagem"),
              "resposta_desconexa": bool(a.get("resposta_desconexa"))}, a["tokens"])
    lg = a.get("linguagem") or {}
    if lg.get("resumo"):
        mensagem(s, sid, "analista", "léxico regional", "linguagem coloquial reconhecida: " + lg["resumo"],
                 {"expressoes": [e.get("trecho") for e in lg.get("expressoes", [])], "palavroes": lg.get("palavroes", [])})

    if a["pergunta"] and se.perguntas_feitas < MAX_PERGUNTAS_EXTRAS:
        se.perguntas_feitas += 1; se.estado = "perguntas"
        s.add(Relato(sessao_id=sid, tipo="pergunta", texto=a["pergunta"]))
        motivo = ("resposta totalmente desconexa da pergunta anterior" if a.get("resposta_desconexa")
                  else "relato sem relação com o tema" if a.get("fora_do_tema") or max(a["forcas"].values() or [0]) < analista.FORCA_MINIMA
                  else "relato curto ou vago")
        mensagem(s, sid, "analista", "paciente", f"{motivo}: uma pergunta extra", {"pergunta": a["pergunta"]})
        s.commit()
        return {"estado": "perguntas", "pergunta": a["pergunta"], "restantes": MAX_PERGUNTAS_EXTRAS - se.perguntas_feitas}

    partes_sem_instrucao = [seguranca.mascarar_instrucoes(p) for p in partes]   # mesmas posições, sem as ordens
    itens = trechos.associar(bat12.itens_aplicados(), partes_sem_instrucao, a["trechos_itens"], a["forcas"])   # BAT-12: sempre os 12 itens
    for k, it in enumerate(itens):
        s.add(ItemSelecionado(sessao_id=sid, ordem=k, **it))
    registrar(s, sid, "bat12", "12 itens do BAT-12 aplicados", {"itens": itens})
    mensagem(s, sid, "analista", "questionário", "indícios por dimensão: " + ", ".join(f"{d} {v:.2f}".replace(".", ",") for d, v in a["forcas"].items())
             + " (usados só para destacar trechos e comparar com as respostas; o BAT-12 é aplicado por completo)", {"forcas": a["forcas"], "modo": a["modo"]})
    mensagem(s, sid, "questionário", "paciente", "BAT-12: 12 itens (3 por dimensão)", {"itens": [i["item"] for i in itens]})
    se.estado = "questionario"; s.commit()
    return {"estado": "questionario", "itens": [{k: v for k, v in i.items() if k in ("item", "dimensao", "texto")} for i in _com_texto(itens)]}


@app.post("/sessoes/{sid}/respostas")
def responder(sid: int, dados: Respostas, tarefas: BackgroundTasks, s: Session = Depends(sessao_bd)):
    """Registra as respostas e prepara os documentos em segundo plano: o paciente não espera."""
    se = obter(s, sid)
    if se.estado != "questionario":
        raise HTTPException(409, f"A sessão está na etapa '{se.estado}'.")
    esperados = {i["item"] for i in _itens(s, sid)}
    if set(dados.respostas) != esperados:
        raise HTTPException(422, f"Responda exatamente aos itens selecionados: {sorted(esperados)}")
    if any(not 1 <= v <= 5 for v in dados.respostas.values()):
        raise HTTPException(422, "As respostas devem estar entre 1 e 5.")
    for item, v in dados.respostas.items():
        s.add(Resposta(sessao_id=sid, item=item, valor=v))
    est = bat12.calcular(dados.respostas)
    s.add(Estimativa(sessao_id=sid, escores_json=json.dumps(est["escores"], ensure_ascii=False),
                     percentis_json=json.dumps(est["percentis"], ensure_ascii=False), modelo=est["modelo"]))
    registrar(s, sid, "bat12", "escores calculados (média dos itens)", est)
    mensagem(s, sid, "bat12", "orquestrador (LangGraph)", "escores: " + ", ".join(f"{d} {v:.2f}".replace(".", ",") for d, v in est["escores"].items())
             + f"; total {bat12.br(est['total'])}")
    se.estado, se.docs_estado, se.finalizada_em = "resultado", "processando", banco.agora()
    s.commit()
    tarefas.add_task(gerar_documentos, sid)
    return {"estado": "concluida"}           # a pessoa não recebe escores: eles são para a profissional


# ---------------------------------------------------------------- documentos (coordenados pelo orquestrador)
from .orquestrador import gerar_documentos, rodar   # noqa: E402


@app.post("/sessoes/{sid}/relatorio")
def gerar_relatorio(sid: int, s: Session = Depends(sessao_bd)):
    se = obter(s, sid)
    if se.estado not in ("resultado", "relatorio"):
        raise HTTPException(409, f"A sessão está na etapa '{se.estado}'.")
    rel = rodar(s, sid, "resumo")["rel"]          # grafo LangGraph, só o ramo do resumo
    return {"estado": "relatorio", "checagens": rel["checagens"], "origem": rel["origem"]}


@app.post("/sessoes/{sid}/analise")
def gerar_analise(sid: int, s: Session = Depends(sessao_bd)):
    se = obter(s, sid)
    if not _ultimo(s, Relatorio, sid):
        raise HTTPException(409, "Gere o resumo antes da análise de apoio.")
    a = rodar(s, sid, "analise")["analise"]         # grafo LangGraph: pesquisa → análise ⇄ revisor → tradução
    return {"checagens": a["checagens"], "origem": a["origem"], "revisao": a["revisao"]}


@app.get("/sessoes/{sid}/relatorio.html", response_class=HTMLResponse)
def relatorio_html(sid: int, s: Session = Depends(sessao_bd)):
    se = obter(s, sid)
    r = _ultimo(s, Relatorio, sid)
    if not r:
        raise HTTPException(404, "Resumo ainda não gerado.")
    conclusao = s.exec(select(Conclusao).where(Conclusao.sessao_id == sid)).first()
    est = bat12.calcular(_respostas(s, sid))
    return html_resumo(se, _blocos(s, sid), _itens(s, sid), est,
                       json.loads(r.secoes_json), json.loads(r.fontes_json), conclusao, coerencia.comparar(_forcas(s, sid), est))


@app.get("/sessoes/{sid}/analise.html", response_class=HTMLResponse)
def analise_html(sid: int, s: Session = Depends(sessao_bd)):
    se = obter(s, sid)
    a = _ultimo(s, AnaliseApoio, sid)
    if not a:
        raise HTTPException(404, "Análise ainda não gerada.")
    est = bat12.calcular(_respostas(s, sid))
    fontes = json.loads(a.fontes_json)
    artigos = {f["pmid"]: s.get(Artigo, f["pmid"]).model_dump() for f in fontes if f.get("tipo") == "pubmed" and s.get(Artigo, f["pmid"])}
    return html_analise(se, _blocos(s, sid), _itens(s, sid), est,
                        {"conteudo": json.loads(a.conteudo_json), "fontes": fontes, "origem": a.origem},
                        coerencia.comparar(_forcas(s, sid), est), artigos)


@app.get("/sessoes/{sid}/conclusao")
def ler_conclusao(sid: int, s: Session = Depends(sessao_bd)):
    obter(s, sid)
    c = s.exec(select(Conclusao).where(Conclusao.sessao_id == sid)).first()
    return {"texto": c.texto if c else "", "atualizada_em": c.atualizada_em if c else None,
            "profissional_nome": c.profissional_nome if c else "", "profissional_crp": c.profissional_crp if c else ""}


@app.put("/sessoes/{sid}/conclusao")
def salvar_conclusao(sid: int, dados: TextoConclusao, s: Session = Depends(sessao_bd)):
    """Escrita pela profissional. Não passa por nenhum LLM."""
    se = obter(s, sid)
    if se.estado != "relatorio":
        raise HTTPException(409, "Gere o resumo antes de escrever a conclusão.")
    c = s.exec(select(Conclusao).where(Conclusao.sessao_id == sid)).first()
    if c:
        c.texto, c.atualizada_em = dados.texto, banco.agora()
        c.profissional_nome, c.profissional_crp = dados.profissional_nome.strip(), dados.profissional_crp.strip()
    else:
        c = Conclusao(sessao_id=sid, texto=dados.texto, profissional_nome=dados.profissional_nome.strip(),
                      profissional_crp=dados.profissional_crp.strip()); s.add(c)
    registrar(s, sid, "profissional", "conclusão salva", {"caracteres": len(dados.texto)})
    s.commit()
    return {"ok": True, "atualizada_em": c.atualizada_em}


# ---------------------------------------------------------------- área da profissional
def _resumo_sessao(s: Session, se: Sessao) -> dict:
    est = _ultimo(s, Estimativa, se.id)
    r, a = _ultimo(s, Relatorio, se.id), _ultimo(s, AnaliseApoio, se.id)
    tem_conclusao = s.exec(select(Conclusao).where(Conclusao.sessao_id == se.id)).first() is not None
    return {"id": se.id, "codigo": se.codigo, "arquivada": se.arquivada,
            "estado": se.estado, "docs_estado": se.docs_estado, "visto": se.visto, "criada_em": se.criada_em,
            "finalizada_em": se.finalizada_em, "tem_conclusao": tem_conclusao,
            "escores": json.loads(est.escores_json) if est else None,
            "resumo": {"checagens": json.loads(r.checagens_json), "origem": r.origem} if r else None,
            "analise": {"checagens": json.loads(a.checagens_json), "origem": a.origem, "revisao": json.loads(a.revisao_json)} if a else None}


@app.get("/atendimentos")
def atendimentos(busca: str = "", arquivadas: bool = False, s: Session = Depends(sessao_bd)):
    """Atendimentos do mais recente ao mais antigo. Arquivados só aparecem quando pedidos."""
    q = select(Sessao).where(Sessao.arquivada == arquivadas).order_by(Sessao.id.desc())
    lst = [se for se in s.exec(q) if busca.lower() in se.codigo.lower()]
    return [_resumo_sessao(s, se) for se in lst]


# ---------------------------------------------------------------- gerenciar a lista (CRUD)
INCOMPLETOS = ("relato", "perguntas", "questionario")


@app.get("/sessoes/{sid}/retomar")
def retomar(sid: int, s: Session = Depends(sessao_bd)):
    """Para continuar uma aplicação interrompida (ex.: o paciente saiu antes de terminar)."""
    se = obter(s, sid)
    if se.estado not in INCOMPLETOS:
        raise HTTPException(409, "Esta aplicação já foi concluída.")
    r = {"id": se.id, "codigo": se.codigo, "estado": se.estado}
    if se.estado == "perguntas":
        ultima = [x for x in textos(s, sid) if x.tipo == "pergunta"][-1]
        r.update(pergunta=ultima.texto, restantes=MAX_PERGUNTAS_EXTRAS - se.perguntas_feitas)
    if se.estado == "questionario":
        r["itens"] = [{k: v for k, v in i.items() if k in ("item", "dimensao", "texto")} for i in _com_texto(_itens(s, sid))]
    return r


@app.patch("/sessoes/{sid}")
def editar(sid: int, dados: EdicaoSessao, s: Session = Depends(sessao_bd)):
    """Corrige o código do paciente e/ou arquiva/desarquiva o atendimento."""
    se = obter(s, sid)
    if dados.codigo is not None:
        registrar(s, sid, "profissional", "código corrigido", {"antes": se.codigo, "depois": dados.codigo.strip()})
        se.codigo = dados.codigo.strip()
    if dados.arquivada is not None:
        se.arquivada = dados.arquivada
        registrar(s, sid, "profissional", "arquivado" if dados.arquivada else "desarquivado")
    s.commit()
    return _resumo_sessao(s, se)


@app.delete("/sessoes/{sid}")
def excluir(sid: int, s: Session = Depends(sessao_bd)):
    """Exclui só aplicações INCOMPLETAS (sem documentos). Atendimentos concluídos ou com alerta de risco
    não são excluídos, porque fazem parte do registro do atendimento: para tirá-los da lista, use arquivar."""
    se = obter(s, sid)
    if se.estado not in INCOMPLETOS or se.docs_estado != "aguardando":
        raise HTTPException(409, "Só aplicações incompletas podem ser excluídas. Para atendimentos concluídos, use Arquivar.")
    for modelo in (Relato, ItemSelecionado, Resposta, Estimativa, Relatorio, AnaliseApoio, Conclusao, Evento, MensagemAgente):
        for x in s.exec(select(modelo).where(modelo.sessao_id == sid)):
            s.delete(x)
    s.delete(se); s.commit()
    return {"ok": True}


@app.get("/sessoes/{sid}")
def detalhe(sid: int, s: Session = Depends(sessao_bd)):
    return _resumo_sessao(s, obter(s, sid))


@app.post("/sessoes/{sid}/visto")
def marcar_visto(sid: int, s: Session = Depends(sessao_bd)):
    se = obter(s, sid); se.visto = True; s.commit()
    return {"ok": True}


@app.get("/pacientes/{codigo}/historico")
def historico(codigo: str, s: Session = Depends(sessao_bd)):
    """Escores de todas as aplicações do mesmo código, para acompanhar a evolução."""
    saida = []
    for se in s.exec(select(Sessao).where(Sessao.codigo == codigo).order_by(Sessao.id)):
        est = _ultimo(s, Estimativa, se.id)
        if est:
            saida.append({"id": se.id, "data": se.finalizada_em or se.criada_em, "escores": json.loads(est.escores_json)})
    return saida


@app.get("/rag/itens")
def rag_itens(texto: str):
    """Para o painel técnico: quais itens o RAG liga a um texto."""
    return itens_do_relato(texto)[:10]


@app.get("/sessoes")
def listar(s: Session = Depends(sessao_bd)):
    return s.exec(select(Sessao).order_by(Sessao.id.desc())).all()


@app.get("/sessoes/{sid}/eventos")
def eventos(sid: int, s: Session = Depends(sessao_bd)):
    obter(s, sid)
    return s.exec(select(Evento).where(Evento.sessao_id == sid).order_by(Evento.id)).all()


@app.get("/sessoes/{sid}/mensagens")
def mensagens(sid: int, s: Session = Depends(sessao_bd)):
    """Linha do tempo: o que cada agente disse ao outro nesta sessão."""
    obter(s, sid)
    lst = s.exec(select(MensagemAgente).where(MensagemAgente.sessao_id == sid).order_by(MensagemAgente.id)).all()
    return [{"id": m.id, "de": m.de, "para": m.para, "texto": m.texto, "dados": json.loads(m.dados_json), "criado_em": m.criado_em}
            for m in lst]
