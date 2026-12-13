#!/usr/bin/env python3
"""Figures 2, 3, S2 and S3 of the article, from the results of the complete set of experiments.

Usage: python3 -I analysis/article_figures.py --source WORK --out DIR
  WORK is the working folder of the README, with WORK/tables and WORK/analysis (see article_tables.py).
  The script writes Figure_2.pdf, Figure_3.pdf, Figure_S2.pdf and Figure_S3.pdf in DIR.
The text of the figures is set with LaTeX if it is installed. Figures 1 and S1 are diagrams and are not generated.
"""
import argparse
import importlib.util
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location('analyze', Path(__file__).resolve().parent / 'analyze.py')
an = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(an)
plt, _ = an._matplotlib()

BLUE, ORANGE = '#4A6893', '#B5651D'
CHECKPOINTS = [5, 10, 15, 20, 25, 50, 75, 100, 125, 150, 175, 200, 250, 500, 1000, 2500, 5000, 7500, 10000]


def save(fig, path):
    for ax in fig.axes:
        ax.spines[['top', 'right']].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, metadata={'CreationDate': None})
    plt.close(fig)
    print(path)


def figure_2(src, out):
    """Remaining budget of the focal agent (agent 1) in the core experiment; mean and approximate 95% interval."""
    t = pd.read_csv(src / 'analysis' / 'metricas' / 'trayectorias.csv')
    t = t[(t.bloque == 'b1') & (t.agent_id == 1)]
    fig, ax = plt.subplots(figsize=(5.6, 3.0))
    for c, label, color in (('full_affective', 'Full affective', '#B5562C'), ('rational_benchmark', 'Rational benchmark', '#3B5C95')):
        g = t[t.config == c].groupby('product_index').remaining_budget.agg(['mean', 'sem'])
        ax.fill_between(g.index, g['mean'] - 1.96 * g['sem'], g['mean'] + 1.96 * g['sem'], color=color, alpha=0.13, lw=0)
        ax.plot(g.index, g['mean'], color=color, lw=1.6, marker='o', ms=3.2, label=label)
    ax.set_xlabel('Product sequence')
    ax.set_ylabel('Remaining budget (USD)')
    ax.set_title('Core budget-depletion trajectory', fontsize=10)
    ax.yaxis.grid(True, color='0.92', lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc='upper right')
    save(fig, out / 'Figure_2.pdf')


def figure_3(src, out):
    """Affective agent minus its rational competitor: cumulative mean over the replications, in seed order."""
    d = pd.read_csv(src / 'analysis' / 'resultados' / 'convergencia_diferencias_por_replica.csv', index_col=0).sort_index()
    ns = [n for n in CHECKPOINTS if n <= len(d)] or [len(d)]
    fig, axs = plt.subplots(3, 1, figsize=(6.4, 4.5), sharex=True)
    for ax, (x, label, nd, dy) in zip(axs, (('early_award_concentration', r'$\Delta$ early awards', 3, 8), ('products_awarded', r'$\Delta$ products', 2, 8),
                                            ('late_stage_bidding_capacity', r'$\Delta$ late budget', 2, -8))):
        y = [d[x].values[:n].mean() for n in ns]
        ax.grid(True, which='major', color='0.88', lw=0.8)
        ax.grid(True, which='minor', axis='x', color='0.94', lw=0.5)
        ax.set_axisbelow(True)
        ax.axhline(y[-1], ls='--', color='0.45', lw=0.9, zorder=2)
        ax.plot(ns, y, color=BLUE, lw=1.6, marker='o', ms=3.6, zorder=3)
        ax.set_xscale('log')
        if ns[-1] > 100:
            ax.set_xlim(4.3, 1.3 * ns[-1])
        ax.set_ylabel(label)
        ax.margins(y=0.2)
        value = f'{y[-1]:.{nd}f}'.replace('-', '$-$')
        ax.annotate(f'({ns[-1]}, {value})', (ns[-1], y[-1]), xytext=(3, dy), textcoords='offset points', ha='right', va='bottom' if dy > 0 else 'top',
                    fontsize=8, zorder=4)
    axs[-1].set_xlabel('Cumulative replications (log scale)')
    fig.align_ylabels(axs)
    fig.suptitle('10,000-replication convergence diagnostics', fontsize=10, y=0.985)
    save(fig, out / 'Figure_3.pdf')


def figure_s2(src, out):
    """Final budget of each strategy: quartiles, range and mean."""
    ag = pd.read_csv(src / 'analysis' / 'metricas' / 'agentes.csv')
    b = ag[(ag.bloque == 'b3') & (ag.agent_id == 1)]
    strategies = [('Full affective', 'full_affective'), ('Threshold-jump', 'threshold_jump'), ('Conservative\nshading', 'shading'),
                  ('Random\ncontrolled', 'random'), ('Budget\npreservation', 'budget_preservation'), ('Fixed\nschedule', 'fixed_schedule')]
    fig, ax = plt.subplots(figsize=(5.8, 3.1))
    box = ax.boxplot([b[b.config == c].final_budget.values for _, c in strategies], widths=0.5, showfliers=False, whis=(0, 100), patch_artist=True, showmeans=True,
                     medianprops=dict(color='black', lw=1.2), meanprops=dict(marker='D', markerfacecolor='black', markeredgecolor='black', markersize=4),
                     boxprops=dict(facecolor='#C9D3E2', edgecolor=BLUE, lw=0.8), whiskerprops=dict(color='0.35', lw=0.8), capprops=dict(color='0.35', lw=0.8))
    ax.set_xticks(range(1, len(strategies) + 1), [label for label, _ in strategies])
    ax.set_ylabel('Final budget (USD)')
    ax.yaxis.grid(True, color='0.9', lw=0.6)
    ax.set_axisbelow(True)
    ax.legend([box['means'][0]], ['Mean'], frameon=False, loc='upper right')
    save(fig, out / 'Figure_S2.pdf')


def figure_s3(src, out):
    """Mean remaining budget by agent type with 100 products and 50 agents."""
    chunks = pd.read_csv(src / 'tables' / 'agente_producto.csv', usecols=['bloque', 'model_type', 'k', 'presupuesto_despues'], chunksize=500_000)
    g = pd.concat(c[c.bloque == 'b06_apendice'] for c in chunks).groupby(['model_type', 'k']).presupuesto_despues.mean()
    fig, ax = plt.subplots(figsize=(5.8, 3.3))
    for t, color, line in (('Affective', BLUE, '-'), ('Rational', ORANGE, '--')):
        ax.plot(g[t].index, g[t].values, line, color=color, lw=1.6, label=t)
    ax.set_xlabel('Product index')
    ax.set_ylabel('Mean remaining budget (USD)')
    ax.grid(True, color='0.92', lw=0.6)
    ax.legend(frameon=False)
    save(fig, out / 'Figure_S3.pdf')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--source', required=True, help='working folder that contains tables/ and analysis/')
    ap.add_argument('--out', required=True, help='output folder')
    a = ap.parse_args()
    src, out = Path(a.source), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for f in (figure_2, figure_3, figure_s2, figure_s3):
        f(src, out)


if __name__ == '__main__':
    main()
