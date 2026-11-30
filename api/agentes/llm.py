"""Cliente do modelo de linguagem: Claude (API da Anthropic) usado pelo LangChain, com saída estruturada.

Cada agente descreve a resposta que espera como um esquema JSON ("ferramenta"). O LangChain (`ChatAnthropic`)
força o modelo a responder chamando essa ferramenta, e o resultado é conferido antes de seguir.

Modos (LLM_MODO no .env):
- anthropic: os agentes chamam o Claude (precisa de ANTHROPIC_API_KEY e internet);
- simulado: sem modelo de linguagem; cada agente usa o texto padrão escrito pelo código (testes e plano B).
Sem chave, o sistema também funciona em modo simulado. Se uma chamada falhar, o agente usa o texto padrão.

Privacidade: o relato do paciente É enviado à Anthropic nos agentes analista, relator e apoio (o tradutor só
recebe resumos de artigos públicos). Veja a seção "Privacidade e aspectos legais" do README."""
import json
import re

from .. import config as C


class LLMIndisponivel(RuntimeError):
    pass


_estado = {"ultimo_provedor": None, "ultimo_modelo": None, "forcar_ferramenta": True}


def ativo() -> bool:
    """O sistema deve usar o modelo de linguagem? (False no modo simulado ou sem chave)."""
    return C.LLM_MODO == "anthropic" and bool(C.ANTHROPIC_API_KEY)


def ultimo_provedor() -> str | None:
    return _estado["ultimo_provedor"]


def nome_provedor(p: str | None) -> str:
    return {"anthropic": "IA na nuvem (Claude)"}.get(p or "", "IA")


def modelo_anthropic(papel: str) -> str:
    """Modelo mais forte para a análise de apoio e os revisores; modelo rápido para o resto."""
    return C.ANTHROPIC_MODELO_APOIO if papel in ("apoio", "revisor") else C.ANTHROPIC_MODELO


def situacao() -> dict:
    """Para /saude e o painel técnico."""
    return {"modo": C.LLM_MODO, "anthropic": "chave configurada" if C.ANTHROPIC_API_KEY else "sem chave",
            "modelo": C.ANTHROPIC_MODELO, "modelo_apoio": C.ANTHROPIC_MODELO_APOIO, "ia_disponivel": ativo(),
            "framework": "LangChain (langchain-anthropic)"}


# ---------------------------------------------------------------- utilidades
def _json_do_texto(texto: str) -> dict:
    texto = re.sub(r"```(?:json)?", "", texto or "")
    ini, fim = texto.find("{"), texto.rfind("}")
    if ini < 0 or fim <= ini:
        raise ValueError("Resposta sem JSON.")
    return json.loads(texto[ini:fim + 1])


def _faltando(resposta: dict, esquema: dict) -> list[str]:
    return [k for k in esquema.get("required", []) if k not in resposta]


def _chat(modelo: str, max_tokens: int):
    """Modelo de chat do LangChain. Função separada para os testes trocarem por um modelo falso."""
    from langchain_anthropic import ChatAnthropic
    # sem "temperature": modelos recentes da Anthropic não aceitam esse parâmetro
    return ChatAnthropic(model=modelo, api_key=C.ANTHROPIC_API_KEY, max_tokens=max_tokens,
                         timeout=C.ANTHROPIC_TIMEOUT, max_retries=2)


def _texto_da_mensagem(msg) -> str:
    c = getattr(msg, "content", "")
    if isinstance(c, str):
        return c
    return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in c)


# ---------------------------------------------------------------- entrada única dos agentes
def estruturado(sistema: str, usuario: str, ferramenta: dict, max_tokens: int = 1500,
                papel: str = "geral", temperatura: float = 0.2) -> tuple[dict, tuple]:
    """Pede uma resposta no formato de `ferramenta["input_schema"]`. Devolve (resposta, (tokens entrada, saída)).
    `temperatura` é aceito por compatibilidade, mas não é enviado (os modelos recentes não aceitam)."""
    if not ativo():
        raise LLMIndisponivel("Modelo de linguagem em modo simulado ou sem ANTHROPIC_API_KEY no .env.")
    import anthropic
    from langchain_core.messages import HumanMessage, SystemMessage

    modelo = modelo_anthropic(papel)
    chat = _chat(modelo, max_tokens)

    def chamar(forcar: bool):
        sist = sistema if forcar else sistema + f"\n\nIMPORTANTE: responda chamando a ferramenta `{ferramenta['name']}`."
        ligado = chat.bind_tools([ferramenta], tool_choice=ferramenta["name"] if forcar else "auto")
        return ligado.invoke([SystemMessage(content=sist), HumanMessage(content=usuario)])

    try:
        try:
            msg = chamar(_estado["forcar_ferramenta"])
        except anthropic.BadRequestError as e:
            if _estado["forcar_ferramenta"] and "tool_choice" in str(e):     # alguns modelos recusam a escolha forçada
                _estado["forcar_ferramenta"] = False
                msg = chamar(False)
            else:
                raise
    except LLMIndisponivel:
        raise
    except Exception as e:                      # qualquer falha da API vira "indisponível", com o motivo registrado
        raise LLMIndisponivel(f"Anthropic indisponível ({type(e).__name__}: {str(e)[:200]}).") from e

    uso = getattr(msg, "usage_metadata", None) or {}
    tokens = (uso.get("input_tokens"), uso.get("output_tokens"))
    chamada = next((c for c in (getattr(msg, "tool_calls", None) or []) if c.get("name") == ferramenta["name"]), None)
    resposta = chamada["args"] if chamada else _json_do_texto(_texto_da_mensagem(msg))
    faltam = _faltando(resposta, ferramenta["input_schema"])
    if faltam:
        raise ValueError(f"A resposta da Anthropic não trouxe os campos {faltam}")
    _estado["ultimo_provedor"], _estado["ultimo_modelo"] = "anthropic", modelo
    return resposta, tokens
