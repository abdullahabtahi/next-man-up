# Research

Small, repeatable checks behind claims the main evidence file does not cover. Each uses the product's own code, states its rule before the result, and has its output saved in `results/`.

| Script | Question | Answer |
|---|---|---|
| [`splits.py`](splits.py) | Do past games without the star tell you who picks up his minutes? | [No.](results/splits.txt) They promise 8.8 extra and deliver 3.9, over 1,383 cases |
| [`midnight.py`](midnight.py) | How much injury news is out by midnight? | [About a quarter.](results/midnight.txt) So every regular gets a sheet |
| [`habits.py`](habits.py) | Do teams settle a Questionable player at a predictable time? | [Yes.](results/habits.txt) Knowing the team cuts the error by 16% |

They read the seasons saved by `uv run python -m nextman freeze`. Then, from the repository root:

```bash
uv run python -m research.splits
```
