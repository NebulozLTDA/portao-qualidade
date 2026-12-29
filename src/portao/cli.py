"""portao comparar | portao rodar. Sai com 0 se passa, 1 se bloqueia, 2 se não deu para decidir."""

import argparse
import sys
from pathlib import Path

from . import casos, config, relato
from .casos import ErroDeUso
from .rodar import ARQUIVO, NovaFalhou, rodar
from .veredito import comparar


def _publicar(texto: str, resumo: Path | None) -> None:
    print(texto)
    if resumo:
        with resumo.open("a", encoding="utf-8") as saida:
            saida.write(texto + "\n")


def main(argumentos: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="portao", description="Barra a mudança que piora um sistema de IA.")
    comandos = p.add_subparsers(dest="comando", required=True)
    c = comandos.add_parser("comparar", help="compara dois arquivos de casos")
    c.add_argument("base", type=Path)
    c.add_argument("nova", type=Path)
    c.add_argument("--config", type=Path, default=Path(ARQUIVO))
    r = comandos.add_parser("rodar", help="roda a avaliação na base e no diretório atual, e compara")
    r.add_argument("--base", default="origin/main", help="branch ou commit de comparação (padrão: origin/main)")
    for x in (c, r):
        x.add_argument("--resumo", type=Path, help="acrescenta o relatório a este arquivo Markdown")
    a = p.parse_args(argumentos)
    try:
        if a.comando == "comparar":
            if not a.config.exists():
                raise ErroDeUso(f"não achei {a.config}")
            v = comparar(casos.ler(a.base), casos.ler(a.nova), config.ler(a.config.read_text(encoding="utf-8"), str(a.config)))
        else:
            v = rodar(Path.cwd(), a.base)
    except NovaFalhou as erro:
        _publicar(
            f"## ❌ Bloqueado: a avaliação falhou na versão nova\n\n```text\n{str(erro).replace('```', '')}\n```\n", a.resumo
        )
        return 1
    except ErroDeUso as erro:
        print(f"portao: {erro}", file=sys.stderr)
        return 2
    if v is None:
        _publicar(
            "## ✅ Passou\n\nPrimeira vez do portão neste repositório: a base ainda não tem com o que comparar.\n", a.resumo
        )
        return 0
    _publicar(relato.markdown(v), a.resumo)
    return int(v.bloqueia)


if __name__ == "__main__":
    sys.exit(main())
