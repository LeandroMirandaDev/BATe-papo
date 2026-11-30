"""Contexto de execução do grafo (api/grafo.py): tudo que toca o banco fica aqui, para os nós ficarem limpos.

O orquestrador agora é o GRAFO LangGraph (api/grafo.py). Esta camada só carrega os dados da sessão, entrega ao grafo e
guarda os resultados. Plano de execução: relator (resumo) → pesquisador (PubMed via MCP/n8n) → apoio (análise, com revisor)
→ tradutor (resumos citados, com revisor de tradução) → aviso à profissional (n8n)."""
import json

from sqlmodel import Session

from . import banco, bat12, coerencia, n8n
from .banco import AnaliseApoio, Artigo, Relatorio, Sessao, registrar
from .sessao_dados import _forcas, _itens, _linguagem, _partes, _respostas


class Contexto:
    def __init__(self, s: Session, sid: int, etapa: str = "tudo"):
        self.s, self.sid, self.etapa = s, sid, etapa

    # ------------------------------------------------------------ utilidades usadas pelos nós
    def msg(self, de: str, para: str, texto: str, dados=None):
        banco.mensagem(self.s, self.sid, de, para, texto, dados)
        self.s.commit()

    def reg(self, origem: str, descricao: str, dados=None, tokens=(None, None)):
        registrar(self.s, self.sid, origem, descricao, dados, tokens)
        self.s.commit()

    def carregar(self) -> dict:
        resp = _respostas(self.s, self.sid)
        est = bat12.calcular(resp)
        est["respostas"] = resp
        coer = coerencia.comparar(_forcas(self.s, self.sid), est)
        estado = {"etapa": self.etapa, "partes": _partes(self.s, self.sid), "itens": _itens(self.s, self.sid), "est": est,
                  "coer": coer, "linguagem": _linguagem(self.s, self.sid)}
        self.s.commit()                                     # nenhuma transação aberta durante a IA
        return estado

    def sessao(self) -> Sessao:
        return self.s.get(Sessao, self.sid)

    # ------------------------------------------------------------ guardar resultados
    def salvar_resumo(self, rel: dict):
        reg = self.reg
        reg("rag_normas", "trechos usados pelo relator", {"fontes": rel["fontes"]})
        reg("relator", f"resumo redigido ({rel['origem']})", {"eventos": rel["eventos"]}, rel["tokens"])
        reg("validacao", "resumo " + ("aprovado" if rel["checagens"]["aprovado"] else "reprovado"), rel["checagens"])
        self.s.add(Relatorio(sessao_id=self.sid, secoes_json=json.dumps(rel["secoes"], ensure_ascii=False),
                             fontes_json=json.dumps(rel["fontes"], ensure_ascii=False),
                             checagens_json=json.dumps(rel["checagens"], ensure_ascii=False), origem=rel["origem"]))
        se = self.sessao()
        se.estado = "relatorio"
        if se.docs_estado == "processando":
            se.docs_estado = "resumo"                       # a profissional já pode ler o resumo
        self.s.add(se); self.s.commit()
        self.msg("relator", "orquestrador (LangGraph)", f"resumo pronto ({rel['origem']}); checagens "
                 + ("aprovadas" if rel["checagens"]["aprovado"] else "com pendências"))

    def salvar_analise(self, a: dict, coer: dict):
        self.reg("coerencia", "relato × respostas", coer)
        self.reg("rag_ciencia", "literatura recuperada", {"fontes": a["fontes"]})
        self.reg("apoio", f"análise redigida ({a['origem']})", {"eventos": a["eventos"]}, a["tokens"])
        self.reg("revisor", "revisão da análise", a["revisao"] or {"observacao": "sem revisor (modo simulado)"})
        self.reg("validacao", "análise " + ("aprovada" if a["checagens"]["aprovado"] else "reprovada"), a["checagens"])
        self.s.add(AnaliseApoio(sessao_id=self.sid, conteudo_json=json.dumps(a["conteudo"], ensure_ascii=False),
                                fontes_json=json.dumps(a["fontes"], ensure_ascii=False),
                                checagens_json=json.dumps(a["checagens"], ensure_ascii=False),
                                revisao_json=json.dumps(a["revisao"], ensure_ascii=False), origem=a["origem"]))
        se = self.sessao()
        if se.docs_estado in ("processando", "resumo", "parcial"):
            se.docs_estado = "pronto"
            self.s.add(se)
        self.s.commit()
        self.msg("apoio", "orquestrador (LangGraph)", f"análise pronta ({a['origem']})")

    def artigo(self, pmid: str) -> dict:
        return self.s.get(Artigo, pmid).model_dump()

    def pendentes_de_traducao(self, pmids: list[str]) -> list[str]:
        return [p for p in pmids if (a := self.s.get(Artigo, p)) and not a.resumo_pt]

    def salvar_traducao(self, pmid: str, titulo: str, resumo: str, revisada: bool, historico: list):
        from .agentes import llm
        a = self.s.get(Artigo, pmid)
        a.titulo_pt, a.resumo_pt = titulo, resumo
        a.traducao_origem = f"IA ({llm.nome_provedor(llm.ultimo_provedor())})" + (" · revisada" if revisada else " · revisão com ressalvas")
        a.traducao_revisao_json = json.dumps(historico, ensure_ascii=False)
        a.atualizado_em = banco.agora()
        self.s.add(a); self.s.commit()

    def notificar(self):
        se = self.sessao()
        r = n8n.avisar("documentos_prontos" if se.docs_estado == "pronto" else "resumo_pronto", se.codigo, se.docs_estado)
        if r.get("enviado"):
            self.msg("orquestrador (LangGraph)", "n8n", "aviso enviado à profissional (só código do paciente e estado)")
        elif r.get("motivo") != "n8n desligado":
            self.msg("orquestrador (LangGraph)", "n8n", f"aviso não enviado: {r.get('motivo')}")


def rodar(s: Session, sid: int, etapa: str) -> dict:
    """Executa o grafo para uma sessão. etapa: "tudo" (resumo + pesquisa + análise + tradução), "resumo" ou "analise"."""
    from . import grafo
    ctx = Contexto(s, sid, etapa)
    return grafo.executar(ctx.carregar(), ctx)


def gerar_documentos(sid: int):
    """Tarefa em segundo plano. O resumo sai primeiro (a profissional já pode lê-lo); depois vem a análise.
    Situações: processando → resumo (análise em preparo) → pronto; se só a análise falhar → parcial."""
    with Session(banco.motor) as s:
        try:
            rodar(s, sid, "tudo")
        except Exception as e:
            s.rollback()
            se = s.get(Sessao, sid)
            se.docs_estado = "parcial" if se.docs_estado == "resumo" else "erro"
            registrar(s, sid, "sistema", "falha ao gerar os documentos", {"erro": f"{type(e).__name__}: {e}"})
            s.add(se); s.commit()
            n8n.avisar("falha", se.codigo, se.docs_estado)
            return
        se = s.get(Sessao, sid)
        banco.mensagem(s, sid, "orquestrador (LangGraph)", "profissional",
                       "documentos prontos" if se.docs_estado == "pronto" else "resumo pronto; análise com falha")
        s.commit()
