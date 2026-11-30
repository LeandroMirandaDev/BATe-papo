import os
import sys
from pathlib import Path

os.environ["LLM_MODO"] = "simulado"
os.environ["ANTHROPIC_API_KEY"] = ""          # os testes nunca chamam a API de verdade
os.environ["PESQUISA_ATIVA"] = "nao"          # nem o PubMed nem o Google: os testes das APIs externas usam respostas simuladas
os.environ["_SEM_USO"] = ""
os.environ["BANCO"] = str(Path(__file__).parent / "teste.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
db = Path(os.environ["BANCO"])
if db.exists():
    db.unlink()
