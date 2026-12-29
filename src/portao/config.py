"""Lê o portao.toml. Chave desconhecida é erro: um nome digitado errado desligaria a proteção em silêncio."""

import math
import tomllib
from dataclasses import dataclass, field, fields

from .casos import ErroDeUso


@dataclass(frozen=True)
class Metrica:
    nome: str
    melhor: str = "maior"  # ou "menor"
    margem: float = 0.01  # queda tolerada: em pontos, ou em proporção se `relativa`
    relativa: bool = False
    tempo: bool = False  # depende da máquina, não só do código. Implica melhor = "menor" e relativa


@dataclass(frozen=True)
class Config:
    metricas: tuple[Metrica, ...]
    comando: str = ""  # {saida} vira o caminho do JSONL a gravar
    alfa: float = 0.05
    voltas: int = 1
    limite_min: float = 60
    na_duvida: str = "passa"  # ou "bloqueia": o que fazer com queda acima da margem, mas sem prova
    avaliacao: tuple[str, ...] = ()  # pastas da própria avaliação, para avisar quando a mudança mexe nelas
    ligar: tuple[str, ...] = field(default=())  # pastas fora do git (dados, modelos) que a base também precisa


def _conferir(tipo: type, dados: dict, onde: str) -> None:
    validas = {f.name for f in fields(tipo)} - ({"nome"} if tipo is Metrica else set())
    if estranhas := sorted(set(dados) - validas):
        raise ErroDeUso(f"{onde}: não conheço {', '.join(estranhas)}. Opções: {', '.join(sorted(validas))}")


def _numero(valor: object, onde: str, minimo: float, maximo: float) -> None:
    if isinstance(valor, bool) or not isinstance(valor, int | float) or not minimo <= valor <= maximo:
        raise ErroDeUso(f"{onde} deve ser um número entre {minimo:g} e {maximo:g}")


def ler(texto: str, onde: str = "portao.toml") -> Config:
    try:
        dados = tomllib.loads(texto)
    except tomllib.TOMLDecodeError as erro:
        raise ErroDeUso(f"{onde}: {erro}") from None
    _conferir(Config, dados, onde)
    if not isinstance(dados.get("metricas"), dict) or not dados["metricas"]:
        raise ErroDeUso(f"{onde}: declare ao menos uma métrica, como [metricas.acerto]")
    metricas = []
    for nome, opcoes in dados.pop("metricas").items():
        if not isinstance(opcoes, dict):
            raise ErroDeUso(f"{onde}: {nome} deve ser uma seção, como [metricas.{nome}]")
        _conferir(Metrica, opcoes, f"{onde}, métrica {nome}")
        if opcoes.get("tempo") is True:
            opcoes = {"melhor": "menor", "relativa": True} | opcoes
        metrica = Metrica(nome, **opcoes)
        if metrica.melhor not in ("maior", "menor"):
            raise ErroDeUso(f'{onde}, métrica {nome}: melhor deve ser "maior" ou "menor"')
        if not isinstance(metrica.relativa, bool) or not isinstance(metrica.tempo, bool):
            raise ErroDeUso(f"{onde}, métrica {nome}: relativa e tempo devem ser true ou false")
        _numero(metrica.margem, f"{onde}, margem de {nome}", 0, 1e9)
        metricas.append(metrica)
    for lista in ("avaliacao", "ligar"):
        # "evals/" sem colchetes viraria seis letras soltas, e o aviso nunca sairia
        if not isinstance(dados.get(lista, []), list):
            raise ErroDeUso(f'{onde}: {lista} deve ser uma lista, como ["evals/"]')
        dados[lista] = tuple(dados.get(lista, []))
    config = Config(tuple(metricas), **dados)
    _numero(config.alfa, f"{onde}, alfa", 0.0001, 0.5)
    _numero(config.voltas, f"{onde}, voltas", 1, 100)
    if not isinstance(config.voltas, int):
        raise ErroDeUso(f"{onde}: voltas deve ser um número inteiro")
    # Com n voltas, a piora que se repete em todas sai por acaso 1 vez em 2**n. Menos que isso nunca provaria nada
    minimo = math.floor(-math.log2(config.alfa)) + 1
    if any(m.tempo for m in metricas) and config.voltas < minimo:
        raise ErroDeUso(f"{onde}: métrica de tempo precisa de voltas = {minimo} ou mais, porque a máquina oscila")
    _numero(config.limite_min, f"{onde}, limite_min", 0.01, 1440)
    if config.na_duvida not in ("passa", "bloqueia"):
        raise ErroDeUso(f'{onde}: na_duvida deve ser "passa" ou "bloqueia"')
    return config
