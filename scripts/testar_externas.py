"""Testa de verdade, com o .env, as partes externas (rode antes da apresentação):

    python scripts/testar_externas.py

1. PubMed (direto ou via n8n, se N8N_ATIVO=sim): busca curta sobre burnout e exaustão.
2. Agente tradutor (Claude): traduz o título do primeiro artigo (gasta poucos tokens).
3. n8n: avisa que o teste rodou (só código fictício), se N8N_ATIVO=sim.
Não envia nenhum dado de paciente."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api import config as C        # noqa: E402
from api import n8n, servicos      # noqa: E402
from api.agentes import llm, pesquisador, tradutor   # noqa: E402

print("1) PubMed", "(via n8n)" if C.N8N_ATIVO else "(direto)")
t = time.time()
r = servicos.buscar_pubmed([{"dimensao": "Exaustão", "termo": f"{pesquisador.BASE} AND {pesquisador.TERMOS['Exaustão']}"}], 3, C.PUBMED_ANOS)
print(f"   origem: {r.get('origem')} · {len(r['artigos'])} artigo(s) em {time.time() - t:.1f} s" + (f" · aviso: {r['aviso']}" if r.get("aviso") else ""))
for a in r["artigos"]:
    print(f"   - PMID {a['pmid']} ({a['ano']}, {a['tipo']}): {a['titulo'][:90]}")
if r.get("erro"):
    print(f"   erro: {r['erro']}")

print("\n2) Agente tradutor (Claude)")
if not llm.ativo():
    print("   sem ANTHROPIC_API_KEY: a tradução não roda (os resumos ficam em inglês)")
else:
    titulo = r["artigos"][0]["titulo"] if r["artigos"] else "Mental distance and cognitive impairment in burnout: a systematic review"
    resumo = r["artigos"][0]["resumo"][:600] if r["artigos"] else "Mental distance may predict cognitive impairment."
    try:
        tt, rr, tokens = tradutor.traduzir_um(titulo, resumo)
        print(f"   original: {titulo}\n   tradução: {tt}\n   tokens: {tokens}")
    except Exception as e:
        print(f"   FALHOU: {type(e).__name__}: {e}")

print("\n3) n8n")
print("   " + (str(n8n.avisar("documentos_prontos", "TESTE-000", "pronto")) if C.N8N_ATIVO else "desligado (N8N_ATIVO=nao)"))
