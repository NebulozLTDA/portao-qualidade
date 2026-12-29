"""Mede o portão de latência: a mesma busca contra ela mesma, e contra ela mesma mais lenta por um fator conhecido.

Usa os tempos gravados por cronometrar_radar.py. Cada tentativa pega um trecho seguido das voltas gravadas, na ordem em
que aconteceram, porque o vizinho barulhento e o cache não são sorteados: eles vêm em ondas.

    uv run python experimentos/latencia.py
"""

import json
import sys
from pathlib import Path

import numpy as np

from portao.casos import Casos, juntar
from portao.config import Config, Metrica
from portao.veredito import comparar

RAIZ = Path(__file__).parent.parent
FATORES = (1.0, 1.05, 1.1, 1.2, 1.5)
JANELA = 10  # voltas seguidas que o portão de 5 voltas consome
CONFIG = Config((Metrica("ms", "menor", 0.1, True, True),), voltas=JANELA // 2)
SO_CASOS = Config((Metrica("ms", "menor", 0.1, True),))  # sem tratar a volta como grupo


def casos(ms: np.ndarray, grupos: list[str]) -> Casos:
    ids = [f"{g}/{n}" for n, g in enumerate(grupos)]
    return Casos(dict(zip(ids, grupos, strict=True)), {"ms": dict(zip(ids, ms.tolist(), strict=True))})


def tentativa(janela: np.ndarray, grupos: list[str], fator: float) -> dict[str, bool]:
    # Mesma ordem de rodar.py: base, nova, nova, base, base, nova
    n = JANELA // 2
    base = [casos(janela[2 * v + (v % 2)], grupos) for v in range(n)]
    nova = [casos(janela[2 * v + 1 - (v % 2)] * fator, grupos) for v in range(n)]
    voltas = list(zip(base, nova, strict=True))
    return {
        "média, uma volta de cada": bool(janela[1].mean() * fator > janela[0].mean() * 1.1),
        "pareado, uma volta de cada": comparar(base[0], nova[0], SO_CASOS).bloqueia,
        "pareado, mediana de 5 voltas": comparar(juntar(base), juntar(nova), SO_CASOS).bloqueia,
        "este portão, 5 voltas": comparar(juntar(base), juntar(nova), CONFIG, voltas).bloqueia,
    }


def main() -> None:
    saida = {}
    for nome in sys.argv[1:] or ("livre", "ocupada"):
        gravacoes = [json.loads(a.read_text()) for a in sorted((RAIZ / "dados").glob(f"tempos_{nome}_*.json"))]
        ms = np.array([volta for g in gravacoes for volta in g["ms"]])
        # Nenhuma tentativa cruza duas gravações
        inicios = [n * len(g["ms"]) + i for n, g in enumerate(gravacoes) for i in range(len(g["ms"]) - JANELA + 1)]
        saida[nome] = {
            "gravacoes": len(gravacoes),
            "tentativas": len(inicios),
            "perguntas": ms.shape[1],
            "mediana_ms": round(float(np.median(ms)), 1),
        }
        print(f"\nmáquina {nome}: {len(inicios)} tentativas, mediana {np.median(ms):.1f} ms")
        for fator in FATORES:
            vezes = [tentativa(ms[i : i + JANELA], gravacoes[0]["grupos"], fator) for i in inicios]
            taxas = {k: round(float(np.mean([v[k] for v in vezes])), 3) for k in vezes[0]}
            saida[nome][f"{fator - 1:.0%} mais lenta"] = taxas
            print(f"{fator - 1:4.0%} mais lenta", taxas, flush=True)
    if sys.argv[1:]:
        return
    (RAIZ / "experimentos" / "resultados" / "latencia.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
