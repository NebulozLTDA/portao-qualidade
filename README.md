# Portão de Qualidade

[English](README.en.md)

Barra a mudança que piora um sistema de IA. Roda a avaliação na versão atual e na nova, compara **caso a caso** e só
bloqueia quando a piora passa da margem e não parece acaso.

Serve para qualquer projeto que saiba gravar uma linha por caso avaliado: busca, extração, classificação, agentes.

```text
❌ Bloqueado: piorou em acerto

Métrica   Base    Nova    Mudança (IC 95%)               Chance de ser acaso   Veredito
acerto    94,6%   89,7%   -4,9 p.p. (-7,6 a -2,7 p.p.)   menos de 0,1%         ❌ piorou

Este conjunto enxerga quedas de 3,6 pontos ou mais em acerto, em 80% das vezes.
Pioraram em acerto (11): en_CA_Retail_1590819/mais_ajuda, en_CA_Retail_1590819/nome, ...
```

Saída real, resumida: apaguei duas expressões regulares do
[Auditor de Atendimento](https://github.com/NebulozLTDA/auditor-atendimento).

## Por que não usar "a nota caiu, bloqueia"

Porque a nota de um sistema de IA balança sozinha. Medi isso com 113 versões sabotadas de dois projetos reais, o Auditor e o
[Radar de Editais](https://github.com/NebulozLTDA/radar-editais): apaguei expressões regulares uma a uma, troquei a
transcrição humana pela automática, estraguei a busca. Como sei quanto cada sabotagem piora de verdade, dá para contar
quantas vezes cada portão erra.

Avaliação com 60 grupos (ligações ou editais). Das 113 sabotagens, 23 não mudaram caso nenhum e ficaram fora. As faixas de
queda têm 10, 13 e 4 sabotagens:

| Portão | Bloqueia mudança inofensiva | Pega queda de 1 a 2 pontos | de 2 a 5 | de 5 a 10 |
|---|---|---|---|---|
| Qualquer queda bloqueia | 36,4% | 95,6% | 99,4% | 100% |
| Queda de 2 pontos bloqueia | 3,6% | 27,6% | 82,2% | 99,2% |
| Teste estatístico sem parear | 1,1% | 1,5% | 24,2% | 56,8% |
| **Este portão** | **1,2%** | **47,2%** | **83,7%** | **96,6%** |

- **"Qualquer queda" trava uma em cada três mudanças que não pioram nada.**
- **O teste que compara só as duas notas quase não vê queda pequena.** Ele joga fora a informação de que os casos são os
  mesmos.
- **"Queda de 2 pontos" parece bom e tem um defeito escondido:** com 240 grupos, pega 21,5% das quedas de 1 a 2 pontos,
  menos que com 60. Coletar mais casos não ajuda. Neste portão, a mesma faixa sobe de 47,2% para 83,9%.

Agrupar importa quando a mudança mexe em muita coisa. Nas 12 sabotagens que alteram 5% dos casos ou mais, ignorar que casos
da mesma ligação erram juntos leva a 7,7% de bloqueios errados, acima dos 5% prometidos. Com grupos, são 3,4%. Nas demais, a
diferença entre os dois é pequena.

### Tempo é mais difícil que qualidade

Comparei a busca do Radar com ela mesma, sem mudar uma linha, e depois com ela mesma mais lenta por um fator conhecido.
Margem de 10%, numa máquina de 4 núcleos com 5 processos vizinhos trabalhando em ondas:

| Portão | Bloqueia o mesmo código | Pega 20% mais lenta | Pega 50% mais lenta |
|---|---|---|---|
| Compara a média de uma volta | 12,3% | 82,7% | 100% |
| Pareado, mediana de 5 voltas | 12,3% | 93,8% | 100% |
| **Este portão, 5 voltas** | **3,7%** | **74,1%** | **100%** |

Repetir e parear não bastam, porque o engasgo da máquina atrasa todos os casos da volta juntos. Por isso, em métrica de
tempo, a piora também precisa se repetir nas 5 voltas. Se a mudança for inofensiva, isso acontece por acaso 1 vez em 32.
A regra nasceu dessa conta, depois que duas tentativas minhas de ajuste falharam em gravações novas.

Se a máquina for muito ocupada, uma volta invertida entre 5 já derruba a prova. Suba para `voltas = 8`, que tolera uma.

Com a máquina livre, nenhum dos três bloqueou o mesmo código, e todos pegaram os 20%. São 81 tentativas na ocupada e 27
na livre, tiradas de janelas que se sobrepõem, então leia as taxas como ordem de grandeza.

## Usar

Precisa de [uv](https://docs.astral.sh/uv/) e git.

**1. Faça a avaliação gravar um caso por linha.** `grupo` junta casos que erram juntos, como as perguntas de um mesmo
documento. Os outros campos são métricas, com o nome que quiser.

```json
{"caso": "edital-12/prazo", "grupo": "edital-12", "acerto": 1, "ms": 41.7}
```

**2. Descreva o que proteger em `portao.toml`:**

```toml
comando = "uv run python evals/casos.py {saida}"
avaliacao = ["evals/"]
voltas = 5

[metricas.acerto]
margem = 0.01

[metricas.ms]
tempo = true
margem = 0.1
```

Sem métrica de tempo, apague `voltas`: uma basta, e a avaliação roda duas vezes em vez de dez.

**3. Rode antes de abrir o pull request**, com o que ainda nem foi commitado:

```bash
uvx --from git+https://github.com/NebulozLTDA/portao-qualidade@v1.0.0 portao rodar --base origin/main
```

**4. Ou em todo pull request:**

```yaml
on: pull_request
permissions:
  contents: read
jobs:
  portao:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: astral-sh/setup-uv@v7
      - uses: NebulozLTDA/portao-qualidade@v1.0.0
```

O job falha quando o portão bloqueia. Para impedir o merge, marque-o como obrigatório nas regras da branch.

Cada versão publicada fica como está, e a correção sai com outro número: para recebê-la, troque o número. De uma versão 1.x para
outra, o `portao.toml`, o formato dos casos e os códigos de saída não quebram. Mudança que quebre isso sai como 2.0.0.

Já tem os dois arquivos de casos? `portao comparar base.jsonl nova.jsonl`. Sai com 0 se passa, 1 se bloqueia e 2 se não deu
para decidir.

### Opções do `portao.toml`

| Opção | Padrão | O que faz |
|---|---|---|
| `comando` | | Roda a avaliação. `{saida}` vira o arquivo a gravar. |
| `voltas` | 1 | Repete a avaliação e usa a mediana de cada caso. Métrica de tempo exige 5. |
| `na_duvida` | `"passa"` | O que fazer com queda acima da margem, mas sem prova. `"bloqueia"` é mais rígido. |
| `alfa` | 0.05 | Risco aceito de bloquear uma mudança inofensiva. |
| `avaliacao` | | Pastas da avaliação. Mexer nelas gera aviso. |
| `ligar` | | Pastas fora do git, como dados e modelos, que a versão atual também precisa. |
| `limite_min` | 60 | Tempo máximo de cada avaliação, em minutos. |
| `margem` | 0.01 | Por métrica: queda tolerada. |
| `melhor` | `"maior"` | Por métrica: `"menor"` para custo e erro. |
| `relativa` | `false` | Por métrica: lê a margem como proporção. 0.1 é 10%. |
| `tempo` | `false` | Por métrica: depende da máquina. Implica `"menor"` e `relativa`. |

## Como decide

1. Subtrai as duas versões em cada caso e soma por grupo.
2. Sorteia 20 mil vezes qual versão seria a nova em cada grupo. Se a mudança não importasse, tanto faria. A parte dos
   sorteios com queda igual ou maior que a vista é a chance de ser acaso.
3. Com mais de uma métrica, corrige a conta (Holm), porque cada uma é uma chance a mais de errar.
4. Em métrica de tempo, exige também que a piora se repita em todas as voltas. A ordem alterna: base, nova, nova, base.
5. Bloqueia se a queda passa da margem **e** a chance de acaso fica abaixo de `alfa`.

O relatório também diz a menor queda que o conjunto enxerga. Nas sabotagens, as quedas acima desse número foram pegas
em 96% das vezes, e as abaixo dele, em 39%.

### Jeitos de enganar o portão

| Tentativa | O que acontece |
|---|---|
| Tirar o caso difícil da avaliação | Bloqueia: a versão nova deixou caso sem resposta. |
| Afrouxar a margem na mesma mudança | Vale o `portao.toml` da base. |
| Quebrar a avaliação | Bloqueia e mostra o erro. |
| Mudar o corretor para dar nota máxima | **Passa, com aviso.** Só uma pessoa sabe se a mudança no corretor é justa. |

## Limites conhecidos

- **A action só barrou pioras de propósito:** o projeto de exemplo, a cada envio para este repositório, e um
  [pull request de teste no Auditor](https://github.com/NebulozLTDA/auditor-atendimento/pull/2). Ainda não pegou uma piora
  acidental.
- **Custo não foi medido.** Entra como qualquer métrica com `melhor = "menor"`, mas os dois projetos rodam sem API paga.
- **Conjunto pequeno não faz milagre.** Com 30 grupos, metade das quedas de 2 a 5 pontos passa. O portão avisa.
- **As sabotagens são de regra e de busca, não de LLM.** Trocar um prompt muda muitos casos de uma vez, para os dois lados,
  que é a situação mais difícil. Só 12 das sabotagens chegam perto disso.
- **A medição reaproveita os mesmos casos.** Cada rodada sorteia grupos com repetição de um conjunto de 84 a 204 grupos.
- **Resposta que muda a cada execução** pede `voltas = 3` ou mais, e isso multiplica o custo da avaliação.
- **O portão executa o código da mudança.** Use `pull_request`, nunca `pull_request_target`, e não dê segredos ao job.
- Várias quedas pequenas, cada uma dentro da margem, passam uma por uma. Compare de vez em quando com uma versão antiga.

## Avaliar o próprio portão

```bash
uv run pytest
uv run python experimentos/medir.py
uv run python experimentos/latencia.py
```

Os dois últimos leem `dados/`, que fica fora do git. `experimentos/sabotar_auditor.py`, `sabotar_radar.py` e
`cronometrar_radar.py` geram esses arquivos dentro dos outros projetos. Os números medidos estão em
`experimentos/resultados/`.

## Licença

[MIT](LICENSE).
