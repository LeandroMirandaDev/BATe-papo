"""Consultas aos dados de uma sessão, usadas pela API e pelo orquestrador."""
import json

from sqlmodel import Session, select

from .banco import Evento, ItemSelecionado, Resposta, textos
from .rag.indice import base_itens


def _partes(s: Session, sid: int) -> list[str]:
    return [r.texto for r in textos(s, sid) if r.tipo in ("inicial", "resposta")]


def _blocos(s: Session, sid: int) -> list[dict]:
    """Relato em partes, com títulos: relato inicial e respostas às perguntas extras."""
    blocos, pergunta, n = [], None, 0
    for r in textos(s, sid):
        if r.tipo == "inicial":
            blocos.append({"titulo": "Relato inicial", "texto": r.texto})
        elif r.tipo == "pergunta":
            pergunta = r.texto; n += 1
        elif r.tipo == "resposta":
            blocos.append({"titulo": f"Resposta à pergunta extra {n}: {pergunta}", "texto": r.texto})
    return blocos


def _itens(s: Session, sid: int) -> list[dict]:
    campos = ["item", "dimensao", "motivo", "trecho", "parte", "inicio", "fim", "forca", "expressao", "origem_trecho"]
    lst = s.exec(select(ItemSelecionado).where(ItemSelecionado.sessao_id == sid).order_by(ItemSelecionado.ordem)).all()
    return [{c: getattr(i, c) for c in campos} for i in lst]


def _com_texto(itens):
    textos_itens = {i["id"]: i["texto"] for i in base_itens()["itens"]}
    return [{**i, "texto": textos_itens[i["item"]]} for i in itens]


def _respostas(s: Session, sid: int) -> dict:
    return {r.item: r.valor for r in s.exec(select(Resposta).where(Resposta.sessao_id == sid))}


def _forcas(s: Session, sid: int) -> dict | None:
    """Forças dos indícios do relato (última análise do agente analista nesta sessão).
    Só valem quando vieram do modelo de linguagem: sem ele, as forças são relativas (vindas só da busca)
    e não servem para comparar com os escores."""
    ev = s.exec(select(Evento).where(Evento.sessao_id == sid, Evento.origem == "analista")
                .order_by(Evento.id.desc())).first()
    if not ev or "simulado" in ev.descricao or "RAG sem LLM" in ev.descricao:
        return None
    return json.loads(ev.dados_json).get("forcas")


def _ultimo(s: Session, modelo, sid: int):
    return s.exec(select(modelo).where(modelo.sessao_id == sid).order_by(modelo.id.desc())).first()




def _linguagem(s: Session, sid: int) -> dict | None:
    """Linguagem regional/coloquial reconhecida no relato (guardada pelo analista; é só intensidade, nunca risco)."""
    ev = s.exec(select(Evento).where(Evento.sessao_id == sid, Evento.origem == "analista")
                .order_by(Evento.id.desc())).first()
    return json.loads(ev.dados_json).get("linguagem") if ev else None
