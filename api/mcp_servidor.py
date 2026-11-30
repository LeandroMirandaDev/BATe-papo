"""Servidor MCP (Model Context Protocol) do BATe-papo: expõe o conhecimento e a pesquisa como FERRAMENTAS.

Os agentes do grafo (LangGraph) consomem estas ferramentas pelo protocolo MCP, por stdio (api/mcp_cliente.py).
Qualquer outro cliente MCP também pode usá-las (por exemplo, o MCP Inspector):

    python -m api.mcp_servidor                         # servidor stdio
    npx @modelcontextprotocol/inspector python -m api.mcp_servidor

Ferramentas:
  buscar_normas(consulta, k)            RAG de normas (CFP 06/2019, regras do resumo)
  buscar_ciencia(consulta, k)           RAG científico (burnout e BAT)
  interpretar_linguagem(texto)          léxico regional: gírias, hipérboles e baixo calão
  buscar_pubmed(consultas, max_artigos, anos)   artigos do PubMed (via n8n, se ativo, ou direto)

IMPORTANTE: em servidor stdio, nada pode ser impresso na saída padrão (ela é o canal do protocolo)."""
import sys

from mcp.server.fastmcp import FastMCP

from . import servicos

mcp = FastMCP("pre-consulta")


@mcp.tool()
def buscar_normas(consulta: str, k: int = 4) -> dict:
    """Busca trechos de normas (Resolução CFP 06/2019 e regras do resumo de pré-consulta) por similaridade."""
    return servicos.buscar_normas(consulta, k)


@mcp.tool()
def buscar_ciencia(consulta: str, k: int = 3) -> dict:
    """Busca trechos da literatura-base sobre burnout e o BAT por similaridade."""
    return servicos.buscar_ciencia(consulta, k)


@mcp.tool()
def interpretar_linguagem(texto: str) -> dict:
    """Reconhece gírias, hipérboles, expressões regionais e baixo calão ligados aos itens do BAT.
    Palavrões e hipérboles são intensidade da linguagem, não agressividade nem risco."""
    return servicos.interpretar_linguagem(texto)


@mcp.tool()
def buscar_pubmed(consultas: list[dict], max_artigos: int = 5, anos: int = 5) -> dict:
    """Busca artigos no PubMed. consultas: lista de {"dimensao", "termo"} com termos de busca fixos em inglês.
    Nunca envie texto do paciente."""
    return servicos.buscar_pubmed(consultas, max_artigos, anos)


if __name__ == "__main__":
    print("Servidor MCP do BATe-papo (stdio)", file=sys.stderr)
    mcp.run(transport="stdio")
