"""Checagens automáticas do texto escrito pelo relator, antes de chegar à profissional."""
import re

# Linguagem de diagnóstico. "A pessoa tem" só é proibido quando seguido de um quadro clínico,
# para não barrar frases legítimas como "a pessoa tem relatado cansaço".
PROIBIDOS = [r"diagn[óo]stico d[eo]", r"\btranstorno", r"sofre de", r"\bportador", r"burnout confirmad",
             r"est[áa] com (burnout|depress|ansiedade)",
             r"(a pessoa|voc[êe]|o paciente|a paciente) tem (burnout|depress|ansiedade|s[íi]ndrome|um quadro)"]
TERMOS_PROIBIDOS = PROIBIDOS


def tem_diagnostico(texto: str) -> bool:
    return any(re.search(p, texto.lower()) for p in PROIBIDOS)
SECOES = ["descricao_demanda", "procedimento", "analise", "pontos_atencao"]


def _numeros(texto: str) -> set[str]:
    return {n.replace(",", ".") for n in re.findall(r"\d+[.,]\d+", texto)}


NUMEROS_EXTENSO = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "três": 3, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
                   "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12}


def itens_coerentes(texto: str, itens: list[str]) -> bool:
    """O texto não pode dar outra quantidade de itens aplicados, nem dizer que um item aplicado não foi aplicado."""
    for m in re.finditer(r"\b(\d+|" + "|".join(NUMEROS_EXTENSO) + r")\s+itens\b", texto, re.I):
        n = m.group(1).lower()
        n = int(n) if n.isdigit() else NUMEROS_EXTENSO[n]
        if n not in (len(itens), 3, 12, 23):                  # "3 itens por dimensão", "12 do BAT-12" e "23 do BAT" são permitidos
            return False
    for frase in re.split(r"(?<=[.!?;])\s+", texto):
        if re.search(r"n[ãa]o (foi|foram) aplicad|deixou de ser aplicad|n[ãa]o aplicad", frase, re.I):
            if any(re.search(rf"\b{i}\b", frase) for i in itens):
                return False
    return True


def checar(secoes: dict, permitidos: set[str], relatos: list[str], fontes_validas: set[int], itens: list[str] | None = None) -> dict:
    texto = " ".join(str(secoes.get(s, "")) for s in SECOES)
    baixo = texto.lower()
    resultado = {
        "estrutura_completa": all(str(secoes.get(s, "")).strip() for s in SECOES),
        "sem_diagnostico": not tem_diagnostico(texto),
        "numeros_fieis": _numeros(texto) <= {p.replace(",", ".") for p in permitidos},
        "relato_entre_aspas": any(f'"{r.strip()[:25]}' in texto or f"“{r.strip()[:25]}" in texto for r in relatos if r.strip()),
        "fontes_rastreaveis": {int(n) for n in re.findall(r"\[(\d+)\]", texto)} <= fontes_validas,
        "virgula_decimal": not re.search(r"\d\.\d", texto),
    }
    if itens is not None:
        resultado["itens_coerentes"] = itens_coerentes(texto, itens)
    resultado["aprovado"] = all(resultado.values())
    return resultado


TERMOS_CERTEZA = ["certamente", "com certeza", "confirma o", "confirma a", "comprova", "sem dúvida", "sem dúvidas",
                  "corrobora", "corroboram"]
# Hipóteses ("sugere um quadro de burnout") são permitidas. Classificar a gravidade ou o estágio, não:
GRAVIDADE = [r"est[áa]gio (inicial|intermedi[áa]rio|avan[çc]ado|grave|severo)", r"\bgrau (leve|moderado|grave|severo)",
             r"burnout (leve|moderado|grave|severo|avan[çc]ado)", r"esgotamento (grave|severo|avan[çc]ado)",
             r"quadro (grave|severo|avan[çc]ado)", r"\bem fase (inicial|avan[çc]ada)"]


def classifica_gravidade(texto: str) -> bool:
    return any(re.search(p, texto.lower()) for p in GRAVIDADE)


def _textos_analise(c: dict) -> list[str]:
    partes = [c.get("abertura", ""), c.get("o_que_o_relato_mostra", ""), c.get("coerencia", ""), c.get("cuidados", ""), c.get("limitacoes", "")]
    partes += [d.get("leitura", "") for d in c.get("leitura_por_dimensao", [])]
    partes += [t.get("comentario", "") for t in c.get("comentarios_trechos", [])]
    partes += list(c.get("pontos_a_explorar", [])) + list(c.get("sugestoes_de_conversa", []))
    partes += [e.get("afirmacao", "") for e in c.get("evidencias", [])]
    return [str(p) for p in partes]


def checar_analise(c: dict, permitidos: set[str], fontes_validas: set[int]) -> dict:
    """Checagens da análise de apoio. O texto é mais livre e acolhedor, mas continua sem diagnóstico,
    sem certezas clínicas, com números fiéis e fontes rastreáveis."""
    texto = " ".join(_textos_analise(c))
    baixo = texto.lower()
    citadas = {int(n) for n in re.findall(r"\[(\d+)\]", texto)} | {int(e.get("fonte", 0)) for e in c.get("evidencias", [])}
    resultado = {
        "estrutura_completa": all(c.get(k) for k in ["abertura", "leitura_por_dimensao", "pontos_a_explorar", "evidencias", "limitacoes"]),
        "sem_diagnostico": not tem_diagnostico(texto),
        "tom_de_hipotese": not any(t in baixo for t in TERMOS_CERTEZA),
        "sem_classificar_gravidade": not classifica_gravidade(texto),
        "numeros_fieis": _numeros(texto) <= {p.replace(",", ".") for p in permitidos},
        "fontes_rastreaveis": bool(citadas) and citadas <= fontes_validas,
    }
    resultado["aprovado"] = all(resultado.values())
    return resultado
