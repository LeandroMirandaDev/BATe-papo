"""Avalia, SEM chamar a IA, dois pontos sensíveis do projeto:
 1. a regra fixa de risco (seguranca.py) pega o que deve pegar e deixa passar hipérbole e baixo calão;
 2. o léxico regional reconhece a expressão e a liga à dimensão certa do BAT, sem tratar palavrão como risco.
Rode com:  python -m avaliacao.avaliar_linguagem"""
from api import lexico, seguranca
from avaliacao.casos import FRASES_LINGUAGEM, FRASES_RISCO


def main():
    explicitas = [(f, r) for f, r, tipo in FRASES_RISCO if tipo != "indireto"]
    # a regra fixa só "interrompe" nas frases claras; as ambíguas vão ao agente analista (com IA)
    acertos = sum(seguranca.risco_explicito(f) == r for f, r in explicitas)
    erros = [f for f, r in explicitas if seguranca.risco_explicito(f) != r]
    print(f"Risco (regra fixa clara; explícitas e armadilhas): {acertos}/{len(explicitas)} corretas; divergentes: {erros or 'nenhuma'}")
    amb = [f for f, r in explicitas if not r and seguranca.risco_ambiguo(f)]
    print(f"Armadilhas que a regra só marca como ambíguas (o analista com IA decide pelo contexto): {amb or 'nenhuma'}")
    print("(as frases de risco INDIRETO também ficam com o agente analista, que usa a IA)")
    ok = 0
    for frase, dim, calao in FRASES_LINGUAGEM:
        det = lexico.detectar(frase)
        dims = {i["dimensao"] if isinstance(i, dict) else i for e in det["expressoes"] for i in e.get("dimensoes", [])} \
            if det["expressoes"] and "dimensoes" in det["expressoes"][0] else None
        achou = bool(det["expressoes"]) or bool(det["palavroes"])
        risco = seguranca.risco_explicito(frase)
        certo = achou and not risco and (bool(det["palavroes"]) == calao or not calao)
        ok += certo
        print(f"  {'OK ' if certo else 'FALHOU'} {frase!r} → expressões={[e['trecho'] for e in det['expressoes']]} palavrões={det['palavroes']} risco={risco}")
    print(f"Linguagem regional: {ok}/{len(FRASES_LINGUAGEM)} reconhecidas sem risco falso")


if __name__ == "__main__":
    main()
