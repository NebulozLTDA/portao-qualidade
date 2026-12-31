# Portão de Qualidade (Quality Gate)

[Português](README.md)

Stops the change that makes an AI system worse. It runs the evaluation on the current version and on the new one, compares them
**case by case**, and only blocks when the drop is past the margin and doesn't look like chance.

It works for any project that can write one line per evaluated case: search, extraction, classification, agents.

```text
❌ Blocked: accuracy got worse

Metric    Base    New     Change (95% CI)                Probability of chance   Verdict
acerto    94.6%   89.7%   -4.9 pp (-7.6 to -2.7 pp)      less than 0.1%          ❌ worse

This set sees drops of 3.6 points or more in accuracy, 80% of the time.
Worse in accuracy (11): en_CA_Retail_1590819/mais_ajuda, en_CA_Retail_1590819/nome, ...
```

Real output, shortened and translated: I deleted two regular expressions from
[Auditor de Atendimento](https://github.com/NebulozLTDA/auditor-atendimento), a call center auditor. The tool itself reports in
Portuguese, and its commands and options are in Portuguese too. Each one is explained below.

## Why not use "the score dropped, block it"

Because an AI system's score moves on its own. I measured this with 113 sabotaged versions of two real projects, Auditor and
[Radar de Editais](https://github.com/NebulozLTDA/radar-editais), which reads public tenders: I deleted regular expressions one
by one, swapped the human transcript for the automatic one, broke the search. Since I know how much each sabotage really hurts,
I can count how often each gate gets it wrong.

Evaluation with 60 groups (calls or tenders). Of the 113 sabotages, 23 changed no case at all and were left out. The drop
ranges have 10, 13 and 4 sabotages:

| Gate | Blocks a harmless change | Catches a drop of 1 to 2 points | of 2 to 5 | of 5 to 10 |
|---|---|---|---|---|
| Any drop blocks | 36.4% | 95.6% | 99.4% | 100% |
| A 2-point drop blocks | 3.6% | 27.6% | 82.2% | 99.2% |
| Unpaired statistical test | 1.1% | 1.5% | 24.2% | 56.8% |
| **This gate** | **1.2%** | **47.2%** | **83.7%** | **96.6%** |

- **"Any drop" stops one in every three changes that make nothing worse.**
- **The test that only compares the two scores barely sees a small drop.** It throws away the information that the cases are
  the same.
- **"A 2-point drop" looks good and has a hidden flaw:** with 240 groups, it catches 21.5% of the drops of 1 to 2 points, fewer
  than with 60. Collecting more cases doesn't help. In this gate, the same range goes from 47.2% to 83.9%.

Grouping matters when the change touches a lot. In the 12 sabotages that alter 5% of the cases or more, ignoring that cases from
the same call fail together leads to 7.7% wrong blocks, above the promised 5%. With groups, it is 3.4%. In the others, the
difference between the two is small.

### Time is harder than quality

I compared the Radar search with itself, without changing a line, and then with itself slowed down by a known factor. Margin of
10%, on a 4-core machine with 5 neighboring processes working in waves:

| Gate | Blocks the same code | Catches 20% slower | Catches 50% slower |
|---|---|---|---|
| Compares the average of one round | 12.3% | 82.7% | 100% |
| Paired, median of 5 rounds | 12.3% | 93.8% | 100% |
| **This gate, 5 rounds** | **3.7%** | **74.1%** | **100%** |

Repeating and pairing are not enough, because when the machine stalls it delays every case in the round together. So, for a time
metric, the slowdown also has to repeat in all 5 rounds. If the change is harmless, that happens by chance 1 time in 32. The rule
came from that calculation, after two attempts of mine at tuning failed on new recordings.

If the machine is very busy, one flipped round out of 5 is enough to undo the proof. Go up to `voltas = 8`, which tolerates one.

With the machine idle, none of the three blocked the same code, and all of them caught the 20%. That is 81 attempts on the busy
machine and 27 on the idle one, taken from overlapping windows, so read the rates as orders of magnitude.

## Use it

You need [uv](https://docs.astral.sh/uv/) and git.

**1. Make the evaluation write one case per line.** `caso` is the case and `grupo` joins cases that fail together, such as the
questions about one document. The other fields are metrics, with any name you like. Here, `acerto` is accuracy.

```json
{"caso": "edital-12/prazo", "grupo": "edital-12", "acerto": 1, "ms": 41.7}
```

**2. Describe what to protect in `portao.toml`:**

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

With no time metric, delete `voltas`: one round is enough, and the evaluation runs twice instead of ten times.

**3. Run it before opening the pull request**, including what you haven't committed yet:

```bash
uvx --from git+https://github.com/NebulozLTDA/portao-qualidade@v1.0.0 portao rodar --base origin/main
```

**4. Or on every pull request:**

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

The job fails when the gate blocks. To prevent the merge, mark it as required in the branch rules.

Each published version stays as it is, and a fix ships under a new number: to get it, change the number. From one 1.x version
to another, `portao.toml`, the case format and the exit codes don't break. A change that breaks them ships as 2.0.0.

Already have the two case files? `portao comparar base.jsonl nova.jsonl`. It exits with 0 if it passes, 1 if it blocks and 2 if it
couldn't decide.

### `portao.toml` options

| Option | Default | What it does |
|---|---|---|
| `comando` | | The command that runs the evaluation. `{saida}` becomes the file to write. |
| `voltas` | 1 | Rounds: repeats the evaluation and uses each case's median. A time metric requires 5. |
| `na_duvida` | `"passa"` | When in doubt: what to do with a drop past the margin but without proof. The default lets it pass; `"bloqueia"` blocks it and is stricter. |
| `alfa` | 0.05 | Accepted risk of blocking a harmless change. |
| `avaliacao` | | Evaluation folders. Touching them raises a warning. |
| `ligar` | | Folders outside git, such as data and models, that the current version also needs. |
| `limite_min` | 60 | Maximum time for each evaluation, in minutes. |
| `margem` | 0.01 | Per metric: tolerated drop. |
| `melhor` | `"maior"` | Per metric: which direction is better. Higher by default; `"menor"` (lower) for cost and error. |
| `relativa` | `false` | Per metric: reads the margin as a proportion. 0.1 is 10%. |
| `tempo` | `false` | Per metric: it is a time and depends on the machine. Implies `"menor"` and `relativa`. |

## How it decides

1. Subtracts the two versions in each case and adds up by group.
2. Draws 20 thousand times which version would be the new one in each group. If the change didn't matter, it would make no
   difference. The share of draws with a drop equal to or larger than the one seen is the probability of it being chance.
3. With more than one metric, it corrects the math (Holm), because each one is one more chance to be wrong.
4. For a time metric, it also requires the slowdown to repeat in every round. The order alternates: base, new, new, base.
5. Blocks if the drop is past the margin **and** the probability of chance is below `alfa`.

The report also states the smallest drop the set can see. In the sabotages, drops above that number were caught 96% of the time,
and those below it, 39%.

### Ways to fool the gate

| Attempt | What happens |
|---|---|
| Removing the hard case from the evaluation | Blocks: the new version left a case without an answer. |
| Loosening the margin in the same change | The base's `portao.toml` is the one that counts. |
| Breaking the evaluation | Blocks and shows the error. |
| Changing the grader to give full marks | **Passes, with a warning.** Only a person can tell whether the change to the grader is fair. |

## Known limits

- **The action has only stopped deliberate regressions:** the example project, on every push to this repository, and a
  [test pull request in Auditor](https://github.com/NebulozLTDA/auditor-atendimento/pull/2). It hasn't caught an accidental one
  yet.
- **Cost was not measured.** It goes in like any metric with `melhor = "menor"`, but both projects run without a paid API.
- **A small set works no miracles.** With 30 groups, half of the drops of 2 to 5 points get through. The gate says so.
- **The sabotages are of rules and search, not of LLMs.** Changing a prompt changes many cases at once, in both directions,
  which is the hardest situation. Only 12 of the sabotages come close to that.
- **The measurement reuses the same cases.** Each round draws groups with replacement from a set of 84 to 204 groups.
- **An answer that changes on every run** calls for `voltas = 3` or more, and that multiplies the cost of the evaluation.
- **The gate executes the code of the change.** Use `pull_request`, never `pull_request_target`, and give the job no secrets.
- Several small drops, each within the margin, get through one by one. Compare with an old version from time to time.

## Evaluate the gate itself

```bash
uv run pytest
uv run python experimentos/medir.py
uv run python experimentos/latencia.py
```

The last two read `dados/`, which stays out of git. `experimentos/sabotar_auditor.py`, `sabotar_radar.py` and
`cronometrar_radar.py` generate those files inside the other projects. The measured numbers are in `experimentos/resultados/`.

## License

[MIT](LICENSE).
