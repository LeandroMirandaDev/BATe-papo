"""Agente revisor de tradução: confere a tradução dos resumos do PubMed antes de chegarem à profissional.

Duas camadas: o código confere números, termos do BAT e tamanho; a IA procura erros de SENTIDO, que são
os perigosos num texto clínico (negação invertida, "pode estar associado" virando "causa", frase omitida)."""
import re

from . import llm

NEG_EN = re.compile(r"\b(not|no|without|neither|nor|none|never|lack of|absence of)\b|\bnon-", re.I)
NEG_PT = re.compile(r"\b(não|sem|nem|nenhum|nenhuma|nunca|ausência|falta de)\b|\bnão-", re.I)
TERMOS = [("mental distance", "distanciamento mental"), ("cognitive impairment", "prejuízo cognitivo"),
          ("emotional impairment", "prejuízo emocional"), ("burnout", "burnout")]


def _numeros_en(t):
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)                  # 1,234 → 1234
    return set(re.findall(r"\d+(?:\.\d+)?", t))


def _numeros_pt(t):
    t = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", t)                 # 1.234 → 1234
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)                       # 0,45 → 0.45
    return set(re.findall(r"\d+(?:\.\d+)?", t))


def checar_codigo(en: str, pt: str) -> dict:
    faltando = sorted(_numeros_en(en) - _numeros_pt(pt))
    n_en, n_pt = len(NEG_EN.findall(en)), len(NEG_PT.findall(pt))
    termos = [p for e, p in TERMOS if e in en.lower() and p not in pt.lower()]
    razao = len(pt) / max(1, len(en))
    c = {"numeros_preservados": not faltando, "termos_do_bat": not termos,
         "negacoes_preservadas": n_pt >= n_en - 1, "tamanho_coerente": 0.75 <= razao <= 1.7}
    c["aprovado"] = all(c.values())
    c["detalhes"] = {"numeros_faltando": faltando, "termos_faltando": termos, "negacoes_en": n_en, "negacoes_pt": n_pt,
                     "razao_tamanho": round(razao, 2)}
    return c


SISTEMA = """Você revisa a tradução (inglês → português do Brasil) do resumo de um artigo científico que será lido
por uma psicóloga. Compare ORIGINAL e TRADUÇÃO e aponte só ERROS REAIS de sentido:
1. Negação perdida ou invertida ("was not associated" virou "foi associado").
2. Grau de certeza alterado ("may suggest", "is associated with" virou "comprova", "causa").
3. Números, percentuais, intervalos ou valores de p diferentes do original.
4. Frase ou resultado omitido, ou informação acrescentada que não está no original.
5. Termos do BAT fora do padrão: mental distance = distanciamento mental; cognitive impairment = prejuízo cognitivo;
   emotional impairment = prejuízo emocional; burnout fica "burnout".
Estilo e pequenas escolhas de palavras NÃO são erros. Para cada erro, copie o trecho EXATO da tradução que está
errado e escreva a correção. Se estiver correta, aprovado = true e problemas = []."""

FERRAMENTA = {"name": "revisar_traducao", "description": "Resultado da revisão da tradução.",
              "input_schema": {"type": "object", "properties": {
                  "aprovado": {"type": "boolean"},
                  "problemas": {"type": "array", "items": {"type": "object", "properties": {
                      "trecho": {"type": "string", "description": "Trecho exato da tradução que está errado."},
                      "problema": {"type": "string"}, "correcao": {"type": "string"}},
                      "required": ["trecho", "problema", "correcao"]}}},
                  "required": ["aprovado", "problemas"]}}


def revisar(en: str, pt: str) -> dict:
    """Devolve {"aprovado", "checagens", "problemas", "por"}."""
    chk = checar_codigo(en, pt)
    dica = "" if chk["aprovado"] else f"\nO código já encontrou estes indícios (confira): {chk['detalhes']}"
    if not llm.ativo():
        return {"aprovado": chk["aprovado"], "checagens": chk, "problemas": [], "por": "código"}
    try:
        r, _ = llm.estruturado(SISTEMA, f"ORIGINAL:\n{en}\n\nTRADUÇÃO:\n{pt}{dica}", FERRAMENTA, max_tokens=700,
                               papel="revisor", temperatura=0.0)
    except Exception as e:
        return {"aprovado": chk["aprovado"], "checagens": chk, "problemas": [], "por": f"código (IA indisponível: {type(e).__name__})"}
    problemas = [p for p in r.get("problemas", []) if p.get("trecho") and p.get("correcao")]
    return {"aprovado": bool(r.get("aprovado")) and chk["aprovado"] and not problemas, "checagens": chk,
            "problemas": problemas, "por": "código + IA"}
