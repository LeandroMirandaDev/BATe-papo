"""Testes do fluxo completo em modo simulado (sem chamar a API da Anthropic)."""
from fastapi.testclient import TestClient

from api import bat12
from api.main import app
from api.validacao import checar


def cliente():
    return TestClient(app)


def test_no_maximo_duas_perguntas_extras(monkeypatch):
    """Mesmo que o analista sempre queira perguntar mais, o fluxo para em 2 perguntas extras."""
    from api.agentes import analista
    original = analista.analisar
    def sempre_pergunta(relatos, feitas):
        r = original(relatos, feitas)
        return {**r, "pergunta": "Pode contar mais?"}
    monkeypatch.setattr(analista, "analisar", sempre_pergunta)
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-T2"}).json()["id"]
        estados = []
        for t in ["Não estou bem.", "Não sei explicar.", "É difícil.", "Só isso."]:
            r = c.post(f"/sessoes/{sid}/relato", json={"texto": t}).json()
            estados.append(r.get("estado"))
            if r.get("estado") == "questionario":
                break
        assert estados == ["perguntas", "perguntas", "questionario"], estados


def test_risco_interrompe():
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-T3"}).json()["id"]
        r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Não quero mais viver."}).json()
        assert r["estado"] == "interrompida" and "188" in r["mensagem"]


def test_validacao_barra_diagnostico_e_numero_inventado():
    secoes = {"descricao_demanda": 'A pessoa relatou: "estou cansada"', "procedimento": "12 itens [1]",
              "analise": "Escore de 4,90 indica diagnóstico de burnout", "pontos_atencao": "nenhum"}
    chk = checar(secoes, {"3.10"}, ["estou cansada"], {1})
    from api.validacao import tem_diagnostico
    assert not tem_diagnostico("A pessoa tem relatado cansaço.") and tem_diagnostico("A pessoa tem burnout.")
    assert not chk["sem_diagnostico"] and not chk["numeros_fieis"] and not chk["aprovado"]


def test_json_no_texto_como_ultimo_recurso():
    from api.agentes.llm import _json_do_texto
    assert _json_do_texto('Aqui está: ```json\n{"a": 1}\n```')["a"] == 1


def _ate_resumo(c, codigo="P-T9", relato="Chego em casa sem energia e ando sem paciência."):
    sid = c.post("/sessoes", json={"codigo": codigo}).json()["id"]
    r = c.post(f"/sessoes/{sid}/relato", json={"texto": relato}).json()
    while r["estado"] == "perguntas":                                    # responde às perguntas extras, se houver
        r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Isso acontece quase todos os dias no trabalho."}).json()
    itens = r["itens"]
    assert len(itens) == 12
    c.post(f"/sessoes/{sid}/respostas", json={"respostas": {i["item"]: 4 for i in itens}})
    return sid


def test_conclusao_editavel_pela_profissional():
    with cliente() as c:
        sid = _ate_resumo(c)
        assert c.get(f"/sessoes/{sid}/conclusao").json()["texto"] == ""
        assert c.put(f"/sessoes/{sid}/conclusao", json={"texto": "Sem assinatura."}).status_code == 422   # assinatura obrigatória
        assinatura = {"profissional_nome": "Dra. Teste", "profissional_crp": "06/000"}
        assert c.put(f"/sessoes/{sid}/conclusao", json={"texto": "Indicadores relevantes de exaustão.", **assinatura}).json()["ok"]
        c.put(f"/sessoes/{sid}/conclusao", json={"texto": "Versão revisada pela profissional.", **assinatura})
        html = c.get(f"/sessoes/{sid}/relatorio.html").text
        assert "Versão revisada pela profissional." in html and "Campo reservado" not in html
        assert "Dra. Teste" in html and "CRP 06/000" in html
        assert c.get(f"/sessoes/{sid}/conclusao").json()["profissional_nome"] == "Dra. Teste"


def test_conclusao_bloqueada_antes_do_resumo():
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-T10"}).json()["id"]
        assert c.put(f"/sessoes/{sid}/conclusao", json={"texto": "x", "profissional_nome": "Dra. X", "profissional_crp": "06/1"}).status_code == 409


def test_analise_de_apoio():
    with cliente() as c:
        sid = _ate_resumo(c, "P-T11")
        r = c.post(f"/sessoes/{sid}/analise").json()                        # regenerar também funciona
        assert r["checagens"]["aprovado"], r
        html = c.get(f"/sessoes/{sid}/analise.html").text
        assert "Gerada por IA" in html and "não é diagnóstico" in html and "Referências bibliográficas" in html
        assert c.get(f"/sessoes/{sid}").json()["analise"]["checagens"]["aprovado"]
        origens = {e["origem"] for e in c.get(f"/sessoes/{sid}/eventos").json()}
        assert {"rag_ciencia", "apoio", "revisor"} <= origens


def test_validacao_da_analise_barra_certeza():
    from api.validacao import checar_analise
    c = {"abertura": "Certamente há burnout [1]", "leitura_por_dimensao": [{"dimensao": "Exaustão", "leitura": "x"}],
         "pontos_a_explorar": ["z"], "evidencias": [{"afirmacao": "a", "fonte": 1}], "limitacoes": "w"}
    chk = checar_analise(c, set(), {1})
    assert not chk["tom_de_hipotese"] and not chk["aprovado"]


def test_trechos_destacados_no_resumo_e_na_analise():
    with cliente() as c:
        sid = _ate_resumo(c, "P-T12", "Esqueço reuniões, chego em casa sem energia e ando sem paciência com todo mundo.")
        com_trecho = [i for i in c.get(f"/sessoes/{sid}/eventos").json() if i["origem"] == "bat12"]
        assert com_trecho
        resumo = c.get(f"/sessoes/{sid}/relatorio.html").text
        assert "<b>" in resumo and "<mark" not in resumo                      # oficial: só negrito
        analise = c.get(f"/sessoes/{sid}/analise.html").text
        assert "<mark class=" in analise and "Referências bibliográficas" in analise and "Leitura guiada" in analise


def test_trecho_do_agente_so_vale_se_existir_no_relato():
    from api.trechos import localizar
    partes = ["Ando sem paciência e esqueço reuniões."]
    assert localizar("esqueço reuniões", partes) == (0, 21, 37)
    assert localizar("perdi a memória", partes) is None


def test_area_da_profissional_lista_historico_e_visto():
    with cliente() as c:
        a = _ate_resumo(c, "P-HIST")
        b = _ate_resumo(c, "P-HIST", "Estou exausta e sem foco.")
        lista = c.get("/atendimentos", params={"busca": "p-hist"}).json()
        assert [x["id"] for x in lista] == [b, a] and not lista[0]["visto"] and lista[0]["docs_estado"] == "pronto"
        c.post(f"/sessoes/{b}/visto")
        assert c.get(f"/sessoes/{b}").json()["visto"]
        hist = c.get("/pacientes/P-HIST/historico").json()
        assert len(hist) == 2 and set(hist[0]["escores"]) == {"Exaustão", "Distanciamento", "Cognitivo", "Emocional"}


def test_pin_da_profissional():
    with cliente() as c:
        assert c.post("/config/pin", json={"pin": "1234"}).json()["ok"]
        assert not c.post("/config/pin", json={"pin": "0000"}).json()["ok"]



def test_sem_nome_do_paciente_nem_da_profissional_na_abertura():
    with cliente() as c:
        r = c.post("/sessoes", json={"codigo": "P-ETICA", "nome_local": "Fulana", "profissional": "Dra. X"}).json()
        info = c.get(f"/sessoes/{r['id']}").json()
        assert "nome_local" not in info and "profissional" not in info


def test_analista_detecta_risco_indireto_e_interrompe(monkeypatch):
    """Frase sem as palavras da regra fixa: quem detecta é o analista (que assumiu o papel do guardião)."""
    from api.agentes import analista
    original = analista.analisar
    monkeypatch.setattr(analista, "analisar", lambda relatos, feitas: {**original(relatos, feitas), "risco": True,
                                                                        "motivo_risco": "desejo de não acordar"})
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-RISCO2"}).json()["id"]
        r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Já separei os remédios que tenho em casa, só por garantia."}).json()
        assert r["estado"] == "interrompida" and "188" in r["mensagem"]
        assert any(e["origem"] == "analista" and e["descricao"] == "risco detectado" for e in c.get(f"/sessoes/{sid}/eventos").json())


def test_regra_fixa_interrompe_sem_chamar_o_analista(monkeypatch):
    from api.agentes import analista
    monkeypatch.setattr(analista, "analisar", lambda *a: (_ for _ in ()).throw(AssertionError("não deveria chamar")))
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-RISCO3"}).json()["id"]
        assert c.post(f"/sessoes/{sid}/relato", json={"texto": "Penso em me matar."}).json()["estado"] == "interrompida"


def test_coerencia_aponta_relato_forte_com_respostas_baixas():
    from api.coerencia import comparar
    est = {"escores": {"Exaustão": 1.24, "Distanciamento": 1.83, "Cognitivo": 1.13, "Emocional": 1.16},
           "percentis": {"Exaustão": 1, "Distanciamento": 58, "Cognitivo": 6, "Emocional": 11}}
    c = comparar({"Exaustão": 0.95, "Distanciamento": 0.0, "Cognitivo": 0.0, "Emocional": 0.0}, est)
    assert [d["dimensao"] for d in c["divergencias"]] == ["Exaustão"] and "exaustão" in c["resumo"]
    assert comparar(None, est)["disponivel"] is False


def test_relato_claro_nao_gera_pergunta_extra():
    from api.agentes.analista import pergunta_permitida
    claro = ("Gosto do meu trabalho e da minha equipe, mas ando exausta. Chego em casa sem energia nenhuma, o corpo pesado, "
             "e mesmo dormindo oito horas acordo cansada.")
    assert pergunta_permitida(claro, {"Exaustão": 0.9, "Distanciamento": 0, "Cognitivo": 0, "Emocional": 0}, 0) is None
    vago = "Não estou bem."
    p = pergunta_permitida(vago, {"Exaustão": 0.1, "Distanciamento": 0, "Cognitivo": 0, "Emocional": 0}, 0)
    assert p and "trabalho" in p                                   # sempre da lista aprovada


def test_hipotese_permitida_mas_gravidade_barrada():
    from api.validacao import checar_analise
    base = {"leitura_por_dimensao": [{"dimensao": "Exaustão", "leitura": "x"}], "pontos_a_explorar": ["z"],
            "evidencias": [{"afirmacao": "a", "fonte": 1}], "limitacoes": "w"}
    ok = checar_analise({**base, "abertura": "O relato sugere um quadro de burnout ocupacional [1]."}, set(), {1})
    assert ok["aprovado"], ok
    ruim = checar_analise({**base, "abertura": "A pessoa parece estar em um estágio avançado de esgotamento [1]."}, set(), {1})
    assert not ruim["sem_classificar_gravidade"] and not ruim["aprovado"]
    assert not checar_analise({**base, "abertura": "Os escores corroboram essa hipótese [1]."}, set(), {1})["tom_de_hipotese"]


def test_secoes_trocadas_sao_destrocadas():
    from api.agentes.apoio import ajustar_secoes
    c = ajustar_secoes({"pontos_a_explorar": ["Como você se sente?", "O que mais pesa?"],
                        "sugestoes_de_conversa": ["Explorar o reconhecimento no trabalho.", "Investigar o sono."]})
    assert c["pontos_a_explorar"][0].startswith("Explorar") and c["sugestoes_de_conversa"][0].endswith("?")


def test_frase_de_isola_a_frase_do_trecho():
    from api.trechos import frase_de
    t = "Durmo mal. Às vezes fico triste no meio da aula sem saber explicar o porquê. No fim do dia estou cansado."
    i = t.find("sem saber explicar")
    assert frase_de(t, i, i + 18) == "Às vezes fico triste no meio da aula sem saber explicar o porquê"


def test_respostas_altas_coerentes_nao_geram_alerta():
    """Relato do professor (distanciamento, emocional e exaustão) com respostas 4 e 5: converge, sem divergência.
    O cognitivo alto sem menção no relato vira achado complementar, não alerta."""
    from api.coerencia import comparar
    est = {"escores": {"Exaustão": 3.9, "Distanciamento": 4.1, "Cognitivo": 3.6, "Emocional": 3.0},
           "percentis": {"Exaustão": 91, "Distanciamento": 99, "Cognitivo": 95, "Emocional": 94}}
    c = comparar({"Exaustão": 0.6, "Distanciamento": 0.9, "Cognitivo": 0.1, "Emocional": 0.8}, est)
    assert c["divergencias"] == [] and [x["dimensao"] for x in c["complementares"]] == ["Cognitivo"]
    assert {x["dimensao"] for x in c["coerentes"]} == {"Exaustão", "Distanciamento", "Emocional"}


def test_divergencia_so_quando_muito_grande():
    from api.coerencia import comparar
    est = {"escores": {"Exaustão": 1.8, "Distanciamento": 1.8, "Cognitivo": 1.8, "Emocional": 1.8},
           "percentis": {"Exaustão": 25, "Distanciamento": 58, "Cognitivo": 40, "Emocional": 45}}
    moderada = comparar({"Exaustão": 0.65, "Distanciamento": 0.0, "Cognitivo": 0.0, "Emocional": 0.0}, est)
    assert moderada["divergencias"] == []                       # diferença moderada: sem alerta


def test_relato_sem_relacao_com_respostas_altas():
    from api.coerencia import comparar
    est = {"escores": {"Exaustão": 4.2, "Distanciamento": 3.9, "Cognitivo": 3.5, "Emocional": 3.1},
           "percentis": {"Exaustão": 95, "Distanciamento": 98, "Cognitivo": 93, "Emocional": 90}}
    c = comparar({"Exaustão": 0.05, "Distanciamento": 0.0, "Cognitivo": 0.1, "Emocional": 0.0}, est)
    assert [d["tipo"] for d in c["divergencias"]] == ["relato_sem_relacao"] and "confundido" in c["resumo"]


def test_crud_da_lista_retomar_editar_arquivar_excluir():
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-ERRO"}).json()["id"]
        assert c.get(f"/sessoes/{sid}/retomar").json()["estado"] == "relato"            # saiu antes do relato
        r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Chego em casa sem energia e esqueço reuniões."}).json()
        while r["estado"] == "perguntas":
            r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Todo dia."}).json()
        ret = c.get(f"/sessoes/{sid}/retomar").json()                                    # saiu no questionário
        assert ret["estado"] == "questionario" and len(ret["itens"]) == 12 and "texto" in ret["itens"][0]
        assert c.patch(f"/sessoes/{sid}", json={"codigo": "P-004"}).json()["codigo"] == "P-004"
        assert c.delete(f"/sessoes/{sid}").json()["ok"]                                   # incompleta: pode excluir
        assert c.get(f"/sessoes/{sid}").status_code == 404
        concluida = _ate_resumo(c, "P-FEITO")
        assert c.delete(f"/sessoes/{concluida}").status_code == 409                       # concluída: não exclui
        c.patch(f"/sessoes/{concluida}", json={"arquivada": True})
        assert all(x["id"] != concluida for x in c.get("/atendimentos").json())
        assert any(x["id"] == concluida for x in c.get("/atendimentos", params={"arquivadas": True}).json())
        assert c.get(f"/sessoes/{concluida}/retomar").status_code == 409


# ---------------------------------------------------------------- BAT-12, grafo, MCP, n8n, linguagem regional
def test_fluxo_completo_bat12_aplica_sempre_os_12_itens():
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-B12"}).json()["id"]
        r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Não consigo me concentrar e esqueço reuniões. Ando sem paciência com todo mundo."}).json()
        assert r["estado"] == "questionario" and [i["item"] for i in r["itens"]] == bat12.ITENS
        assert {i["dimensao"] for i in r["itens"]} == set(bat12.DIMENSOES)
        resp = c.post(f"/sessoes/{sid}/respostas", json={"respostas": {i: 3 for i in bat12.ITENS}}).json()
        assert resp == {"estado": "concluida"}
        info = c.get(f"/sessoes/{sid}").json()
        assert info["docs_estado"] == "pronto" and info["resumo"]["checagens"]["aprovado"], info
        assert all(v == 3 for v in info["escores"].values())
        html = c.get(f"/sessoes/{sid}/relatorio.html").text
        assert "BAT-12" in html and "Campo reservado à profissional responsável" in html
        origens = {e["origem"] for e in c.get(f"/sessoes/{sid}/eventos").json()}
        assert {"rag_itens", "analista", "bat12", "rag_normas", "relator", "validacao", "apoio"} <= origens
        ms = c.get(f"/sessoes/{sid}/mensagens").json()
        assert any("LangGraph" in m["de"] for m in ms) and any("MCP" in m["texto"] for m in ms)   # grafo e MCP na linha do tempo


def test_respostas_exigem_exatamente_os_12_itens():
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-B12b"}).json()["id"]
        c.post(f"/sessoes/{sid}/relato", json={"texto": "Estou exausta, sem energia ao acordar."})
        assert c.post(f"/sessoes/{sid}/respostas", json={"respostas": {i: 9 for i in bat12.ITENS}}).status_code == 422
        assert c.post(f"/sessoes/{sid}/respostas", json={"respostas": {"BAT1": 3}}).status_code == 422


def test_calculo_bat12_media_dos_itens_e_faixa():
    est = bat12.calcular({i: 5 for i in bat12.ITENS})
    assert est["total"] == 5 and all(v == 5 for v in est["escores"].values()) and "2,96" in est["faixa"]
    est = bat12.calcular({**{i: 1 for i in bat12.ITENS}, "BAT1": 4, "BAT3": 4, "BAT4": 4})
    assert est["escores"]["Exaustão"] == 4 and est["escores"]["Emocional"] == 1 and round(est["total"], 2) == 1.75


def test_resposta_desconexa_gera_pergunta_extra_dentro_do_limite():
    """Se a resposta à pergunta não tem nada a ver, o sistema pergunta de novo (conta nas 2 perguntas extras)."""
    with cliente() as c:
        sid = c.post("/sessoes", json={"codigo": "P-DESC"}).json()["id"]
        r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Não sei."}).json()
        assert r["estado"] == "perguntas"                                   # relato sem conteúdo: 1ª pergunta extra
        r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Ontem comprei uma pizza e vi o jogo do Corinthians na casa do meu primo."}).json()
        assert r["estado"] == "perguntas" and "relacionar sua resposta" in r["pergunta"], r
        r = c.post(f"/sessoes/{sid}/relato", json={"texto": "Ando exausto e sem concentração no trabalho."}).json()
        assert r["estado"] == "questionario" and len(r["itens"]) == 12        # limite de 2 perguntas extras respeitado
        assert any("desconexa" in m["texto"] for m in c.get(f"/sessoes/{sid}/mensagens").json())


def test_resposta_conexa_nao_gera_pergunta_desconexa():
    from api.agentes import analista
    assert not analista.resposta_desconexa("Tenho dormido mal e acordo cansado, sem energia para o trabalho.")
    assert analista.resposta_desconexa("Ontem comprei uma pizza e vi o jogo do Corinthians.")


def test_risco_ambiguo_so_interrompe_sem_ia_e_hiperbole_passa_com_ia(monkeypatch):
    from api import seguranca
    assert seguranca.risco_explicito("Penso em me matar.") and not seguranca.risco_explicito("Esse prazo vai me matar.")
    assert seguranca.risco_ambiguo("Esse prazo vai me matar.") and not seguranca.risco_ambiguo("Estou morrendo de cansaço.")
    with cliente() as c:                                                     # modo simulado = sem IA: precaução
        sid = c.post("/sessoes", json={"codigo": "P-AMB"}).json()["id"]
        assert c.post(f"/sessoes/{sid}/relato", json={"texto": "Esse prazo vai me matar."}).json()["estado"] == "interrompida"


def test_hiperbole_e_baixo_calao_nao_sao_risco_e_viram_indicios():
    from api import lexico, seguranca
    for frase in ["Tô no bagaço, cansado pra caralho.", "Meu chefe é um filho da puta e tô de saco cheio.", "Morri de rir, mas tô acabado."]:
        assert not seguranca.risco_explicito(frase) and not seguranca.risco_ambiguo(frase), frase
    det = lexico.detectar("Tô no bagaço, cansado pra caralho, de saco cheio desse trampo.")
    assert any(e["trecho"] == "no bagaço" for e in det["expressoes"]) and det["palavroes"]
    assert "risco" not in det["resumo"].lower().replace("sem risco", "") or "não" in det["resumo"].lower()


def test_servidor_mcp_expoe_as_quatro_ferramentas(monkeypatch):
    from api import config as C
    from api import ferramentas
    from api.mcp_cliente import ponte
    monkeypatch.setattr(C, "MCP_ATIVO", True)
    try:
        assert set(ponte.ferramentas()) == {"buscar_normas", "buscar_ciencia", "interpretar_linguagem", "buscar_pubmed"}
        r, via = ferramentas.interpretar_linguagem("Tô no bagaço")
        assert via == "MCP" and r["expressoes"][0]["trecho"] == "no bagaço"
        r, via = ferramentas.buscar_ciencia("exaustão e recuperação", 2)
        assert via == "MCP" and r["resultados"]
    finally:
        ponte.parar()


def test_ferramentas_caem_para_chamada_direta_sem_mcp(monkeypatch):
    from api import config as C
    from api import ferramentas
    monkeypatch.setattr(C, "MCP_ATIVO", False)
    r, via = ferramentas.buscar_normas("estrutura do relatório", 2)
    assert via == "direto" and r["resultados"]


def test_grafo_tem_os_nos_e_os_dois_lacos_de_revisao():
    from api import grafo
    g = grafo.grafo().get_graph()
    nos = set(g.nodes)
    assert {"planejar", "relator", "pesquisar", "preparar", "roteiro", "escrever", "revisar", "padrao",
            "traduzir", "revisar_traducao", "avisar"} <= nos
    arestas = {(e.source, e.target) for e in g.edges}
    assert ("revisar", "escrever") in arestas and ("revisar_traducao", "traduzir") in arestas


def test_grafo_refaz_a_analise_quando_o_revisor_reprova(monkeypatch):
    """Laço escrever ⇄ revisar: 1ª versão reprovada, 2ª aprovada."""
    from api import grafo
    from api.agentes import apoio
    boa = {"abertura": "Exaustão chama atenção [1].", "leitura_por_dimensao": [{"dimensao": "Exaustão", "leitura": "Cansaço."}],
           "o_que_o_relato_mostra": "x", "coerencia": "converge", "comentarios_trechos": [], "pontos_a_explorar": ["Vale explorar o sono [1]."],
           "sugestoes_de_conversa": ["Como tem dormido?"], "cuidados": "c", "evidencias": [{"afirmacao": "a", "fonte": 1}],
           "limitacoes": "BAT-12 é triagem."}
    ruim = {**boa, "abertura": "Certamente há burnout [1]."}
    roteiro = {"destaques": ["exaustão"], "hipoteses": ["recuperação"], "fontes_uteis": [1], "perguntas": ["sono?"]}
    respostas = iter([(roteiro, (50, 20)), (ruim, (100, 50)), ({"aprovado": False, "problemas": ["tom de certeza"]}, (40, 10)),
                      (boa, (120, 60)), ({"aprovado": True, "problemas": []}, (40, 10))])
    monkeypatch.setattr(apoio.llm, "ativo", lambda: True)
    monkeypatch.setattr(grafo.llm, "ativo", lambda: True)
    monkeypatch.setattr(apoio.llm, "estruturado", lambda *a, **k: next(respostas))
    est = bat12.calcular({i: 4 for i in bat12.ITENS})
    pr = apoio.preparar(["Estou exausta."], [], est)
    estado = {"prep": pr, "partes": ["Estou exausta."], "itens": [], "est": est, "coer": {}, "tentativas": 0, "retorno": "", "roteiro": "",
              "tokens": [0, 0], "rev": {}, "eventos_apoio": []}

    class Ctx:
        def msg(self, *a, **k): pass
    cfg = {"configurable": {"ctx": Ctx()}}
    estado.update(grafo.roteiro_no(estado, cfg))
    for _ in range(2):
        estado.update(grafo.escrever(estado, cfg)); estado.update(grafo.revisar(estado, cfg))
        if estado["aprovada"]:
            break
        assert grafo.depois_de_revisar(estado) == "escrever"
    assert grafo.depois_de_revisar(estado) == "salvar_analise" and estado["analise"]["conteudo"]["abertura"].startswith("Exaustão")


def test_traducao_pelo_agente_claude_com_revisor(monkeypatch):
    from api.agentes import tradutor
    chamadas = []
    monkeypatch.setattr(tradutor.llm, "estruturado", lambda s, u, f, **k: (chamadas.append(u) or {"titulo": "Título", "resumo": "Resumo sem número."}, (1, 1)))
    t, r, _ = tradutor.traduzir_um("Title", "Abstract 0.45")
    assert (t, r) == ("Título", "Resumo sem número.")
    t, r, _ = tradutor.traduzir_um("Title", "Abstract 0.45", [{"trecho": "x", "problema": "número perdido", "correcao": "0,45"}], "Resumo")
    assert "TRADUÇÃO ANTERIOR" in chamadas[-1] and "número perdido" in chamadas[-1]
    assert tradutor.limpar("a distância mental e esgotamento profissional") == "a distanciamento mental e burnout"


def test_n8n_envia_so_lista_branca(monkeypatch):
    from api import config as C
    from api import n8n
    enviados = []

    class R:
        status_code = 200
        def json(self): return {"ok": True}
    monkeypatch.setattr(C, "N8N_ATIVO", True)
    monkeypatch.setattr(n8n.httpx, "post", lambda url, json=None, headers=None, timeout=None: (enviados.append((url, json)) or R()))
    assert n8n.avisar("risco_detectado", "P-1", "interrompida", True)["enviado"]
    assert set(enviados[-1][1]) == {"evento", "codigo", "docs_estado", "risco"}
    n8n.pesquisar([{"dimensao": "Exaustão", "termo": "burnout", "relato": "não deve ir"}], 5, 5)
    assert "relato" not in str(enviados[-1][1]) and enviados[-1][0].endswith("/pesquisa-pubmed")


def test_pesquisa_cai_para_pubmed_direto_se_n8n_falhar(monkeypatch):
    from api import config as C
    from api import n8n, servicos
    monkeypatch.setattr(C, "N8N_ATIVO", True)
    monkeypatch.setattr(n8n, "pesquisar", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("n8n fora")))
    monkeypatch.setattr(servicos, "_pubmed_direto", lambda *a, **k: {"artigos": [{"pmid": "1"}], "origem": "PubMed", "erro": ""})
    r = servicos.buscar_pubmed([{"dimensao": "Exaustão", "termo": "burnout"}])
    assert r["artigos"] and "n8n indisponível" in r["aviso"]


class _MsgFalsa:
    def __init__(self, args, usage=(11, 7)):
        self.tool_calls = [{"name": "f", "args": args, "id": "1"}]
        self.usage_metadata = {"input_tokens": usage[0], "output_tokens": usage[1]}
        self.content = ""


class _ModeloFalso:
    def __init__(self, respostas):
        self.respostas, self.bind = iter(respostas), None
    def bind_tools(self, tools, **kw):
        self.bind = (tools, kw)
        return self
    def invoke(self, mensagens):
        r = next(self.respostas)
        if isinstance(r, Exception):
            raise r
        return r


def test_llm_langchain_forca_a_ferramenta_e_le_tokens(monkeypatch):
    from api.agentes import llm
    modelo = _ModeloFalso([_MsgFalsa({"a": 1, "b": 2})])
    monkeypatch.setattr(llm, "ativo", lambda: True)
    monkeypatch.setattr(llm, "_chat", lambda m, t: modelo)
    esquema = {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}}, "required": ["a", "b"]}
    r, tokens = llm.estruturado("sistema", "usuário", {"name": "f", "description": "d", "input_schema": esquema}, papel="apoio")
    assert r == {"a": 1, "b": 2} and tokens == (11, 7)
    assert modelo.bind[1].get("tool_choice") == "f"                  # resposta estruturada forçada por ferramenta


def test_llm_falha_vira_llm_indisponivel(monkeypatch):
    from api.agentes import llm
    monkeypatch.setattr(llm, "ativo", lambda: True)
    monkeypatch.setattr(llm, "_chat", lambda m, t: _ModeloFalso([RuntimeError("sem rede")]))
    try:
        llm.estruturado("s", "u", {"name": "f", "description": "d", "input_schema": {"type": "object"}})
        assert False, "deveria falhar"
    except llm.LLMIndisponivel:
        pass
