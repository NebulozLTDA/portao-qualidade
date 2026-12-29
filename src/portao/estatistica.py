"""O teste por trás do veredito.

Compara as duas versões no mesmo caso e troca os sinais por grupo inteiro. Se a mudança fosse indiferente, tanto faria
qual versão é a nova em cada grupo; então sorteamos essa troca milhares de vezes e contamos em quantas a queda sai
tão grande quanto a observada. Não supõe distribuição nenhuma e respeita que casos do mesmo grupo erram juntos.
"""

from dataclasses import dataclass

import numpy as np

SORTEIOS = 20_000
_EXATO = 12  # até aqui, todas as trocas de sinal cabem na conta


@dataclass(frozen=True)
class Queda:
    """Positivo é pior. `p` é a chance de uma queda destas aparecer por acaso."""

    media: float
    baixo: float
    alto: float
    p: float
    grupos: int


def somar_por_grupo(perdas: np.ndarray, grupos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    _, onde = np.unique(grupos, return_inverse=True)
    return np.bincount(onde, weights=perdas), np.bincount(onde).astype(float)


def acaso(somas: np.ndarray, sorteio: np.random.Generator, sorteios: int = SORTEIOS) -> float:
    """Valor-p unilateral por troca de sinais. Grupo sem diferença não informa nada e sai da conta."""
    somas = somas[np.abs(somas) > 1e-12]
    n = len(somas)
    if n == 0:
        return 1.0
    visto = somas.sum() - 1e-9
    if n <= _EXATO:
        sinais = ((np.arange(2**n)[:, None] >> np.arange(n)) & 1) * 2.0 - 1
        return float((sinais @ somas >= visto).mean())
    sinais = sorteio.integers(0, 2, (sorteios, n), dtype=np.int8) * 2.0 - 1
    return float((1 + (sinais @ somas >= visto).sum()) / (1 + sorteios))


def medir(perdas: np.ndarray, grupos: np.ndarray, semente: int = 0, sorteios: int = SORTEIOS) -> Queda:
    sorteio = np.random.default_rng(semente)
    somas, tamanhos = somar_por_grupo(perdas, grupos)
    n = len(somas)
    pesos = sorteio.multinomial(n, np.full(n, 1 / n), size=4000)
    medias = (pesos @ somas) / (pesos @ tamanhos)
    baixo, alto = np.percentile(medias, [2.5, 97.5])
    return Queda(float(somas.sum() / tamanhos.sum()), float(baixo), float(alto), acaso(somas, sorteio, sorteios), n)


def holm(ps: list[float]) -> list[float]:
    """Corrige por testar várias métricas de uma vez: com 10 métricas a 5%, quase metade das mudanças boas cairia."""
    ordem = sorted(range(len(ps)), key=ps.__getitem__)
    corrigidos, maior = [0.0] * len(ps), 0.0
    for posicao, i in enumerate(ordem):
        maior = max(maior, min(1.0, ps[i] * (len(ps) - posicao)))
        corrigidos[i] = maior
    return corrigidos


def menor_queda_visivel(
    acertos: np.ndarray, grupos: np.ndarray, alfa: float, margem: float, chance: float = 0.8, semente: int = 0
) -> float | None:
    """Menor queda, em métrica de 0 ou 1, que o conjunto pega em 80% das vezes. None se nem perder tudo aparece.

    Supõe o caso mais fácil, em que a mudança só estraga. Se ela também conserta casos, a queda precisa ser maior.
    """
    sorteio = np.random.default_rng(semente)
    certos = np.flatnonzero(acertos == 1)
    _, onde = np.unique(grupos, return_inverse=True)

    def pega(quantos: int) -> bool:
        vistas = 0
        for _ in range(200):
            perdidos = sorteio.random(len(certos)) < quantos / len(certos)
            if perdidos.sum() / len(acertos) <= margem:
                continue
            somas = np.bincount(onde[certos[perdidos]], minlength=onde.max() + 1).astype(float)
            vistas += acaso(somas, sorteio, 1000) < alfa
        return vistas >= chance * 200

    if len(certos) == 0 or not pega(len(certos)):
        return None
    baixo, alto = 0, len(certos)
    while alto - baixo > 1:
        meio = (baixo + alto) // 2
        baixo, alto = (baixo, meio) if pega(meio) else (meio, alto)
    return alto / len(acertos)
