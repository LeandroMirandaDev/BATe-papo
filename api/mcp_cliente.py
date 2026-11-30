"""Cliente MCP: mantém UMA conexão stdio com o servidor (api/mcp_servidor.py) e chama as ferramentas.

O servidor sobe como subprocesso na primeira chamada (carrega os índices uma vez só) e fica aberto. A conexão roda
num laço asyncio numa thread própria, para as chamadas funcionarem de qualquer lugar do código (que é síncrono)."""
import asyncio
import json
import os
import sys
import threading

from . import config as C


class MCPIndisponivel(RuntimeError):
    pass


class PonteMCP:
    def __init__(self):
        self._loop = None
        self._sessao = None
        self._pronto = threading.Event()
        self._parar = None
        self._erro = None
        self._trava = threading.Lock()
        self._fim = threading.Event()
        self._fim.set()
        self._ferramentas: list[str] = []

    # ---------------------------------------------------------------- vida da conexão
    async def _servir(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        self._parar = asyncio.Event()
        self._fim.clear()
        params = StdioServerParameters(command=sys.executable, args=["-m", "api.mcp_servidor"], cwd=str(C.RAIZ),
                                       env={**os.environ, "PYTHONPATH": str(C.RAIZ), "PYTHONUNBUFFERED": "1"})
        try:
            async with stdio_client(params) as (leitura, escrita):
                async with ClientSession(leitura, escrita) as sessao:
                    await sessao.initialize()
                    self._ferramentas = [t.name for t in (await sessao.list_tools()).tools]
                    self._sessao = sessao
                    self._pronto.set()
                    await self._parar.wait()
        except Exception as e:                      # falha ao subir o servidor
            self._erro = e
        finally:
            self._sessao = None
            self._pronto.set()
            self._fim.set()

    def iniciar(self):
        with self._trava:
            if self._sessao is not None:
                return
            if self._loop is None:
                self._loop = asyncio.new_event_loop()
                threading.Thread(target=self._loop.run_forever, daemon=True, name="mcp-cliente").start()
            self._pronto.clear(); self._erro = None; self._fim.clear()
            asyncio.run_coroutine_threadsafe(self._servir(), self._loop)
            if not self._pronto.wait(C.MCP_TIMEOUT) or self._sessao is None:
                raise MCPIndisponivel(f"servidor MCP não subiu ({type(self._erro).__name__ if self._erro else 'tempo esgotado'})")

    def parar(self):
        """Encerra a conexão e espera o servidor fechar (para uma nova conexão não se misturar com a antiga)."""
        if self._loop and self._parar and not self._fim.is_set():
            self._loop.call_soon_threadsafe(self._parar.set)
            self._fim.wait(10)

    # ---------------------------------------------------------------- chamadas
    def ferramentas(self) -> list[str]:
        self.iniciar()
        return list(self._ferramentas)

    def chamar(self, nome: str, argumentos: dict) -> dict:
        self.iniciar()
        fut = asyncio.run_coroutine_threadsafe(self._sessao.call_tool(nome, argumentos), self._loop)
        try:
            res = fut.result(C.MCP_TIMEOUT)
        except Exception as e:
            self._sessao = None                      # força reconectar na próxima chamada
            raise MCPIndisponivel(f"falha ao chamar a ferramenta MCP '{nome}' ({type(e).__name__})") from e
        if getattr(res, "isError", False):
            texto = " ".join(getattr(b, "text", "") for b in res.content)
            raise MCPIndisponivel(f"a ferramenta MCP '{nome}' devolveu erro: {texto[:200]}")
        if getattr(res, "structuredContent", None) is not None:
            sc = res.structuredContent
            return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
        texto = "".join(getattr(b, "text", "") for b in res.content)
        try:
            return json.loads(texto)
        except json.JSONDecodeError as e:
            raise MCPIndisponivel(f"resposta MCP inesperada de '{nome}'") from e


ponte = PonteMCP()
