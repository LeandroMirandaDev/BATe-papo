"""Porta de entrada das ferramentas dos agentes: protocolo MCP primeiro, chamada direta como plano B.

Cada função devolve (resultado, via), em que `via` é "MCP" ou "direto". Os agentes registram isso na linha do tempo
(aba Agentes), para mostrar onde o protocolo foi usado."""
import logging

from . import config as C
from . import servicos

log = logging.getLogger("pre_consulta.ferramentas")


def _chamar(nome: str, argumentos: dict, direto):
    if C.MCP_ATIVO:
        try:
            from .mcp_cliente import ponte
            return ponte.chamar(nome, argumentos), "MCP"
        except Exception as e:                       # MCP indisponível: o agente segue com a chamada direta
            log.warning("MCP indisponível para %s (%s); chamada direta", nome, e)
    return direto(**argumentos), "direto"


def buscar_normas(consulta: str, k: int = 4):
    return _chamar("buscar_normas", {"consulta": consulta, "k": k}, servicos.buscar_normas)


def buscar_ciencia(consulta: str, k: int = 3):
    return _chamar("buscar_ciencia", {"consulta": consulta, "k": k}, servicos.buscar_ciencia)


def interpretar_linguagem(texto: str):
    return _chamar("interpretar_linguagem", {"texto": texto}, servicos.interpretar_linguagem)


def buscar_pubmed(consultas: list[dict], max_artigos: int, anos: int):
    return _chamar("buscar_pubmed", {"consultas": consultas, "max_artigos": max_artigos, "anos": anos}, servicos.buscar_pubmed)
