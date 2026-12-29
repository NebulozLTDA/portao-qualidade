"""Junta caso, estatística e configuração num veredito."""

from dataclasses import dataclass, field

import numpy as np

from .casos import Casos, ErroDeUso
from .config import Config, Metrica
from .estatistica import Queda, acaso, holm, medir, menor_queda_visivel


@dataclass
class Linha:
    metrica: Metrica
    base: float
    nova: float
    queda: Queda
    p: float  # já corrigido pelo número de métricas
    situacao: str  # "piorou", "duvida" ou "passou"
    binaria: bool  # todo caso vale 0 ou 1
    visivel: float | None  # menor queda que este conjunto enxerga, só para métrica binária
    pioraram: list[str] = field(default_factory=list)
    melhoraram: list[str] = field(default_factory=list)


@dataclass
class Veredito:
    linhas: list[Linha]
    sumidos: dict[str, list[str]]  # métrica -> casos que a base respondeu e a nova não
    novos: int
    avisos: list[str] = field(default_factory=list)
    na_duvida: str = "passa"

    @property
    def bloqueia(self) -> bool:
        ruins = ("piorou", "duvida") if self.na_duvida == "bloqueia" else ("piorou",)
        return bool(self.sumidos) or any(linha.situacao in ruins for linha in self.linhas)


def _perdas(metrica: Metrica, base: np.ndarray, nova: np.ndarray) -> np.ndarray:
    if metrica.relativa:
        if (base <= 0).any() or (nova <= 0).any():
            raise ErroDeUso(f"a métrica {metrica.nome} é relativa e tem valor zero ou negativo")
        base, nova = np.log(base), np.log(nova)
    return base - nova if metrica.melhor == "maior" else nova - base


def _acaso_das_voltas(metrica: Metrica, voltas: list[tuple[Casos, Casos]]) -> float:
    """A máquina que engasga atrasa todos os casos da volta juntos. Por isso, em tempo, a volta também é um grupo."""
    medias = []
    for base, nova in voltas:
        a, b = base.metricas[metrica.nome], nova.metricas[metrica.nome]
        ids = sorted(set(a) & set(b))
        medias.append(_perdas(metrica, np.array([a[i] for i in ids]), np.array([b[i] for i in ids])).mean())
    return acaso(np.array(medias), np.random.default_rng(0))


def comparar(base: Casos, nova: Casos, config: Config, voltas: list[tuple[Casos, Casos]] = ()) -> Veredito:
    """`base` e `nova` trazem a mediana das voltas; `voltas`, cada par medido, só é preciso para métrica de tempo."""
    linhas, sumidos = [], {}
    for metrica in config.metricas:
        antes, depois = base.metricas.get(metrica.nome, {}), nova.metricas.get(metrica.nome, {})
        if not antes:
            raise ErroDeUso(f"a base não tem a métrica {metrica.nome}")
        # Sumir com o caso difícil é o jeito mais fácil de subir a nota
        if faltam := sorted(set(antes) - set(depois)):
            sumidos[metrica.nome] = faltam
        ids = sorted(set(antes) & set(depois))
        if not ids:
            continue
        a, b = np.array([antes[i] for i in ids]), np.array([depois[i] for i in ids])
        grupos = np.array([base.grupos[i] for i in ids])
        perdas = _perdas(metrica, a, b)
        queda = medir(perdas, grupos)
        binaria = not metrica.relativa and metrica.melhor == "maior" and bool(np.isin(a, (0, 1)).all())
        visivel = menor_queda_visivel(a, grupos, config.alfa / len(config.metricas), metrica.margem) if binaria else None
        ordem = np.argsort(-perdas, kind="stable")
        linhas.append(
            Linha(
                metrica, float(a.mean()), float(b.mean()), queda, queda.p, "passou", binaria, visivel,
                [ids[i] for i in ordem if perdas[i] > 0],
                [ids[i] for i in ordem[::-1] if perdas[i] < 0],
            )
        )  # fmt: skip
    for linha, p in zip(linhas, holm([linha.p for linha in linhas]), strict=True):
        linha.p = p
        margem = float(np.log1p(linha.metrica.margem)) if linha.metrica.relativa else linha.metrica.margem
        if linha.queda.media > margem + 1e-12:
            linha.situacao = "piorou" if p < config.alfa else "duvida"
        if linha.metrica.tempo and linha.situacao == "piorou":
            linha.p = max(linha.p, _acaso_das_voltas(linha.metrica, voltas))
            linha.situacao = "piorou" if linha.p < config.alfa else "duvida"
    novos = len(set(nova.grupos) - set(base.grupos))
    return Veredito(linhas, sumidos, novos, na_duvida=config.na_duvida)
