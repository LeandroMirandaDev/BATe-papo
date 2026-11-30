"""Cliente do PubMed (E-utilities do NCBI/NIH): busca artigos e baixa título e resumo.

Documentação: https://www.ncbi.nlm.nih.gov/books/NBK25497/
Limite: 3 requisições por segundo sem chave (10 com NCBI_API_KEY). Envia apenas termos de busca."""
import time
import xml.etree.ElementTree as ET

import httpx

from .. import config as C
from . import ExternaIndisponivel

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
_ultima = [0.0]


def _get(utilidade: str, params: dict) -> httpx.Response:
    espera = (0.11 if C.NCBI_API_KEY else 0.35) - (time.time() - _ultima[0])
    if espera > 0:
        time.sleep(espera)                       # respeita o limite de requisições por segundo
    params = {**params, "tool": C.NCBI_TOOL}
    if C.NCBI_EMAIL:
        params["email"] = C.NCBI_EMAIL
    if C.NCBI_API_KEY:
        params["api_key"] = C.NCBI_API_KEY
    try:
        r = httpx.get(BASE + utilidade, params=params, timeout=C.TIMEOUT_EXTERNAS)
    except httpx.HTTPError as e:
        raise ExternaIndisponivel(f"PubMed inacessível ({type(e).__name__})") from e
    finally:
        _ultima[0] = time.time()
    if r.status_code != 200:
        raise ExternaIndisponivel(f"PubMed respondeu {r.status_code}")
    return r


def buscar(termo: str, maximo: int = 5, anos: int = 5) -> list[str]:
    """ESearch: devolve PMIDs, do mais relevante ao menos relevante."""
    r = _get("esearch.fcgi", {"db": "pubmed", "term": termo, "retmax": maximo, "retmode": "json",
                              "sort": "relevance", "datetype": "pdat", "reldate": anos * 365})
    try:
        return r.json()["esearchresult"]["idlist"]
    except Exception as e:
        raise ExternaIndisponivel("resposta inesperada do PubMed (busca)") from e


def _texto(no) -> str:
    return " ".join("".join(no.itertext()).split()) if no is not None else ""


def _ano(art) -> str:
    for caminho in ("Article/Journal/JournalIssue/PubDate/Year", "Article/ArticleDate/Year"):
        no = art.find(caminho)
        if no is not None and no.text:
            return no.text
    md = art.find("Article/Journal/JournalIssue/PubDate/MedlineDate")
    return (md.text or "")[:4] if md is not None else ""


def interpretar(xml: str) -> list[dict]:
    """Transforma o XML do EFetch em uma lista de artigos (só os que têm resumo)."""
    try:
        raiz = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ExternaIndisponivel("resposta inesperada do PubMed (artigos)") from e
    artigos = []
    for pa in raiz.iter("PubmedArticle"):
        mc = pa.find("MedlineCitation")
        if mc is None:
            continue
        partes = []
        for ab in mc.findall("Article/Abstract/AbstractText"):
            rot = ab.get("Label")
            t = _texto(ab)
            if t:
                partes.append(f"{rot.capitalize()}: {t}" if rot else t)
        if not partes:
            continue
        autores = [a.findtext("LastName") for a in mc.findall("Article/AuthorList/Author") if a.findtext("LastName")]
        tipos = [_texto(t) for t in mc.findall("Article/PublicationTypeList/PublicationType")]
        tipo = next((t for t in ("Systematic Review", "Meta-Analysis", "Review", "Randomized Controlled Trial") if t in tipos),
                    tipos[0] if tipos else "")
        artigos.append({
            "pmid": mc.findtext("PMID"),
            "titulo": _texto(mc.find("Article/ArticleTitle")),
            "resumo": "\n".join(partes),
            "ano": _ano(mc),
            "revista": _texto(mc.find("Article/Journal/Title")) or _texto(mc.find("Article/Journal/ISOAbbreviation")),
            "autores": (autores[0] + (" et al." if len(autores) > 1 else "")) if autores else "",
            "tipo": tipo,
        })
    return artigos


def baixar(pmids: list[str]) -> list[dict]:
    """EFetch: título, resumo, revista, ano, autores e tipo de publicação."""
    if not pmids:
        return []
    r = _get("efetch.fcgi", {"db": "pubmed", "id": ",".join(pmids), "rettype": "abstract", "retmode": "xml"})
    por_pmid = {a["pmid"]: a for a in interpretar(r.text)}
    return [por_pmid[p] for p in pmids if p in por_pmid]


def url(pmid: str) -> str:
    return f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
