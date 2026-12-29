"""Mede o portão contra os portões simples, com sabotagens de efeito conhecido.

O conjunto inteiro faz o papel de mundo: nele se sabe quanto cada sabotagem piora de verdade. Cada rodada sorteia uma
avaliação menor desse mundo, como a que rodaria a cada mudança, e pergunta a cada portão se bloqueia.

Mudança inofensiva: a mesma sabotagem, mas sorteando em cada grupo qual das duas versões é a nova. Os casos mudam tanto
quanto antes, e a diferença real é zero.

    uv run python experimentos/medir.py
"""

import json
from math import comb
from pathlib import Path

import numpy as np

from portao.estatistica import menor_queda_visivel, somar_por_grupo

RAIZ = Path(__file__).parent.parent
TAMANHOS = (30, 60, 120, 240)
RODADAS, SORTEIOS, ALFA, MARGEM = 400, 1000, 0.05, 0.01
PORTOES = ("qualquer queda", "queda de 2 pontos", "teste sem parear", "pareado, sem grupos", "este portão")
FAIXAS = ((0.01, 0.02), (0.02, 0.05), (0.05, 0.10), (0.10, 1.0))


def cauda(maximo: int) -> np.ndarray:
    """cauda[n, k] = chance de k ou mais caras em n moedas."""
    tabela = np.zeros((maximo + 1, maximo + 2))
    for n in range(maximo + 1):
        pesos = np.array([comb(n, k) for k in range(n + 1)], dtype=object)
        acumulado = np.cumsum(pesos[::-1])[::-1]
        tabela[n, : n + 1] = [float(a / 2**n) for a in acumulado]
    return tabela


def bloqueios(piores, melhores, base, tamanhos, tabela, sorteio) -> np.ndarray:
    """Uma linha por portão, uma coluna por rodada. As entradas são (rodadas, grupos)."""
    n = tamanhos.sum(1)
    p, m = piores.sum(1).astype(int), melhores.sum(1).astype(int)
    queda = (p - m) / n
    antes = base.sum(1) / n
    media = antes - queda / 2
    erro = np.sqrt(np.maximum(media * (1 - media) * 2 / n, 1e-12))
    somas = (piores - melhores).astype(np.float32)
    sinais = sorteio.integers(0, 2, (SORTEIOS, somas.shape[1]), dtype=np.int8).astype(np.float32) * 2 - 1
    acaso = (1 + (sinais @ somas.T >= somas.sum(1) - 1e-3).sum(0)) / (1 + SORTEIOS)
    passou_margem = queda > MARGEM + 1e-12
    return np.array(
        [
            queda > 1e-12,
            queda >= 0.02 - 1e-12,
            queda / erro > 1.645,
            passou_margem & (tabela[p + m, p] < ALFA),
            passou_margem & (acaso < ALFA),
        ]
    )


def prever(base, grupos, quantos: int, sorteio) -> float:
    """O que `portao` diria enxergar com um conjunto deste tamanho, na mediana de 9 sorteios."""
    nomes = np.unique(grupos)
    onde = [np.flatnonzero(grupos == n) for n in nomes]
    vistos = []
    for volta in range(9):
        escolhidos = sorteio.integers(0, len(nomes), quantos)
        ids = np.concatenate([onde[e] for e in escolhidos])
        rotulos = np.concatenate([np.full(len(onde[e]), k) for k, e in enumerate(escolhidos)])
        vistos.append(menor_queda_visivel(base[ids], rotulos, ALFA, MARGEM, semente=volta) or 1.0)
    return float(np.median(vistos))


def main() -> None:
    sorteio = np.random.default_rng(2027)
    tabela = cauda(1100)
    medidas = []  # conjunto, tamanho, queda real, parte dos casos que mudou, inofensiva?, bloqueio por portão
    previsoes = []
    resumo = {}
    for conjunto in ("auditor", "extracao", "busca"):
        dados = json.loads((RAIZ / "dados" / f"{conjunto}.json").read_text())
        grupos, base = np.array(dados["grupos"]), np.array(dados["variantes"].pop("base"))
        quedas = {}
        for nome, valores in dados["variantes"].items():
            nova = np.array(valores)
            piores, tamanhos = somar_por_grupo((base > nova).astype(float), grupos)
            melhores, _ = somar_por_grupo((nova > base).astype(float), grupos)
            certos, _ = somar_por_grupo(base.astype(float), grupos)
            quedas[nome] = round(float((base - nova).mean()), 4)
            if not (piores + melhores).any():
                continue  # não mudou caso nenhum: todo portão deixa passar
            mudou = float((base != nova).mean())
            for g in TAMANHOS:
                ix = sorteio.integers(0, len(tamanhos), (RODADAS, g))
                troca = sorteio.random((RODADAS, g)) < 0.5
                a, b = piores[ix], melhores[ix]
                for inofensiva in (False, True):
                    x, y = (np.where(troca, b, a), np.where(troca, a, b)) if inofensiva else (a, b)
                    taxa = bloqueios(x, y, certos[ix], tamanhos[ix], tabela, sorteio).mean(1)
                    medidas.append((conjunto, g, quedas[nome], mudou, inofensiva, taxa))
        for g in TAMANHOS:
            previsoes.append((conjunto, g, prever(base, grupos, g, sorteio)))
        resumo[conjunto] = {
            "casos": len(base),
            "grupos": len(set(dados["grupos"])),
            "nota_da_base": round(float(base.mean()), 3),
            "sabotagens": len(quedas),
            "sem_efeito": sum(np.array_equal(base, np.array(v)) for v in dados["variantes"].values()),
            "quedas": dict(sorted(quedas.items(), key=lambda x: -x[1])),
        }

    def media(filtro) -> dict | None:
        taxas = [t for *resto, t in medidas if filtro(*resto)]
        if not taxas:
            return None
        return {"sabotagens": len(taxas)} | {p: round(float(v), 3) for p, v in zip(PORTOES, np.mean(taxas, 0), strict=True)}

    saida = {"rodadas": RODADAS, "alfa": ALFA, "margem": MARGEM, "conjuntos": resumo, "por_tamanho": {}}
    for g in TAMANHOS:
        bloco = {"inofensiva": media(lambda c, t, q, m, i, g=g: t == g and i)}
        for de, ate in FAIXAS:
            bloco[f"queda de {de:.0%} a {ate:.0%}"] = media(
                lambda c, t, q, m, i, g=g, de=de, ate=ate: t == g and not i and de < q <= ate
            )
        bloco["inofensiva, muda 5% dos casos ou mais"] = media(lambda c, t, q, m, i, g=g: t == g and i and m >= 0.05)
        bloco["queda de até 1%"] = media(lambda c, t, q, m, i, g=g: t == g and not i and 0 < q <= MARGEM)
        bloco["melhora ou igual"] = media(lambda c, t, q, m, i, g=g: t == g and not i and q <= 0)
        for conjunto in resumo:
            bloco[f"inofensiva em {conjunto}"] = media(lambda c, t, q, m, i, g=g, k=conjunto: t == g and i and c == k)
        saida["por_tamanho"][g] = bloco
        print(f"\n{g} grupos" + " " * 32 + "n   " + "  ".join(f"{p[:14]:>14}" for p in PORTOES))
        for nome, r in bloco.items():
            if r:
                print(f"{nome:40} {r['sabotagens']:3}   " + "  ".join(f"{r[p]:14.1%}" for p in PORTOES))
    # A previsão de "menor queda visível" se cumpre? Acima dela, o portão deveria pegar 80% ou mais
    saida["previsao"] = []
    for conjunto, g, visivel in previsoes:
        acima = [t[-1] for c, t_, q, m, i, t in medidas if (c, t_, i) == (conjunto, g, False) and q >= visivel]
        abaixo = [t[-1] for c, t_, q, m, i, t in medidas if (c, t_, i) == (conjunto, g, False) and MARGEM < q < visivel]
        linha = {"conjunto": conjunto, "grupos": g, "menor_queda_visivel": round(visivel, 4)}
        linha |= {"sabotagens_acima": len(acima), "pegas_acima": round(float(np.mean(acima)), 3) if acima else None}
        linha |= {"sabotagens_abaixo": len(abaixo), "pegas_abaixo": round(float(np.mean(abaixo)), 3) if abaixo else None}
        saida["previsao"].append(linha)
        print(linha)
    pasta = RAIZ / "experimentos" / "resultados"
    pasta.mkdir(exist_ok=True)
    (pasta / "portoes.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
