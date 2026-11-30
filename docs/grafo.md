# Grafo dos agentes (LangGraph)

Gerado por `scripts/exportar_grafo.py`. Linhas pontilhadas são arestas condicionais.

Laços de revisão: `escrever ⇄ revisar` (agente de apoio e revisor) e `traduzir ⇄ revisar_traducao` (agente tradutor e revisor de tradução).

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	planejar(planejar)
	relator(relator)
	pesquisar(pesquisar)
	preparar(preparar)
	roteiro(roteiro)
	escrever(escrever)
	revisar(revisar)
	padrao(padrao)
	salvar_analise(salvar_analise)
	preparar_traducao(preparar_traducao)
	traduzir(traduzir)
	revisar_traducao(revisar_traducao)
	salvar_traducao(salvar_traducao)
	avisar(avisar)
	__end__([<p>__end__</p>]):::last
	__start__ --> planejar;
	escrever -.-> padrao;
	escrever -.-> revisar;
	padrao --> salvar_analise;
	pesquisar --> preparar;
	planejar -.-> pesquisar;
	planejar -.-> relator;
	preparar -.-> padrao;
	preparar -.-> roteiro;
	preparar_traducao -.-> avisar;
	preparar_traducao -.-> traduzir;
	relator -.-> __end__;
	relator -.-> pesquisar;
	revisar -.-> escrever;
	revisar -.-> padrao;
	revisar -.-> salvar_analise;
	revisar_traducao -.-> salvar_traducao;
	revisar_traducao -.-> traduzir;
	roteiro --> escrever;
	salvar_analise --> preparar_traducao;
	salvar_traducao --> avisar;
	traduzir --> revisar_traducao;
	avisar --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc

```
