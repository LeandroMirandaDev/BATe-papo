"""Exporta o grafo LangGraph dos agentes em Mermaid (docs/grafo.md). Cole o bloco em mermaid.live ou no GitHub.

    python scripts/exportar_grafo.py"""
import os
import sys
from pathlib import Path

os.environ.setdefault("LLM_MODO", "simulado")
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from api import grafo   # noqa: E402

mermaid = grafo.grafo().get_graph().draw_mermaid()
destino = RAIZ / "docs" / "grafo.md"
destino.parent.mkdir(exist_ok=True)
destino.write_text("# Grafo dos agentes (LangGraph)\n\nGerado por `scripts/exportar_grafo.py`. Linhas pontilhadas são arestas condicionais.\n\n"
                   "Laços de revisão: `escrever ⇄ revisar` (agente de apoio e revisor) e `traduzir ⇄ revisar_traducao` "
                   "(agente tradutor e revisor de tradução).\n\n```mermaid\n" + mermaid + "\n```\n", encoding="utf-8")
print(f"Grafo salvo em {destino}")
