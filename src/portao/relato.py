"""Escreve o veredito em Markdown, para o terminal e para o resumo do GitHub Actions."""

import math
import re

from .veredito import Linha, Veredito

_ROTULO = {"piorou": "❌ piorou", "duvida": "⚠️ piorou, sem prova", "passou": "✅ passou"}
_MOSTRAR = 15


def _limpo(texto: str) -> str:
    """O nome do caso vem da mudança em análise: não pode virar tabela, link, menção ou HTML no relatório."""
    return "`" + re.sub(r"[`|\r\n]", " ", texto)[:120].strip() + "`"


def _virgula(valor: float, casas: int) -> str:
    return f"{valor:.{casas}f}".replace(".", ",")


def _valor(linha: Linha, valor: float) -> str:
    return _virgula(valor * 100, 1) + "%" if linha.binaria else _virgula(valor, 3 if abs(valor) < 10 else 1)


def _com_sinal(valor: float, casas: int, unidade: str = "") -> str:
    valor = round(valor, casas) + 0.0  # o + 0.0 transforma -0.0 em 0.0
    return ("+" if valor > 0 else "") + _virgula(valor, casas) + unidade


def _mudanca(linha: Linha, perda: float) -> str:
    """Mudança com o sinal da métrica: +12% de tempo é pior, +12 pontos de acerto é melhor."""
    sinal = -perda if linha.metrica.melhor == "maior" else perda
    if linha.metrica.relativa:
        return _com_sinal(math.expm1(sinal) * 100, 1, "%")
    if linha.binaria:
        return _com_sinal(sinal * 100, 1, " p.p.")
    return _com_sinal(sinal, 3)


def _acaso(p: float) -> str:
    return "menos de 0,1%" if p < 0.001 else _virgula(p * 100, 1) + "%"


def _lista(titulo: str, casos: list[str]) -> list[str]:
    if not casos:
        return []
    resto = f"\n- e mais {len(casos) - _MOSTRAR}" if len(casos) > _MOSTRAR else ""
    itens = "\n".join(f"- {_limpo(c)}" for c in casos[:_MOSTRAR])
    return [f"<details><summary>{titulo} ({len(casos)})</summary>\n\n{itens}{resto}\n\n</details>"]


def markdown(v: Veredito) -> str:
    ruins = [x for x in v.linhas if x.situacao == "piorou"]
    duvidas = [x for x in v.linhas if x.situacao == "duvida"]
    if v.sumidos:
        titulo = "❌ Bloqueado: há casos sem resposta na versão nova"
    elif ruins:
        titulo = "❌ Bloqueado: piorou em " + ", ".join(x.metrica.nome for x in ruins)
    elif duvidas and v.bloqueia:
        titulo = "❌ Bloqueado na dúvida: piorou, sem prova, em " + ", ".join(x.metrica.nome for x in duvidas)
    elif duvidas:
        titulo = "⚠️ Passou com ressalva: piorou em " + ", ".join(x.metrica.nome for x in duvidas) + ", mas pode ser acaso"
    else:
        titulo = "✅ Passou"
    partes = [f"## {titulo}"]
    if v.linhas:
        tabela = ["| Métrica | Base | Nova | Mudança (IC 95%) | Chance de ser acaso | Veredito |", "|---|---|---|---|---|---|"]
        for x in v.linhas:
            pontas = sorted((x.queda.baixo, x.queda.alto), reverse=x.metrica.melhor == "maior")
            faixa = " a ".join(_mudanca(x, ponta) for ponta in pontas)
            tabela.append(
                f"| {_limpo(x.metrica.nome)} | {_valor(x, x.base)} | {_valor(x, x.nova)} | {_mudanca(x, x.queda.media)} "
                f"({faixa}) | {_acaso(x.p) if x.queda.media > 0 else '–'} | {_ROTULO[x.situacao]} |"
            )
        partes.append("\n".join(tabela))
    for x in v.linhas:
        if x.visivel is not None:
            partes.append(
                f"Este conjunto enxerga quedas de {_virgula(x.visivel * 100, 1)} pontos ou mais em {_limpo(x.metrica.nome)}, "
                f"em 80% das vezes. Queda menor que isso costuma passar."
            )
        elif x.binaria:
            partes.append(f"⚠️ O conjunto é pequeno demais: nem errar tudo provaria uma piora em {_limpo(x.metrica.nome)}.")
    partes += [f"> {aviso}" for aviso in v.avisos]
    for nome, casos in v.sumidos.items():
        partes += _lista(f"Sem resposta em {_limpo(nome)}", casos)
    for x in v.linhas:
        partes += _lista(f"Pioraram em {_limpo(x.metrica.nome)}", x.pioraram)
        partes += _lista(f"Melhoraram em {_limpo(x.metrica.nome)}", x.melhoraram)
    if v.novos:
        partes.append(f"Casos novos, fora da conta porque a base não os tem: {v.novos}.")
    return "\n\n".join(partes) + "\n"
