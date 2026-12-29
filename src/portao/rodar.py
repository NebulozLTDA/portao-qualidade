"""Roda a avaliação nas duas versões do código e compara.

A base sai do git, num diretório à parte. A versão nova é o diretório atual, com o que ainda não foi commitado.
"""

import os
import shlex
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import casos, config
from .casos import Casos, ErroDeUso
from .veredito import Veredito, comparar

ARQUIVO = "portao.toml"


class NovaFalhou(Exception):
    """A avaliação não terminou na versão nova. Isso é motivo de bloqueio, não erro do portão."""


def _git(raiz: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(raiz), *args], capture_output=True, text=True)
    if r.returncode:
        raise ErroDeUso(f"git {args[0]} falhou: {r.stderr.strip()[-300:]}")
    return r.stdout


def _avaliar(pasta: Path, cfg: config.Config, saida: Path) -> Casos:
    comando = [parte.replace("{saida}", str(saida)) for parte in shlex.split(cfg.comando)]
    # O ambiente virtual do portão não pode vazar para o projeto avaliado
    ambiente = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    try:
        r = subprocess.run(comando, cwd=pasta, env=ambiente, timeout=cfg.limite_min * 60, capture_output=True, text=True)
    except FileNotFoundError:
        raise ErroDeUso(f"não achei o programa {comando[0]}") from None
    except subprocess.TimeoutExpired:
        raise ErroDeUso(f"a avaliação passou de {cfg.limite_min:g} min") from None
    if r.returncode:
        raise ErroDeUso(f"a avaliação saiu com código {r.returncode}:\n{(r.stderr or r.stdout).strip()[-1500:]}")
    return casos.ler(saida)


@contextmanager
def _copia(raiz: Path, commit: str, ligar: tuple[str, ...]) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="portao-") as tmp:
        pasta = Path(tmp) / "base"
        _git(raiz, "worktree", "add", "--detach", "--quiet", str(pasta), commit)
        try:
            for nome in ligar:
                destino = pasta / nome
                if (raiz / nome).exists() and not destino.exists():
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.symlink_to((raiz / nome).resolve())
            yield pasta
        finally:
            _git(raiz, "worktree", "remove", "--force", str(pasta))


def rodar(raiz: Path, ref: str) -> Veredito | None:
    """Devolve None quando a base ainda não tem portão: não há com o que comparar."""
    raiz = Path(_git(raiz, "rev-parse", "--show-toplevel").strip())
    try:
        commit = _git(raiz, "merge-base", "--end-of-options", ref, "HEAD").strip()
    except ErroDeUso as erro:
        raso = _git(raiz, "rev-parse", "--is-shallow-repository").strip() == "true"
        dica = " O clone é raso: use fetch-depth: 0 no actions/checkout." if raso else ""
        raise ErroDeUso(f"não achei a base {ref!r}.{dica} ({erro})") from None
    if not (raiz / ARQUIVO).exists():
        raise ErroDeUso(f"não há {ARQUIVO} em {raiz}")
    primeira = not _git(raiz, "ls-tree", "--name-only", commit, "--", ARQUIVO).strip()
    # A régua é a da base. Senão, bastaria a mudança afrouxar a margem para passar
    texto = (raiz / ARQUIVO).read_text(encoding="utf-8") if primeira else _git(raiz, "show", f"{commit}:{ARQUIVO}")
    cfg = config.ler(texto)
    if "{saida}" not in cfg.comando:
        raise ErroDeUso(f"{ARQUIVO}: o comando precisa de {{saida}}, o arquivo onde gravar os casos")

    with tempfile.TemporaryDirectory(prefix="portao-saida-") as tmp:

        def nova(volta: int) -> Casos:
            try:
                return _avaliar(raiz, cfg, Path(tmp) / f"nova{volta}.jsonl")
            except ErroDeUso as erro:
                raise NovaFalhou(str(erro)) from None

        if primeira:
            nova(0)
            return None
        antes, depois = [], []
        with _copia(raiz, commit, cfg.ligar) as pasta:
            for volta in range(cfg.voltas):
                # Alterna quem vai primeiro: cache quente e máquina cansada favoreceriam sempre o mesmo lado
                lados = [lambda v=volta: antes.append(_avaliar(pasta, cfg, Path(tmp) / f"base{v}.jsonl"))]
                lados.append(lambda v=volta: depois.append(nova(v)))
                for lado in lados if volta % 2 == 0 else reversed(lados):
                    lado()
    veredito = comparar(casos.juntar(antes), casos.juntar(depois), cfg, list(zip(antes, depois, strict=True)))
    mudou = [x for x in _git(raiz, "diff", "--name-only", commit).splitlines() if x]
    mudou += [x for x in _git(raiz, "ls-files", "--others", "--exclude-standard").splitlines() if x]
    if ARQUIVO in mudou:
        veredito.avisos.append(f"A mudança altera o {ARQUIVO}. Valeu a versão da base; a nova só vale depois do merge.")
    if tocados := sorted({x for x in mudou for p in cfg.avaliacao if x == p or x.startswith(p.rstrip("/") + "/")}):
        veredito.avisos.append(
            f"A mudança altera a própria avaliação ({len(tocados)} arquivo{'s' * (len(tocados) > 1)}). "
            "As duas notas podem não medir a mesma coisa."
        )
    return veredito
