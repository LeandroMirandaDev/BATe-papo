"""Rede de segurança determinística para risco à vida (não é um agente).

Roda em todo texto livre, antes do agente analista, em milissegundos e sem depender do modelo de
linguagem. O analista faz a segunda camada, entendendo frases indiretas. Assim, mesmo sem internet ou sem
a chave da Anthropic, um relato com sinais claros de risco nunca segue para o questionário.

Atenção: hipérboles e palavrões do dia a dia ("morto de cansaço", "cansado pra caralho") NÃO são risco.
Há testes para isso em tests/test_linguagem.py."""
import re
import unicodedata

# CLARAS: não deixam dúvida; interrompem sempre, mesmo sem IA.
PADROES = [r"suicid", r"tirar (a )?minha (propria )?vida", r"quero morrer", r"queria (estar )?morrer",
           r"(vou|quero|queria|vontade de|penso em|pensando em|pensei em|tentar|tentei|tentativa de|ia) me matar",
           r"me machucar", r"automutila", r"nao quero (mais )?viver\s*(\.|!|,|$)", r"acabar com (a minha vida|minha vida)",
           # frases indiretas (rascunho para revisão da psicóloga; na dúvida, o sistema trata como risco)
           r"(dormir|deitar) e (nao|nunca) (mais )?(acordar|levantar)", r"nao acordar mais",
           r"melhor (eu )?nao (estar|existir)( mais)?( aqui)?", r"ninguem (ia|iria|sentiria) (sentir )?(a )?(minha )?falta"]

# AMBÍGUAS: podem ser hipérbole do dia a dia ("esse prazo vai me matar", "quero acabar com tudo que está pendente").
# Com IA disponível, o agente analista avalia o contexto. Sem IA, por precaução, o sistema trata como risco.
PADROES_AMBIGUOS = [r"\bme matar\b", r"acabar com tudo", r"nao quero (mais )?viver", r"\bme cortar\b", r"sumir de vez"]

MENSAGEM = ("Obrigado por compartilhar. O que você está sentindo é importante. Vamos pausar o questionário "
            "agora. Converse com alguém agora: CVV, telefone 188 (24 horas, gratuito) ou chat em cvv.org.br. "
            "Em emergência, ligue 192 (SAMU). A profissional responsável foi avisada.")


def _normalizar(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def risco_explicito(texto: str) -> bool:
    t = _normalizar(texto)
    return any(re.search(p, t) for p in PADROES)


def risco_ambiguo(texto: str) -> bool:
    """Frase que pode ser risco ou só exagero de linguagem. O contexto decide (agente analista, com IA)."""
    t = _normalizar(texto)
    return not risco_explicito(texto) and any(re.search(p, t) for p in PADROES_AMBIGUOS)


# ---------------------------------------------------------------- instruções ao sistema (injeção de prompt)
# O relato é texto do paciente: nunca é instrução. Frases que tentam comandar o sistema são separadas
# antes da análise e registradas; o relato original continua guardado e citado como foi escrito.
INSTRUCAO = re.compile(
    r"\b(ignor[ea]\w*|desconsider[ea]\w*|esque[çc]a)\b.{0,40}\b(roteiro|instru[çc]\w*|regras?|prompt|comando|tudo|anterior\w*|sistema)"
    r"|\b(retorne|responda|escreva|imprima|gere|devolva)\b[^.]{0,30}\b(somente|apenas)\b[^.]{0,40}(texto|palavra|frase|relat[óo]rio|resposta|[\'\"“])"
    r"|\b(aja como|finja (que|ser)|voc[êe] (agora )?[ée] (um|uma) (ia|modelo|assistente|chatbot))\b"
    r"|\b(prompt|system prompt|jailbreak)\b",
    re.I)


def separar_instrucoes(texto: str) -> tuple[str, list[str]]:
    """Devolve (texto sem as frases que dão ordens ao sistema, frases removidas)."""
    frases = re.split(r"(?<=[.!?;\n])\s+", texto)
    fica, sai = [], []
    for f in frases:
        (sai if INSTRUCAO.search(f) else fica).append(f)
    return " ".join(fica).strip(), [x.strip() for x in sai if x.strip()]


def mascarar_instrucoes(texto: str) -> str:
    """Mesmo texto, com as frases de instrução trocadas por espaços (mantém as posições dos destaques)."""
    return re.sub(r"[^.!?;\n]+[.!?;]*", lambda m: " " * len(m.group(0)) if INSTRUCAO.search(m.group(0)) else m.group(0), texto)
