"""BAT-12: versão curta e validada do Burnout Assessment Tool (substitui a rede neural e o seletor de itens).

São sempre os mesmos 12 itens, 3 por dimensão, e o escore de cada dimensão é a MÉDIA dos seus itens
(escala de 1 = nunca a 5 = sempre). Não há estimativa nem modelo: o que a pessoa respondeu é o que o relatório mostra.

Itens do BAT-12 (Hadžibajramović, Schaufeli e De Witte, 2022), na numeração do BAT-23 usada neste projeto:
  exaustão ........... EX1, EX3, EX4   → BAT1, BAT3, BAT4
  distanciamento ..... MD1, MD3, MD5   → BAT9, BAT11, BAT13
  prejuízo cognitivo . CI1, CI4, CI5   → BAT14, BAT17, BAT18
  prejuízo emocional . EI1, EI2, EI5   → BAT19, BAT20, BAT23

Pontos de corte do total do BAT-12 (Schaufeli et al., 2023, amostras da Holanda, Bélgica e Finlândia):
2,54 (risco) e 2,96 (burnout elevado). São provisórios: não há cortes validados para o Brasil."""
import json
from functools import lru_cache

import pandas as pd

from .config import RAIZ
from .rag.indice import base_itens

ITENS_POR_DIMENSAO = {
    "Exaustão": ["BAT1", "BAT3", "BAT4"],
    "Distanciamento": ["BAT9", "BAT11", "BAT13"],
    "Cognitivo": ["BAT14", "BAT17", "BAT18"],
    "Emocional": ["BAT19", "BAT20", "BAT23"],
}
DIMENSOES = list(ITENS_POR_DIMENSAO)
ITENS = [i for its in ITENS_POR_DIMENSAO.values() for i in its]          # ordem de aplicação: por dimensão
CORTES_TOTAL = (2.54, 2.96)                                              # (risco, elevado) — provisórios
NOME_DIMENSAO = {"Exaustão": "exaustão", "Distanciamento": "distanciamento mental",
                 "Cognitivo": "prejuízo cognitivo", "Emocional": "prejuízo emocional"}
CSV_REFERENCIA = RAIZ / "dados" / "bat_workers_ppfi_brasil.csv"


def itens_aplicados() -> list[dict]:
    """Os 12 itens, na ordem de aplicação, no formato que o restante do sistema espera."""
    dim_de = {i: d for d, its in ITENS_POR_DIMENSAO.items() for i in its}
    return [{"item": i, "dimensao": dim_de[i], "motivo": "item do BAT-12 (aplicado sempre)"} for i in ITENS]


def texto_dos_itens() -> dict:
    return {i["id"]: i["texto"] for i in base_itens()["itens"]}


@lru_cache
def _referencia() -> pd.DataFrame:
    """Escores BAT-12 dos trabalhadores brasileiros do dataset (Mendeley), para os percentis."""
    df = pd.read_csv(CSV_REFERENCIA)[ITENS].apply(pd.to_numeric, errors="coerce").dropna()
    ref = pd.DataFrame({d: df[its].mean(axis=1) for d, its in ITENS_POR_DIMENSAO.items()})
    ref["Total"] = df[ITENS].mean(axis=1)
    return ref


def _percentil(coluna: str, v: float) -> int:
    return int(round(100 * (_referencia()[coluna] < v).mean()))


def faixa_total(total: float) -> str:
    """Descreve onde o total fica em relação aos cortes provisórios. Descrição de números, não classificação clínica."""
    r, e = CORTES_TOTAL
    if total >= e:
        return "acima do segundo ponto de corte provisório (2,96)"
    if total >= r:
        return "entre os dois pontos de corte provisórios (2,54 e 2,96)"
    return "abaixo do primeiro ponto de corte provisório (2,54)"


def calcular(respostas: dict) -> dict:
    """respostas: {"BAT1": 4, ...} com exatamente os 12 itens do BAT-12 (valores de 1 a 5)."""
    if set(respostas) != set(ITENS):
        raise ValueError(f"Responda exatamente aos 12 itens do BAT-12: {ITENS}")
    if any(not 1 <= int(v) <= 5 for v in respostas.values()):
        raise ValueError("As respostas devem estar entre 1 e 5.")
    escores = {d: round(sum(respostas[i] for i in its) / len(its), 2) for d, its in ITENS_POR_DIMENSAO.items()}
    total = round(sum(respostas.values()) / len(respostas), 2)
    return {"escores": escores,
            "percentis": {d: _percentil(d, v) for d, v in escores.items()},
            "itens_por_dimensao": {d: len(its) for d, its in ITENS_POR_DIMENSAO.items()},
            "total": total, "percentil_total": _percentil("Total", total), "faixa": faixa_total(total),
            "modelo": "BAT-12 (média dos itens)"}


def tamanho_da_referencia() -> int:
    return int(len(_referencia()))


def resumo_para_saude() -> dict:
    return {"instrumento": "BAT-12", "itens": len(ITENS), "cortes_total": list(CORTES_TOTAL),
            "referencia_brasil_n": tamanho_da_referencia()}


def dump_itens() -> str:                          # usado nos testes e na documentação
    return json.dumps(ITENS_POR_DIMENSAO, ensure_ascii=False)


def br(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def numeros_permitidos(est: dict) -> set[str]:
    """Números que os textos escritos por IA podem citar (vírgula decimal): escores, total e pontos de corte."""
    nums = {br(v) for v in est["escores"].values()} | {br(est["total"])} | {br(c) for c in CORTES_TOTAL}
    nums |= {f"{v:.1f}".replace(".", ",") for v in list(est["escores"].values()) + [est["total"]]}      # arredondamentos aceitos
    return nums
