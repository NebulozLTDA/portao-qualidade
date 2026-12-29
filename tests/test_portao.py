import json
import subprocess
from math import comb

import numpy as np
import pytest

from portao import casos, config
from portao.casos import Casos, ErroDeUso
from portao.cli import main
from portao.estatistica import acaso, holm, medir, menor_queda_visivel
from portao.relato import markdown
from portao.veredito import comparar

SORTEIO = np.random.default_rng(1)


def lote(acertos, por_grupo=1, **outras) -> Casos:
    ids = [f"c{i:04}" for i in range(len(acertos))]
    metricas = {"acerto": dict(zip(ids, map(float, acertos), strict=True))}
    metricas |= {nome: dict(zip(ids, map(float, v), strict=True)) for nome, v in outras.items()}
    return Casos({c: f"g{i // por_grupo}" for i, c in enumerate(ids)}, metricas)


def cfg(extra: str = "", margem: float = 0.01) -> config.Config:
    return config.ler(f"{extra}\n[metricas.acerto]\nmargem = {margem}")


# Estatística


def test_troca_de_sinais_bate_com_a_conta_de_cabeca():
    assert acaso(np.ones(5), SORTEIO) == pytest.approx(1 / 32)  # cinco grupos pioraram, nenhum melhorou
    assert acaso(np.array([1.0, -1.0]), SORTEIO) == pytest.approx(0.75)
    assert acaso(np.zeros(9), SORTEIO) == 1.0


def test_sorteio_bate_com_a_binomial():
    somas = np.array([1.0] * 14 + [-1.0] * 6)  # 20 grupos: grande demais para a conta exata
    certo = sum(comb(20, k) for k in range(14, 21)) / 2**20
    assert acaso(somas, SORTEIO) == pytest.approx(certo, abs=0.01)


def test_oito_voltas_toleram_uma_invertida():
    assert acaso(np.array([1.0] * 7 + [-1.0]), SORTEIO) == 9 / 256


def test_dez_erros_num_grupo_so_valem_como_um():
    perdas = np.array([1.0] * 10 + [0.0] * 90)
    juntos, separados = np.repeat(np.arange(10), 10), np.arange(100)
    assert medir(perdas, juntos).p == 0.5
    assert medir(perdas, separados).p < 0.01


def test_holm():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_menor_queda_visivel_encolhe_com_mais_casos():
    pouco, muito = (menor_queda_visivel(np.ones(n), np.arange(n), 0.05, 0) for n in (50, 1000))
    assert 0.1 < pouco < 0.2 and muito < 0.01
    assert menor_queda_visivel(np.ones(3), np.arange(3), 0.05, 0) is None  # três casos nunca provam nada


def test_nao_promete_enxergar_queda_menor_que_a_margem():
    assert menor_queda_visivel(np.ones(2000), np.arange(2000), 0.05, 0.01) > 0.01


# Veredito


def test_iguais_passam():
    v = comparar(lote([1, 0, 1]), lote([1, 0, 1]), cfg())
    assert not v.bloqueia and v.linhas[0].situacao == "passou"


def test_queda_clara_bloqueia_e_diz_quais_casos():
    v = comparar(lote([1] * 100), lote([0] * 10 + [1] * 90), cfg())
    assert v.bloqueia and v.linhas[0].pioraram == [f"c{i:04}" for i in range(10)]


def test_queda_sem_prova_passa_ou_bloqueia_conforme_a_configuracao():
    base, nova = lote([1] * 100), lote([0] * 3 + [1] * 97)
    assert comparar(base, nova, cfg()).linhas[0].situacao == "duvida"
    assert not comparar(base, nova, cfg()).bloqueia
    assert comparar(base, nova, cfg('na_duvida = "bloqueia"')).bloqueia


def test_queda_provada_mas_dentro_da_margem_passa():
    assert not comparar(lote([1] * 1000), lote([0] * 8 + [1] * 992), cfg()).bloqueia


def test_sumir_com_o_caso_dificil_bloqueia():
    base, nova = lote([1, 0, 1]), lote([1, 0, 1])
    del nova.metricas["acerto"]["c0001"], nova.grupos["c0001"]
    v = comparar(base, nova, cfg())
    assert v.bloqueia and v.sumidos == {"acerto": ["c0001"]}


def test_caso_novo_nao_entra_na_conta():
    v = comparar(lote([1, 1]), lote([1, 1, 0]), cfg())
    assert v.novos == 1 and v.linhas[0].nova == 1


def test_tempo_relativo():
    c = config.ler('[metricas.ms]\nmelhor = "menor"\nrelativa = true\nmargem = 0.2')
    antes = SORTEIO.lognormal(3, 1, 60)
    assert comparar(lote(antes, ms=antes), lote(antes, ms=antes * 1.5), c).bloqueia
    assert not comparar(lote(antes, ms=antes), lote(antes, ms=antes * 1.1), c).bloqueia
    assert not comparar(lote(antes, ms=antes), lote(antes, ms=antes * 0.5), c).bloqueia


def test_engasgo_da_maquina_nao_prova_lentidao():
    c = config.ler("voltas = 5\n[metricas.ms]\ntempo = true\nmargem = 0.1")

    def rodada(base, nova):
        antes, depois = ([lote([1] * 40, ms=[10 * f] * 40) for f in fatores] for fatores in (base, nova))
        return comparar(casos.juntar(antes), casos.juntar(depois), c, list(zip(antes, depois, strict=True)))

    # Três engasgos seguidos do lado novo enganam a mediana, mas a quarta volta foi mais rápida
    engasgo = rodada((1, 1, 1, 1.1, 1), (1.4, 1.4, 1.4, 1, 1.4))
    assert engasgo.linhas[0].situacao == "duvida" and not engasgo.bloqueia
    lenta = rodada((1, 1, 1, 1.1, 1), (1.4, 1.4, 1.4, 1.2, 1.4))
    assert lenta.bloqueia and lenta.linhas[0].p == 1 / 32


# Leitura


@pytest.mark.parametrize(
    ("linhas", "erro"),
    [
        ("", "nenhum caso"),
        ("oi", "não é JSON"),
        ('{"acerto": 1}', "falta o campo caso"),
        ('{"caso": "a", "acerto": 1}\n{"caso": "a", "acerto": 0}', "repetido"),
        ('{"caso": "a", "acerto": "sim"}', "não é um número"),
        ('{"caso": "a", "acerto": NaN}', "não é um número"),
    ],
)
def test_arquivo_ruim(tmp_path, linhas, erro):
    (tmp_path / "x.jsonl").write_text(linhas)
    with pytest.raises(ErroDeUso, match=erro):
        casos.ler(tmp_path / "x.jsonl")


@pytest.mark.parametrize(
    ("texto", "erro"),
    [
        ("", "ao menos uma métrica"),
        ("[metricas.acerto]\nmargen = 0.1", "margen"),
        ("alpha = 0.1\n[metricas.acerto]", "alpha"),
        ('[metricas.acerto]\nmelhor = "alto"', "maior"),
        ("[metricas.acerto]\nmargem = -1", "entre"),
        ("[metricas", "portao.toml"),
        ("[metricas]\nacerto = 0.01", "seção"),
        ('avaliacao = "evals/"\n[metricas.acerto]', "lista"),
        ("voltas = 1.5\n[metricas.acerto]", "inteiro"),
        ('[metricas.ms]\nrelativa = "sim"', "true ou false"),
        ("voltas = 4\n[metricas.ms]\ntempo = true", "voltas = 5 ou mais"),
        ("voltas = 5\nalfa = 0.01\n[metricas.ms]\ntempo = true", "voltas = 7 ou mais"),
    ],
)
def test_configuracao_ruim(texto, erro):
    with pytest.raises(ErroDeUso, match=erro):
        config.ler(texto)


def test_voltas_viram_mediana():
    v = casos.juntar([lote([1], ms=[t]) for t in (10, 900, 12)])
    assert v.metricas["ms"]["c0000"] == 12


def test_mudanca_zero_nao_ganha_sinal():
    assert "| 0,0 p.p. (0,0 p.p. a 0,0 p.p.) |" in markdown(comparar(lote([1, 0]), lote([1, 0]), cfg()))


def test_avisa_quando_o_conjunto_nao_prova_nada():
    assert "pequeno demais" in markdown(comparar(lote([1] * 3), lote([0] * 3), cfg()))


def test_nome_do_caso_nao_escapa_do_relatorio():
    base, nova = lote([1] * 10), lote([0] * 10)
    for c in (base, nova):
        c.grupos["`|<img src=x> @fulano\n# oi"] = c.grupos.pop("c0000")
        c.metricas["acerto"]["`|<img src=x> @fulano\n# oi"] = c.metricas["acerto"].pop("c0000")
    texto = markdown(comparar(base, nova, cfg()))
    assert "- `<img src=x> @fulano # oi`" in texto


# No git, de ponta a ponta

AVALIA = """
import json, sys
from produto import responder
with open(sys.argv[1], "w") as f:
    for i in range(60):
        f.write(json.dumps({"caso": str(i), "acerto": int(responder(i) == i * 2)}) + "\\n")
"""
TOML = 'comando = "python3 avalia.py {saida}"\navaliacao = ["avalia.py"]\n[metricas.acerto]\nmargem = 0.01\n'


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)

    monkeypatch.chdir(tmp_path)
    git("init", "-q", "-b", "main")
    (tmp_path / "produto.py").write_text("def responder(i):\n    return i * 2\n")
    (tmp_path / "avalia.py").write_text(AVALIA)
    (tmp_path / "portao.toml").write_text(TOML)
    git("add", "-A")
    git("commit", "-qm", "base")
    tmp_path.joinpath(".git/info/exclude").write_text("__pycache__\nresumo.md\n")
    return tmp_path


def test_mudanca_inofensiva_passa(repo, capsys):
    (repo / "produto.py").write_text("def responder(i):\n    return i + i\n")
    assert main(["rodar", "--base", "main"]) == 0
    assert "✅ Passou" in capsys.readouterr().out
    assert subprocess.run(["git", "worktree", "list"], capture_output=True, text=True).stdout.count("\n") == 1


def test_mudanca_que_piora_bloqueia_e_escreve_resumo(repo):
    (repo / "produto.py").write_text("def responder(i):\n    return i * 2 if i % 5 else 0\n")
    assert main(["rodar", "--base", "main", "--resumo", "resumo.md"]) == 1
    assert "Bloqueado: piorou em acerto" in (repo / "resumo.md").read_text()


def test_afrouxar_a_regua_na_mesma_mudanca_nao_adianta(repo, capsys):
    (repo / "produto.py").write_text("def responder(i):\n    return 0\n")
    (repo / "portao.toml").write_text(TOML.replace("0.01", "1"))
    assert main(["rodar", "--base", "main"]) == 1
    assert "Valeu a versão da base" in capsys.readouterr().out


def test_mexer_na_avaliacao_gera_aviso(repo, capsys):
    (repo / "avalia.py").write_text(AVALIA.replace("responder(i) == i * 2", "True"))
    assert main(["rodar", "--base", "main"]) == 0
    assert "altera a própria avaliação (1 arquivo)" in capsys.readouterr().out


def test_avaliacao_que_quebra_na_versao_nova_bloqueia(repo, capsys):
    (repo / "produto.py").write_text("raise RuntimeError('quebrei')\n")
    assert main(["rodar", "--base", "main"]) == 1
    assert "quebrei" in capsys.readouterr().out


def test_primeira_vez_passa_e_base_inexistente_e_erro(repo, capsys):
    subprocess.run(["git", "rm", "-q", "--cached", "portao.toml"], check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "sem portão"], check=True)
    assert main(["rodar", "--base", "main"]) == 0
    assert "Primeira vez" in capsys.readouterr().out
    assert main(["rodar", "--base", "nao-existe"]) == 2


def test_comparar_pela_linha_de_comando(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for nome, erros in (("a", 0), ("b", 9)):
        linhas = [json.dumps({"caso": i, "acerto": int(i >= erros)}) for i in range(50)]
        (tmp_path / f"{nome}.jsonl").write_text("\n".join(linhas))
    (tmp_path / "portao.toml").write_text("[metricas.acerto]")
    assert main(["comparar", "a.jsonl", "b.jsonl"]) == 1
    assert main(["comparar", "b.jsonl", "a.jsonl"]) == 0
    assert main(["comparar", "a.jsonl", "sumiu.jsonl"]) == 2
