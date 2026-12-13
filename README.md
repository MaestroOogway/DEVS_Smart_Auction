# DEVS Smart Auction

Simulation model, experiment scripts and analysis scripts of the article

> F. Vidal, D. Cabrera-Paniagua, R. Rubilar-Torrealba, A. Inostrosa-Psijas, C. Ruiz-Martin and G. Wainer,
> "A DEVS-Based Agent Simulation Framework for Affective Bidding in Sequential Electronic Auctions with Budget Constraints".

An auctioneer sells a sequence of products with an ascending clock to rational and affective agents with a limited
budget. The model is written in C++ with the DEVS simulator Cadmium.

## Contents

| Path | Contents |
|---|---|
| `atomics/`, `data_structures/`, `top_model/`, `makefile` | The model |
| `input_data/` | Catalogue of 100 products that the model reads |
| `experiments/run_experiments.py` | Builds the model, runs the experiments and collects their results |
| `experiments/configs/` | One file per experiment: configurations, seeds and parameters |
| `experiments/tests/` | Unit tests of the bidding heuristics and of the alternative closing rule |
| `analysis/analyze.py` | Metrics, statistical tests and bootstrap intervals from the simulation traces |
| `analysis/article_tables.py`, `analysis/article_figures.py` | Tables and figures of the article |
| `analysis/catalogue_moments.py` | Descriptive moments of the product catalogue |
| `dataset/ETL.ipynb` | How the product catalogue was built |

Simulation results are not included; the steps below generate them. Part of the messages, file names, column names and
comments are in Spanish.

## Requirements

- macOS or Linux, `make` and a C++17 compiler called `g++` (tested on macOS with Apple clang 21).
- [Cadmium v1](https://github.com/SimulationEverywhere/cadmium), commit `72a1134`, and
  [DESTimes](https://github.com/SimulationEverywhere/DESTimes), commit `9fb4f2f`. Only their headers are used.
- The headers of [Boost](https://www.boost.org) 1.87 or later (tested with 1.90).
- Python 3.13 with the packages of `requirements.txt`.
- Optional: LaTeX, for the text of the figures.

```
git clone https://github.com/SimulationEverywhere/cadmium  && git -C cadmium  checkout 72a1134
git clone https://github.com/SimulationEverywhere/DESTimes && git -C DESTimes checkout 9fb4f2f
pip install -r requirements.txt
```

## How to run

From the root of this repository. `WORK` is a new folder outside the repository; its path must have no spaces, and
neither must the path of Boost. Omit `--boost` if the Boost headers are already in the search path of the compiler.

```
WORK=$HOME/auction_work
BOOST=/path/to/boost            # the folder that contains boost/
RUN="python3 -I experiments/run_experiments.py"

$RUN prepare --work $WORK --cadmium /path/to/cadmium --destimes /path/to/DESTimes
$RUN test    --work $WORK --boost $BOOST --out $WORK
for b in experiments/configs/*.json; do
  $RUN build --work $WORK --boost $BOOST --config $b
  $RUN run   --work $WORK --boost $BOOST --config $b --out $WORK/results --full
done
$RUN collect --out $WORK/results --dest $WORK/tables
$RUN check   --tables $WORK/tables

python3 -I analysis/analyze.py all --strict --source $WORK/results --out $WORK/analysis
python3 -I analysis/article_tables.py  --source $WORK --out $WORK/article
python3 -I analysis/article_figures.py --source $WORK --out $WORK/article
python3 -I analysis/catalogue_moments.py --out $WORK/article/Table_S21.csv
```

The whole set takes about 75 minutes and leaves about 1 GB of results. For a short test, replace `--full` by `--reps 2`
and call `analyze.py` with `--mode test` and without `--strict`. `--help` lists the options of each script. The scripts
write nothing inside the repository.

| Configuration file | Experiment | Replications |
|---|---|---|
| `b01_nucleo_v1.json` | Core experiment: four specifications of the agent | 4 x 100 |
| `b01alt_cierre_alt_v1.json` | Core experiment with the alternative closing rule | 4 x 100 |
| `b02_sensibilidad_v1.json` | Sensitivity to the bounds and weights of the affective agent | 12 x 100 |
| `b03_heuristicas_v1.json` | Heuristic bidding strategies | 5 x 100 |
| `b03_control_v1.json` | Heuristic bidding strategies: fixed schedule | 100 |
| `b04_escala_v1.json` | 50 products and 10 agents | 500 |
| `b06_apendice_v1.json` | 100 products and 50 agents | 500 |
| `b08_convergencia_v1.json` | Convergence | 10,000 |

Each replication is identified by its seed (environment variable `SMART_SEED`), and the same seed always gives the same
traces. All the random streams are derived from it. `SMART_PRODUCT_COUNT` sets the number of products (10 by default).

## Tables and figures of the article

| Result | Script | Output in `$WORK/article` |
|---|---|---|
| Tables 5 to 8, S11 to S13, S15 to S19, S22 to S24 | `article_tables.py` | `Table_<number>.csv` and `.tex` |
| Comparison of the fixed schedule with the affective agent | `article_tables.py` | `fixed_schedule_test`, `fixed_schedule_weights` |
| Other numbers quoted in the text and in the notes | `article_tables.py` | `numbers_in_text` |
| Figures 2, 3, S2 and S3 | `article_figures.py` | `Figure_<number>.pdf` |
| Table S21 | `catalogue_moments.py` | `Table_S21.csv` |

Table S14 summarizes the case-study runs of the first version of this repository, which are in its history
under the tag `v1.0-original`. The remaining tables and Figures 1 and S1 have no computed values.

## Product catalogue

`input_data/initial_product_information_test.txt` was derived with `dataset/ETL.ipynb` from "Amazon Products Sales
Dataset 2023", by L. Parab, Kaggle, [`lokeshparab/amazon-products-dataset`](https://www.kaggle.com/datasets/lokeshparab/amazon-products-dataset),
version 2, under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Changes: 100 products were sampled,
the prices were multiplied by 0.012 and the names were normalized. The catalogue keeps the CC BY-NC 4.0 license.

## License

The code is under the MIT license (`LICENSE`), which does not cover the product catalogue. DESTimes, which is needed to
build the model, is under the GNU GPL v3.

## How to cite

See `CITATION.cff`.

`SHA256SUMS.txt` has the checksums of all the files: `shasum -a 256 -c SHA256SUMS.txt`.
