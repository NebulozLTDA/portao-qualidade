"""Sabota a extração e a busca do Radar de Editais, uma mudança por vez, e guarda o acerto por caso.

Rode com o Python do projeto avaliado, com o Postgres dele no ar:
    cd radar-editais && .venv/bin/python ../portao-qualidade/experimentos/sabotar_radar.py ../portao-qualidade/dados
"""

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, "evals")
import busca as avaliacao
import extracao
from radar_editais import banco, busca, config, formatos, paginas, regras

PASTA = Path(sys.argv[1])
PASTA.mkdir(exist_ok=True)


def gravar(nome: str, casos: list[str], variantes: dict[str, list[int]]) -> None:
    grupos = [c.split("/")[0] for c in casos]
    (PASTA / f"{nome}.json").write_text(json.dumps({"casos": casos, "grupos": grupos, "variantes": variantes}))
    base = sum(variantes["base"]) / len(casos)
    print(
        nome,
        len(casos),
        "casos,",
        len(set(grupos)),
        "grupos,",
        len(variantes) - 1,
        "variantes, base",
        round(base, 3),
        flush=True,
    )


# Extração por regra

with banco.pool().connection() as c:
    TEXTOS: dict[str, list[str]] = {}
    for edital, texto in c.execute("select edital_id, texto from trechos order by edital_id, doc, pagina, ordem"):
        TEXTOS.setdefault(edital, []).append(texto)
GABARITO = {e: extracao.gabarito(e) for e in TEXTOS if any(t.texto for t in paginas.trechos_de(e))}
CASOS = [f"{e}/{campo}" for e, g in GABARITO.items() for campo in extracao.MEDIDOS if campo in g]


def extrair(textos=lambda t: t) -> list[int]:
    saida = []
    for caso in CASOS:
        edital, campo = caso.rsplit("/", 1)
        try:
            r = regras.extrair(textos(TEXTOS[edital]), campo)
        except AttributeError:  # data de 19xx derruba a extração; na prática o edital fica sem resposta
            saida.append(0)
            continue
        confere, informa = GABARITO[edital][campo]
        saida.append(int(confere(r.valor) if r else not informa))
    return saida


def trocar(nome: str, de: str, para: str) -> list[int]:
    antigo = getattr(regras, nome)
    novo = antigo.pattern.replace(de, para)
    assert novo != antigo.pattern, (nome, de)
    setattr(regras, nome, re.compile(novo, antigo.flags))
    try:
        return extrair()
    finally:
        setattr(regras, nome, antigo)


v = {"base": extrair()}
for de, para in [("{0,120}", "{0,60}"), ("{0,120}", "{0,20}"), ("{0,120}", "{0,300}"), ("total|", ""), ("global|", ""),
                 ("|estimado", ""), ("m[áa]ximo|", ""), (r",\d{2}", "")]:  # fmt: skip
    v[f"valor: {de} vira {para or 'nada'}"] = trocar("_VALOR", de, para)
for rotulo in ("sess[ãa]o|", "abertura|", "limite|", "t[ée]rmino|", "fim|", "|encerramento"):
    v[f"prazo: sem {rotulo.strip('|')}"] = trocar("_ROTULO_DATA", rotulo, "")
for de, para in [("administrativo|", ""), ("licitat[óo]rio|", ""), ("{3,}", "{8,}"), ("{3,}", "{1,}"), (r"\s*:?\s*", r"\s*")]:
    v[f"processo: {de} vira {para or 'nada'}"] = trocar("_PROCESSO", de, para)
for de, para in [("{0,40}", "{0,10}"), ("{0,40}", "{0,200}"), (r"fechado\s+e\s+aberto|", ""), (r"aberto\s+e\s+fechado|", "")]:
    v[f"modo: {de} vira {para or 'nada'}"] = trocar("_MODO", de, para)
v["registro: só no singular"] = trocar("_SRP", "pre[çc]os", "preço\\b")
antigo = regras.INICIO
for n in (1000, 3000, 12000, 10**9):
    regras.INICIO = n
    v[f"registro: lê {n} caracteres"] = extrair()
regras.INICIO = antigo
for n in (10, 40, 120):
    v[f"só os {n} primeiros trechos"] = extrair(lambda t, n=n: t[:n])
v["trechos de trás para a frente"] = extrair(lambda t: t[::-1])
gravar("extracao", CASOS, v)

# Busca dentro do edital

PERGUNTAS = [json.loads(x) for x in Path("evals/busca.jsonl").read_text().splitlines()]


def procurar(metodo: str = "bm25+capa:tipo", k: int = 5) -> list[int]:
    with ThreadPoolExecutor(4) as ex:
        return [int(p is not None) for p, _ in ex.map(lambda q: avaliacao.posicao(q, metodo, k), PERGUNTAS)]


def mudando(alvo, nome: str, valor) -> list[int]:
    antigo = getattr(alvo, nome)
    setattr(alvo, nome, valor)
    try:
        return procurar()
    finally:
        setattr(alvo, nome, antigo)


v = {"base": procurar()}
for metodo in ("bm25", "capa:tipo", "bm25:tipo", "bm25+capa"):
    v[f"método {metodo}"] = procurar(metodo)
for k in (3, 4):
    v[f"só {k} trechos"] = procurar(k=k)
for k1, b in ((0.5, 0.75), (2.0, 0.75), (1.2, 0.0), (1.2, 1.0), (0.1, 0.0)):
    sql = busca._BM25.replace(f"* {busca.K1 + 1} /", f"* {k1 + 1} /").replace(
        f"{busca.K1} * (1 - {busca.B} + {busca.B} *", f"{k1} * (1 - {b} + {b} *"
    )
    assert sql != busca._BM25
    v[f"BM25 com k1={k1} e b={b}"] = mudando(busca, "_BM25", sql)
for paginas_ in (1, 3, 6):
    v[f"capa com {paginas_} páginas"] = mudando(busca, "_CAPA", busca._CAPA.replace("pagina <= 2", f"pagina <= {paginas_}"))
v["capa fora de ordem"] = mudando(busca, "_CAPA", busca._CAPA.replace("pagina, doc, ordem", "ordem desc, pagina desc"))
original = busca.fundir
for rrf in (1, 10, 1000):
    v[f"fusão com k={rrf}"] = mudando(busca, "fundir", lambda *x, rrf=rrf: original(*x, k=rrf))
for campo, padrao in (("prazo", formatos.TEM_VALOR), ("processo", formatos.TEM_DATA), ("prazo", re.compile(""))):
    nome = f"forma errada para {campo}" if padrao.pattern else f"sem exigir forma de {campo}"
    v[nome] = mudando(avaliacao, "EXIGE", {**avaliacao.EXIGE, campo: padrao})
gravar("busca", [f"{p['edital']}/{n}" for n, p in enumerate(PERGUNTAS)], v)
print("dados de", config.DADOS.name)
