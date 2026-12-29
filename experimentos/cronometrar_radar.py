"""Cronometra a mesma busca do Radar de Editais, muitas voltas seguidas, sem mudar nada no código.

Rode dentro do radar-editais, com o Python dele e o Postgres no ar, passando o arquivo a gravar, quantos processos
concorrentes simulam uma máquina ocupada e a semente deles:
    .venv/bin/python ../portao-qualidade/experimentos/cronometrar_radar.py ../portao-qualidade/dados/tempos_ocupada_1.json 5 1
"""

import json
import multiprocessing
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, "evals")
import busca as avaliacao

VOLTAS, PERGUNTAS = 36, 80


def ocupar(semente: int) -> None:
    """Trabalha e descansa em períodos irregulares, como os vizinhos de uma máquina compartilhada."""
    sorteio = random.Random(semente)
    while True:
        fim = time.perf_counter() + sorteio.uniform(0.5, 4)
        while time.perf_counter() < fim:
            sum(range(1000))
        time.sleep(sorteio.uniform(0.5, 4))


def main() -> None:
    destino, vizinhos, semente = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    todas = [json.loads(x) for x in Path("evals/busca.jsonl").read_text().splitlines()]
    perguntas = random.Random(2027).sample(todas, PERGUNTAS)
    processos = [multiprocessing.Process(target=ocupar, args=(100 * semente + n,), daemon=True) for n in range(vizinhos)]
    for p in processos:
        p.start()
    for q in perguntas:  # aquece o cache antes de contar
        avaliacao.posicao(q, "bm25+capa:tipo", 5)
    ms = [[avaliacao.posicao(q, "bm25+capa:tipo", 5)[1] for q in perguntas] for _ in range(VOLTAS)]
    for p in processos:
        p.terminate()
    destino.write_text(json.dumps({"vizinhos": vizinhos, "grupos": [q["edital"] for q in perguntas], "ms": ms}))
    print(destino.name, "mediana de cada volta:", [round(sorted(v)[len(v) // 2], 1) for v in ms][:12], flush=True)


if __name__ == "__main__":
    main()
