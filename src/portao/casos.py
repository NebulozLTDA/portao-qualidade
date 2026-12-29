"""Resultados por caso: uma linha JSON por pergunta, ligação ou documento avaliado.

    {"caso": "ligacao-12/nome", "grupo": "ligacao-12", "acerto": 1, "ms": 41.7}

`grupo` junta casos que erram juntos, como os itens de uma mesma ligação. Todo outro campo é uma métrica.
"""

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median


class ErroDeUso(Exception):
    """Entrada ou configuração errada: o portão não consegue dar veredito."""


@dataclass
class Casos:
    grupos: dict[str, str] = field(default_factory=dict)  # caso -> grupo
    metricas: dict[str, dict[str, float]] = field(default_factory=dict)  # métrica -> caso -> valor


def ler(caminho: str | Path) -> Casos:
    try:
        texto = Path(caminho).read_text(encoding="utf-8")
    except OSError as erro:
        raise ErroDeUso(f"não consegui ler {caminho}: {erro.strerror}") from None
    casos = Casos()
    for numero, linha in enumerate(texto.splitlines(), 1):
        if not linha.strip():
            continue
        onde = f"{caminho}, linha {numero}"
        try:
            dados = json.loads(linha)
        except json.JSONDecodeError:
            raise ErroDeUso(f"{onde}: não é JSON") from None
        if not isinstance(dados, dict) or "caso" not in dados:
            raise ErroDeUso(f"{onde}: falta o campo caso")
        id_ = str(dados.pop("caso"))
        if id_ in casos.grupos:
            raise ErroDeUso(f"{onde}: caso repetido, {id_}")
        casos.grupos[id_] = str(dados.pop("grupo", id_))
        for nome, valor in dados.items():
            if valor is None:
                continue
            if not isinstance(valor, int | float) or not math.isfinite(valor):
                raise ErroDeUso(f"{onde}: a métrica {nome} não é um número")
            casos.metricas.setdefault(nome, {})[id_] = float(valor)
    if not casos.grupos:
        raise ErroDeUso(f"{caminho} não tem nenhum caso")
    return casos


def juntar(voltas: list[Casos]) -> Casos:
    """Resume várias voltas pela mediana de cada caso."""
    if len(voltas) == 1:
        return voltas[0]
    junto = Casos(dict(voltas[0].grupos))
    for nome in voltas[0].metricas:
        for id_ in voltas[0].metricas[nome]:
            valores = [v.metricas.get(nome, {}).get(id_) for v in voltas]
            if None not in valores:  # caso que falhou numa volta conta como sumido
                junto.metricas.setdefault(nome, {})[id_] = median(valores)
    return junto
