"""Linguagem coloquial, regional e de baixo calão: léxico de expressões ligadas aos itens do BAT.

Por que existe: as pessoas dizem "tô no bagaço", "cansado pra burro" ou "de saco cheio do trampo", e não as frases do
questionário. O léxico (conhecimento/lexicon_regional.json) liga essas expressões aos itens, marca a INTENSIDADE
(gíria, hipérbole, baixo calão) e separa o que é intensificador do que é sintoma.

Regras de interpretação (também repassadas aos agentes de IA):
- palavrão e hipérbole são intensidade da linguagem: não indicam agressividade, diagnóstico nem risco à vida;
- risco à vida NÃO é decidido aqui: é verificado à parte (api/seguranca.py e pelo analista);
- o léxico é um RASCUNHO a ser revisado pela psicóloga e por falantes de cada região.

O texto do paciente não é alterado: guardamos só a posição do trecho encontrado."""
import json
import re
import unicodedata
from functools import lru_cache

from .config import PASTA_CONHECIMENTO


def normalizar(t: str) -> str:
    """Minúsculas e sem acentos, mantendo o MESMO tamanho (para as posições valerem no texto original)."""
    saida = []
    for ch in t:
        base = "".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c)).lower()
        saida.append(base[:1] if base else ch.lower())
    return "".join(saida)


def _regex(padrao: str) -> re.Pattern:
    palavras = normalizar(padrao).split()
    partes = ["(?:pra|para)" if w == "pra" else re.escape(w) for w in palavras]
    return re.compile(r"(?<!\w)" + r"\s+".join(partes) + r"(?!\w)")


@lru_cache
def _base() -> dict:
    return json.loads((PASTA_CONHECIMENTO / "lexicon_regional.json").read_text(encoding="utf-8"))


@lru_cache
def _compilado() -> dict:
    b = _base()
    dim_de = {i["id"]: i["dimensao"] for i in json.loads(
        (PASTA_CONHECIMENTO / "itens_expressoes.json").read_text(encoding="utf-8"))["itens"]}
    exp = []
    for g in b["expressoes"]:
        dims = list(dict.fromkeys(dim_de[i] for i in g["itens"]))
        for p in g["padroes"]:
            exp.append({"padrao": p, "re": _regex(p), "categoria": g["categoria"], "intensidade": g["intensidade"],
                        "itens": g["itens"], "dimensoes": dims, "equivale": g["equivale"], "uso": g["uso"]})
    return {"expressoes": exp,
            "intensificadores": [(x, _regex(x["expressao"])) for x in b["intensificadores"]],
            "palavroes": [(x, _regex(x["termo"])) for x in b["palavroes"]],
            "trabalho": [(t, _regex(t)) for t in b["trabalho"]]}


def total_de_expressoes() -> int:
    return len(_compilado()["expressoes"])


def expressoes_para_indice() -> list[dict]:
    """Uma entrada por (expressão, item), para a busca por similaridade (RAG de itens) encontrar a gíria também."""
    return [{"item": i, "dimensao": _dim_de_item()[i], "texto": e["padrao"], "origem": "léxico"}
            for e in _compilado()["expressoes"] for i in e["itens"]]


def _achar(regex: re.Pattern, original: str, norm: str):
    return [(m.start(), m.end(), original[m.start():m.end()]) for m in regex.finditer(norm)]


def detectar(texto: str) -> dict:
    """Procura expressões, intensificadores, palavrões e gírias de trabalho. Devolve também um resumo em texto."""
    norm = normalizar(texto)
    if len(norm) != len(texto):                     # proteção: sem posições confiáveis, não destaca
        norm = texto.lower()
    c = _compilado()
    brutos = []
    for e in c["expressoes"]:
        for ini, fim, trecho in _achar(e["re"], texto, norm):
            brutos.append({"expressao": e["padrao"], "trecho": trecho, "inicio": ini, "fim": fim, "categoria": e["categoria"],
                           "intensidade": e["intensidade"], "itens": e["itens"], "dimensoes": e["dimensoes"],
                           "equivale": e["equivale"], "uso": e["uso"]})
    brutos.sort(key=lambda h: (h["inicio"], -(h["fim"] - h["inicio"])))
    expressoes, ate = [], -1
    for h in brutos:                                 # se duas expressões se sobrepõem, fica a mais longa
        if h["inicio"] >= ate:
            expressoes.append(h); ate = h["fim"]
    intens = [{"expressao": x["expressao"], "trecho": t, "grau": x["grau"], "nota": x["nota"]}
              for x, rx in c["intensificadores"] for _, _, t in _achar(rx, texto, norm)]
    pal = [{"termo": x["termo"], "trecho": t, "grau": x["grau"]} for x, rx in c["palavroes"] for _, _, t in _achar(rx, texto, norm)]
    trab = sorted({t for t, rx in c["trabalho"] if rx.search(norm)})
    return {"expressoes": expressoes, "intensificadores": intens, "palavroes": pal, "termos_de_trabalho": trab,
            "resumo": resumo_em_texto(expressoes, intens, pal, trab)}


def resumo_em_texto(expressoes, intens, pal, trab) -> str:
    partes = []
    for h in expressoes:
        partes.append(f'"{h["trecho"]}" ({h["categoria"].replace("_", " ")}, intensidade {h["intensidade"]}): {h["equivale"]} '
                      f'→ itens {", ".join(h["itens"])}')
    if intens:
        partes.append("intensificadores: " + ", ".join(sorted({x["trecho"] for x in intens})) + " (reforçam a intensidade; não são sintoma)")
    if pal:
        partes.append("palavrões: " + ", ".join(sorted({x["trecho"] for x in pal})) + " (intensidade ou irritação; não indicam agressividade nem risco)")
    if trab:
        partes.append("gírias/termos de trabalho: " + ", ".join(trab))
    return "; ".join(partes) if partes else "nenhuma expressão coloquial ou regional do léxico"


def como_itens_rag(det: dict) -> list[dict]:
    """Converte as expressões encontradas no formato do RAG de itens (similaridade 1,0: correspondência exata)."""
    melhor = {}
    for h in det["expressoes"]:
        for i in h["itens"]:
            dim = h["dimensoes"][0]
            if i not in melhor:
                melhor[i] = {"item": i, "dimensao": _dimensao(i, h), "similaridade": 1.0, "trecho_relato": h["trecho"],
                             "texto_encontrado": h["expressao"], "origem": "léxico"}
    return list(melhor.values())


@lru_cache
def _dim_de_item() -> dict:
    return {i["id"]: i["dimensao"] for i in json.loads(
        (PASTA_CONHECIMENTO / "itens_expressoes.json").read_text(encoding="utf-8"))["itens"]}


def _dimensao(item: str, h: dict) -> str:
    return _dim_de_item()[item]
