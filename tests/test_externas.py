"""Agentes pesquisador (PubMed), tradutor (Claude) e revisor de tradução, com o PubMed e a IA SIMULADOS.
Nenhum teste acessa a internet. Também confere a regra de privacidade: nada do relato sai do computador."""
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from api import config as C
from api.agentes import llm, revisor_traducao, tradutor
from api.externas import pubmed
from api.main import app

ESEARCH = {"esearchresult": {"count": "2", "idlist": ["90000001", "90000002"]}}
EFETCH = """<?xml version="1.0"?>
<PubmedArticleSet>
 <PubmedArticle><MedlineCitation Status="MEDLINE" Owner="NLM"><PMID Version="1">90000001</PMID>
  <Article><Journal><JournalIssue><PubDate><Year>2024</Year></PubDate></JournalIssue><Title>Journal of Occupational Health (fictício)</Title></Journal>
   <ArticleTitle>Recovery and exhaustion in burnout: a systematic review</ArticleTitle>
   <Abstract><AbstractText Label="BACKGROUND">Exhaustion is a core dimension of <i>burnout</i>.</AbstractText>
   <AbstractText Label="RESULTS">Detachment was not associated with exhaustion in 12 of 30 studies (40%).</AbstractText></Abstract>
   <AuthorList><Author><LastName>Silva</LastName></Author><Author><LastName>Costa</LastName></Author></AuthorList>
   <PublicationTypeList><PublicationType>Journal Article</PublicationType><PublicationType>Systematic Review</PublicationType></PublicationTypeList>
  </Article></MedlineCitation></PubmedArticle>
 <PubmedArticle><MedlineCitation><PMID Version="1">90000002</PMID>
  <Article><Journal><JournalIssue><PubDate><MedlineDate>2023 Jan-Feb</MedlineDate></PubDate></JournalIssue><Title>Revista fictícia</Title></Journal>
   <ArticleTitle>Mental distance and cognitive impairment at work</ArticleTitle>
   <Abstract><AbstractText>Mental distance may predict cognitive impairment.</AbstractText></Abstract>
   <AuthorList><Author><LastName>Souza</LastName></Author></AuthorList>
  </Article></MedlineCitation></PubmedArticle>
 <PubmedArticle><MedlineCitation><PMID Version="1">90000003</PMID>
  <Article><ArticleTitle>Sem resumo</ArticleTitle></Article></MedlineCitation></PubmedArticle>
</PubmedArticleSet>"""

TRAD = {"Recovery and exhaustion in burnout: a systematic review": "Recuperação e exaustão no burnout: uma revisão sistemática",
        "Background: Exhaustion is a core dimension of burnout.\nResults: Detachment was not associated with exhaustion in 12 of 30 studies (40%).":
        "Contexto: A exaustão é uma dimensão central do burnout.\nResultados: O desligamento não foi associado à exaustão em 12 de 30 estudos (40%).",
        "Mental distance and cognitive impairment at work": "Distância mental e comprometimento cognitivo no trabalho",
        "Mental distance may predict cognitive impairment.": "A distância mental pode prever comprometimento cognitivo."}

RELATO = "Chego em casa esgotada e sem energia nenhuma, durmo mal e acordo cansada todos os dias."


class Simulador:
    """Faz o papel do PubMed e do modelo de IA (Claude). Guarda tudo o que foi enviado, para conferir a privacidade."""

    def __init__(self, pubmed_fora=False):
        self.enviado, self.chamadas_traducao, self.pubmed_fora = [], 0, pubmed_fora

    def get(self, url, params=None, timeout=None):
        self.enviado.append(str(params))
        if self.pubmed_fora:
            raise httpx.ConnectError("sem internet")
        req = httpx.Request("GET", url)
        if url.endswith("esearch.fcgi"):
            return httpx.Response(200, json=ESEARCH, request=req)
        return httpx.Response(200, text=EFETCH, request=req)

    def estruturado(self, sistema, usuario, ferramenta, **k):
        """IA falsa: responde só ao que o teste precisa (roteiro, análise, revisão, tradução); o resto 'cai' (LLM indisponível)."""
        nome = ferramenta["name"]
        if nome == "traduzir":
            self.chamadas_traducao += 1
            self.enviado.append(usuario)                       # o que vai para a IA na tradução: só texto de artigo
            titulo = usuario.split("TÍTULO: ")[1].split("\n")[0]
            resumo = usuario.split("RESUMO:\n")[1].split("\n\nSUA TRADUÇÃO")[0]
            return {"titulo": TRAD.get(titulo, titulo), "resumo": TRAD.get(resumo, resumo)}, (5, 5)
        if nome == "revisar_traducao":
            return {"aprovado": True, "problemas": []}, (1, 1)
        if nome == "planejar_analise":
            return {"destaques": ["exaustão"], "hipoteses": ["recuperação"], "fontes_uteis": [1], "perguntas": ["sono?"]}, (1, 1)
        if nome == "escrever_analise":
            pub = [int(x) for x in re.findall(r"\[(\d+)\] ARTIGO RECENTE DO PUBMED", usuario)]
            cit = f" Uma revisão recente [{pub[0]}] aponta relação entre exaustão e recuperação." if pub else ""
            return {"abertura": "Exaustão chama atenção [1]." + cit, "leitura_por_dimensao": [{"dimensao": "Exaustão", "leitura": "Cansaço."}],
                    "o_que_o_relato_mostra": "O relato fala de cansaço.", "coerencia": "Relato e respostas convergem.",
                    "comentarios_trechos": [], "pontos_a_explorar": ["Vale explorar o sono [1]."],
                    "sugestoes_de_conversa": ["Como tem dormido?"], "cuidados": "Observar o sono.",
                    "evidencias": [{"afirmacao": "Recuperação insuficiente se associa à exaustão.", "fonte": pub[0] if pub else 1}],
                    "limitacoes": "O BAT-12 é uma triagem."}, (1, 1)
        if nome == "revisar":
            return {"aprovado": True, "problemas": []}, (1, 1)
        raise llm.LLMIndisponivel("simulado: sem resposta para " + nome)


@pytest.fixture
def externas(monkeypatch):
    sim = Simulador()
    monkeypatch.setattr(C, "PESQUISA_ATIVA", True)
    monkeypatch.setattr(C, "MCP_ATIVO", False)                       # o PubMed simulado vive neste processo, não no subprocesso MCP
    monkeypatch.setattr(C, "N8N_ATIVO", False)
    monkeypatch.setattr(pubmed.httpx, "get", sim.get)
    monkeypatch.setattr(pubmed.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "ativo", lambda: True)
    monkeypatch.setattr(llm, "estruturado", sim.estruturado)
    return sim


def _sessao_completa(c, codigo, respostas=4):
    sid = c.post("/sessoes", json={"codigo": codigo}).json()["id"]
    r = c.post(f"/sessoes/{sid}/relato", json={"texto": RELATO}).json()
    c.post(f"/sessoes/{sid}/respostas", json={"respostas": {i["item"]: respostas for i in r["itens"]}})
    return sid


def test_pubmed_interpreta_xml_e_ignora_artigo_sem_resumo():
    arts = pubmed.interpretar(EFETCH)
    assert [a["pmid"] for a in arts] == ["90000001", "90000002"]
    assert "Background: Exhaustion is a core dimension of burnout." in arts[0]["resumo"] and arts[0]["tipo"] == "Systematic Review"
    assert arts[0]["autores"] == "Silva et al." and arts[1]["ano"] == "2023"


# ------------------------------------------------------------------ unidades
def test_revisor_de_traducao_codigo_pega_numero_e_negacao():
    en = "Detachment was not associated with exhaustion in 12 of 30 studies (0.45)."
    ok = revisor_traducao.checar_codigo(en, "O desligamento não foi associado à exaustão em 12 de 30 estudos (0,45).")
    assert ok["aprovado"], ok
    ruim = revisor_traducao.checar_codigo(en + " No effect was found.", "O desligamento foi associado à exaustão em 12 de 13 estudos (0,45). Efeito encontrado.")
    assert not ruim["numeros_preservados"] and not ruim["negacoes_preservadas"]


def test_tradutor_aplica_correcao_do_revisor_ia(monkeypatch):
    """Conversa tradutor ↔ revisor: a IA aponta a negação invertida e o tradutor corrige."""
    monkeypatch.setattr(llm, "ativo", lambda: True)
    monkeypatch.setattr(llm, "estruturado", lambda *a, **k: ({"aprovado": False, "problemas": [
        {"trecho": "foi associado", "problema": "negação perdida", "correcao": "não foi associado"}]}, (1, 1)))
    rev = revisor_traducao.revisar("It was not associated.", "Ele foi associado.")
    assert not rev["aprovado"] and rev["por"] == "código + IA"
    texto, feitas = tradutor.corrigir("Ele foi associado.", rev["problemas"])
    assert texto == "Ele não foi associado." and feitas == ["foi associado"]
    assert revisor_traducao.checar_codigo("It was not associated.", texto)["aprovado"]


def _limpar_traducoes():
    from sqlmodel import Session, select
    from api import banco
    from api.banco import Artigo
    with Session(banco.motor) as s:                                   # apaga traduções guardadas por outros testes
        for a in s.exec(select(Artigo)):
            a.resumo_pt = a.titulo_pt = None; s.add(a)
        s.commit()


# ------------------------------------------------------------------ fluxo completo
def test_fluxo_com_pubmed_traducao_e_linha_do_tempo(externas):
    with TestClient(app) as c:
        sid = _sessao_completa(c, "P-EXT1")
        info = c.get(f"/sessoes/{sid}").json()
        assert info["docs_estado"] == "pronto", info
        msgs = c.get(f"/sessoes/{sid}/mensagens").json()
        pares = [(m["de"], m["para"]) for m in msgs]
        for par in [("seguranca", "analista"), ("bat12", "orquestrador (LangGraph)"), ("orquestrador (LangGraph)", "todos"),
                    ("orquestrador (LangGraph)", "relator"), ("pesquisador", "apoio"), ("orquestrador (LangGraph)", "tradutor"),
                    ("tradutor", "revisor de tradução"), ("revisor de tradução", "tradutor"),
                    ("orquestrador (LangGraph)", "profissional")]:
            assert par in pares, (par, pares)
        html = c.get(f"/sessoes/{sid}/analise.html").text
        assert "Artigos recentes citados (PubMed)" in html and "https://pubmed.ncbi.nlm.nih.gov/9000000" in html
        assert "Tradução automática: IA" in html or "IA (" in html
        assert "revisão sistemática" in html or "distanciamento mental" in html            # resumo traduzido aparece
    # privacidade: o relato e o código do paciente não saíram para o PubMed (só termos de busca)
    enviado = " ".join(e for e in externas.enviado if e.startswith("{")).lower()
    for palavra in ["esgotada", "energia", "durmo", "p-ext1"]:
        assert palavra not in enviado, palavra


def test_traducao_guardada_nao_gasta_chamada(externas):
    _limpar_traducoes()
    with TestClient(app) as c:
        _sessao_completa(c, "P-EXT2")
        antes = externas.chamadas_traducao
        assert antes > 0
        sid = _sessao_completa(c, "P-EXT3")
        assert externas.chamadas_traducao == antes                   # mesmos artigos: usa a tradução guardada
        assert c.get(f"/sessoes/{sid}").json()["docs_estado"] == "pronto"


def test_pubmed_fora_do_ar_usa_artigos_guardados(externas):
    with TestClient(app) as c:
        _sessao_completa(c, "P-EXT4")                                # guarda os artigos no banco
        externas.pubmed_fora = True
        sid = _sessao_completa(c, "P-EXT5")
        assert c.get(f"/sessoes/{sid}").json()["docs_estado"] == "pronto"
        msgs = c.get(f"/sessoes/{sid}/mensagens").json()
        assert any(m["de"] == "pesquisador" and "PubMed indisponível" in m["texto"] + str(m.get("dados")) or "artigos já guardados" in str(m)
                   for m in msgs), msgs


def test_sem_ia_o_resumo_fica_em_ingles(externas, monkeypatch):
    _limpar_traducoes()
    chamadas = externas.chamadas_traducao
    original = externas.estruturado
    def sem_traducao(sistema, usuario, ferramenta, **k):
        if ferramenta["name"] == "traduzir":
            raise llm.LLMIndisponivel("simulado")
        return original(sistema, usuario, ferramenta, **k)
    monkeypatch.setattr(llm, "estruturado", sem_traducao)
    with TestClient(app) as c:
        sid = _sessao_completa(c, "P-EXT6")
        assert c.get(f"/sessoes/{sid}").json()["docs_estado"] == "pronto"
        assert "Resumo no idioma original" in c.get(f"/sessoes/{sid}/analise.html").text
    assert externas.chamadas_traducao == chamadas


def test_pesquisa_desligada_nao_chama_o_pubmed(externas, monkeypatch):
    monkeypatch.setattr(C, "PESQUISA_ATIVA", False)
    with TestClient(app) as c:
        sid = _sessao_completa(c, "P-EXT7")
        assert c.get(f"/sessoes/{sid}").json()["docs_estado"] == "pronto"
    assert not any("esearch" in e or "retmode" in e for e in externas.enviado)
