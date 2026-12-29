"""Sabota as regras do Auditor de Atendimento, uma mudança por vez, e guarda o acerto por caso.

Rode dentro do projeto avaliado, com o Python dele, passando o arquivo a gravar:
    .venv/bin/python ../portao-qualidade/experimentos/sabotar_auditor.py ../portao-qualidade/dados/auditor.json
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, "evals")
from auditor import itens, regras
from auditor.itens import ITENS

import dados

LIGACOES = [m["id"] for m in dados.manifesto(None)]
REAIS = dados.rotulos("dev") | dados.rotulos("teste")
HUMANA = {i: dados.falas(i) for i in LIGACOES}
AUTOMATICA = {i: dados.transcricao(i, "limpo")["falas"] for i in LIGACOES}


def acertos(falas: dict) -> list[int]:
    saida = []
    for i in LIGACOES:
        julgado = regras.julgar(falas[i])
        saida += [int(julgado[k.chave].valor == REAIS[i][k.chave]) for k in ITENS]
    return saida


def com(alvo, nome, valor) -> list[int]:
    antigo = getattr(alvo, nome)
    setattr(alvo, nome, valor)
    try:
        return acertos(HUMANA)
    finally:
        setattr(alvo, nome, antigo)


variantes = {"base": acertos(HUMANA), "transcrição automática": acertos(AUTOMATICA)}
for item, padroes in regras.REGRAS.items():
    for n in range(len(padroes)):
        sem = {**regras.REGRAS, item: padroes[:n] + padroes[n + 1 :]}
        variantes[f"sem a regra {n + 1} de {item}"] = com(regras, "REGRAS", sem)
    sem_caixa = {**regras.REGRAS, item: [re.compile(p, re.I) for p in padroes]}
    variantes[f"{item} ignora maiúsculas"] = com(regras, "REGRAS", sem_caixa)
variantes["sem limpar hesitação"] = com(regras, "limpar", lambda t: t)
variantes["sem a exceção do condicional"] = com(regras, "_CONDICIONAL", re.compile("(?!)"))
for corte in (1, 2, 3, 8, 15):
    original = itens.janela

    def janela(falas, item, corte=corte, original=original):
        dele = original(falas, itens.POR_CHAVE["nome"])
        if item.trecho == "abertura":
            return dele[:corte]
        return dele[-corte:] if item.trecho == "despedida" else original(falas, item)

    variantes[f"abertura e despedida com {corte} falas"] = com(regras, "janela", janela)

destino = Path(sys.argv[1])
destino.parent.mkdir(exist_ok=True)
casos = [f"{i}/{k.chave}" for i in LIGACOES for k in ITENS]
destino.write_text(json.dumps({"casos": casos, "grupos": [c.split("/")[0] for c in casos], "variantes": variantes}))
print(
    len(casos), "casos,", len(LIGACOES), "grupos,", len(variantes) - 1, "variantes, base", sum(variantes["base"]) / len(casos)
)
