#!/usr/bin/env python3
"""Tables of the article and of its supplement, from the results of the complete set of experiments.

Usage: python3 -I analysis/article_tables.py --source WORK --out DIR
  WORK is the working folder of the README. It must contain
    WORK/tables     output of `run_experiments.py collect`
    WORK/analysis   output of `analyze.py all`
  The script writes in DIR, as .csv and .tex:
    Table_5 ... Table_8, Table_S11 ... S13, S15 ... S19, S22 ... S24
    fixed_schedule_test       equivalence test of the fixed schedule and the full affective agent
    fixed_schedule_weights    weights of the fixed schedule, from the core experiment
    numbers_in_text           other numbers quoted in the text and in the notes of the tables
"""
import argparse
import csv
import importlib.util
import json
import math
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
CONFIGS = HERE.parent / 'experiments' / 'configs'
_spec = importlib.util.spec_from_file_location('analyze', HERE / 'analyze.py')
an = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(an)            # definitions of the metrics, tests, bootstrap and number formats

CORE = [(c, d['etiqueta']) for c, d in an.SPECS_NUCLEO.items()]
STRATEGIES = [('full_affective', 'Full affective agent'), ('threshold_jump', 'Threshold-jump aggressive'),
              ('shading', 'Conservative bid shading'), ('random', 'Random controlled bidding'),
              ('budget_preservation', 'Rational budget preservation'), ('fixed_schedule', 'Fixed schedule')]
SCALE = [('b4', '50 products, 10 agents'), ('b6', '100 products, 50 agents')]


class Output:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def table(self, name, caption, header, rows):
        with open(self.folder / f'{name}.csv', 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f, lineterminator='\n')
            w.writerow(header)
            w.writerows(rows)
        tex = [f'% {caption}', '% requires the package booktabs', '\\begin{tabular}{l' + 'r' * (len(header) - 1) + '}', '\\toprule']
        tex += [' & '.join(an.esc(x) for x in header) + ' \\\\', '\\midrule']
        tex += [' & '.join(an.esc(x) for x in r) + ' \\\\' for r in rows]
        (self.folder / f'{name}.tex').write_text('\n'.join(tex + ['\\bottomrule', '\\end{tabular}']) + '\n', encoding='utf-8')
        print(f'{name}: {caption}')


def thousands(n):
    return f'{int(n):,}'


def mean_sd(x, nd):
    return f'{x.mean():.{nd}f} ({x.std(ddof=1):.{nd}f})'


def ceiling(p):
    """p rounded up to two significant figures."""
    e = math.floor(math.log10(p))
    return f'{math.ceil(p / 10 ** e * 10) / 10:.1f}e{e:+03d}'


def warn_if_incomplete(ag):
    missing = [f'{b}/{c}' for b, d in an.DISENO.items() for c in d['configs']
               if set(ag[(ag.bloque == b) & (ag.config == c)].semilla) != set(an._semillas_esperadas(b, c))]
    if missing:
        print(f'WARNING: incomplete set of experiments, so the values are not those of the article: {", ".join(missing)}', file=sys.stderr)


# ----------------------------------------------------------------------------- tables 5 to 8 and S15: core and heuristics
def core_tables(ag, o):
    focal = ag[(ag.bloque == 'b1') & (ag.agent_id == 1)]
    spec = {c: focal[focal.config == c].set_index('semilla').sort_index() for c, _ in CORE}

    def rows(cols):
        return [[label] + [an.fmt(float(spec[c][x].mean()), nd) for x, nd in cols] for c, label in CORE]
    o.table('Table_5', 'Core ablation experiment',
            ['Specification', 'Payoff index (scaled)', 'Products', 'CAR', 'Final budget', 'Reservation price', 'Bid events/product',
             'Early awards', 'Late budget'],
            rows([('utility', 3), ('products_awarded', 2), ('car', 3), ('final_budget', 2), ('reservation_price', 2), ('bid_frequency', 2),
                  ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2)]))
    t6 = rows([('car', 3), ('bid_frequency', 2), ('average_bid_increment', 2), ('reserve_price_volatility', 2), ('budget_depletion_rate', 2),
               ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2)])
    for r, (c, _) in zip(t6, CORE):
        r.append(f'{1e4 * spec[c].allocation_efficiency.mean():.2f}')
    o.table('Table_6', 'Behavioral diagnostics',
            ['Specification', 'CAR', 'Bid events/product', 'Avg. increment', 'RP volatility', 'Depletion rate', 'Early awards', 'Late budget',
             'Alloc. eff. (x 1e-4)'], t6)
    t7 = []
    for x, label in [('products_awarded', 'Products awarded'), ('reservation_price', 'Reservation price'), ('final_budget', 'Final budget'),
                     ('early_award_concentration', 'Early awards'), ('late_stage_bidding_capacity', 'Late budget')]:
        w = an.wilcoxon_bilateral((spec['full_affective'][x] - spec['rational_benchmark'][x]).dropna().values)
        t7.append([label, 'Full affective - rational', 'Wilcoxon signed-rank', an.fmt(w['W'], 2), an.fmt_p(w['p']), 'Mean paired diff.',
                   an.fmt(w['media'], 3)])
    from scipy.stats import friedmanchisquare
    y = pd.DataFrame({c: spec[c].products_awarded for c, _ in CORE}).dropna()
    fr = friedmanchisquare(*[y[c] for c, _ in CORE])
    t7.append(['Products awarded', 'All four specifications', 'Friedman', an.fmt(float(fr.statistic), 2), an.fmt_p(float(fr.pvalue)), 'Kendall W',
               an.fmt(float(fr.statistic) / (len(y) * (len(CORE) - 1)), 3)])
    o.table('Table_7', 'Paired run-level inference for the core ablation experiment',
            ['Outcome', 'Contrast', 'Test', 'Statistic', 'p-value', 'Effect summary', 'Value'], t7)

    s15 = []
    for c, label in CORE:
        r = [label]
        for x in ('utility', 'products_awarded', 'final_budget', 'reservation_price'):
            lo, hi = an.bootstrap_media(spec[c][x].values, f'b1|S15|{c}|{x}')[0.95]
            r.append(f'{an.fmt(float(spec[c][x].mean()), 3)} [{an.fmt(lo, 3)}, {an.fmt(hi, 3)}]')
        s15.append(r)
    o.table('Table_S15', f'Bootstrap confidence intervals of the core outcomes ({an.B_BOOT:,} resamples)',
            ['Specification', 'Payoff index (scaled)', 'Products', 'Final budget', 'Reservation price'], s15)
    y['interaction'] = y.full_affective - y.anxiety_only - y.frustration_only + y.rational_benchmark
    return y.interaction


def heuristic_tables(ag, margins, o):
    b = ag[(ag.bloque == 'b3') & (ag.agent_id == 1)]
    cols = [('products_awarded', 2), ('car', 3), ('final_budget', 2), ('reservation_price', 2), ('bid_participation_rate', 3),
            ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2)]
    o.table('Table_8', 'Comparison with non-affective heuristic bidding baselines',
            ['Strategy', 'Products', 'CAR', 'Final budget', 'Reservation price', 'Bid participation rate', 'Early awards', 'Late budget'],
            [[label] + [an.fmt(float(b[b.config == c][x].mean()), nd) for x, nd in cols] for c, label in STRATEGIES])

    # Full affective agent minus fixed schedule, paired by seed. Equivalent: the 90% interval lies inside +- margin, which
    # is half of the difference between the full affective and the rational agent in the core experiment.
    fa, fs = (b[b.config == c].set_index('semilla').sort_index() for c in ('full_affective', 'fixed_schedule'))
    cells = [(x, an.contraste_pareado((fa[x] - fs[x]).dropna().values, f'E1|full_affective|scheduled_weights|{x}', margins[x])) for x in an.METRICAS_K]
    holm = an.holm([w['p'] for _, w in cells])
    sig = [p < an.ALFA for p in holm]
    eq = [w['equivalente'] for _, w in cells]
    verdict = ('reproduced' if all(eq) else 'not reproduced' if any(s and not e for s, e in zip(sig, eq)) else 'inconclusive')
    rows = [[an.ETIQ[x], w['n'], an.fmt(w['media'], 4), *(f"[{an.fmt(w[k][0], 4)}, {an.fmt(w[k][1], 4)}]" for k in ('ic95', 'ic90')), an.fmt(w['margen'], 4),
             an.fmt(w['W'], 1), an.fmt_p(w['p']), an.fmt_p(p), 'yes' if w['equivalente'] else 'no'] for (x, w), p in zip(cells, holm)]
    o.table('fixed_schedule_test', f'Full affective agent minus fixed schedule (pattern {verdict} by the fixed schedule)',
            ['Outcome', 'n', 'Mean diff.', '95% CI', '90% CI', 'Margin', 'W', 'p', 'Holm p', 'Equivalent'], rows)
    return verdict


# ----------------------------------------------------------------------------- tables S11 to S13: verification and workload
def verification_tables(src, o):
    rl, pr, inv = (pd.read_csv(src / 'tables' / f'{t}.csv') for t in ('run_level', 'productos', 'invariantes'))
    core, over = [], []
    use = ['bloque', 'config', 'seed', 'agent_id', 'k', 'gano', 'precio_pagado', 'presupuesto_antes', 'precio_reserva', 'ansiedad_max', 'frustracion_despues']
    for c in pd.read_csv(src / 'tables' / 'agente_producto.csv', usecols=use, chunksize=500_000):
        core.append(c[(c.bloque == 'b01_nucleo') & (c.config == 'full_affective') & (c.agent_id == 1)])
        over.append(c[(c.gano == 1) & (c.precio_pagado > c.presupuesto_antes + 1e-9)])
    core, over = pd.concat(core), pd.concat(over)
    # purchases above the budget: explained if the price is within the rounding of the reservation price to three figures
    unit = 10.0 ** (np.ceil(np.log10(over.presupuesto_antes.abs())) - 3)
    explained = (over.precio_pagado <= over.precio_reserva + 1e-6) & (over.precio_reserva - over.presupuesto_antes <= 0.5 * unit + 1e-3)

    def failed(*checks):
        return sum(int(inv[c].sum()) for c in inv if c.endswith('_fallas') and c.split('_')[0] in checks)
    bad_blocks = 0
    for f in sorted(CONFIGS.glob('*.json')):
        cfg = json.loads(f.read_text(encoding='utf-8'))
        g = inv[inv.bloque == cfg['bloque']]
        bad_blocks += any(sorted(g[g.config == c['id']].seed) != list(range(c['semillas'][0], c['semillas'][1] + 1)) for c in cfg['configuraciones'])
    neg = rl[rl.final_budget < 0]
    o.table('Table_S11', 'Model verification checks', ['Check', 'Rows checked', 'Flags', 'Violations', 'Result'], [
        ['Budget conservation', thousands(len(rl)), len(neg), int((~explained).sum()),
         f'{len(neg)} agents end a run up to {max(0.0, -rl.final_budget.min()):.2f} USD below zero because reservation prices are rounded to three significant figures'],
        ['Budget reconstruction', thousands(len(rl)), 0, failed('I10'), 'initial budget minus payments equals final budget, within 0.01 USD'],
        ['Allocation consistency', f'{thousands(rl.product_count.sum())} product-agent contexts', 0, failed('I5', 'I6'),
         'at most one winner per product, who pays the last price that it accepted'],
        ['Event consistency', f'{thousands(len(pr))} product auctions', 0, failed('I1', 'I2', 'I3', 'I4', 'I7', 'I13', 'I14'),
         'rounds, clock prices, times and closing rule'],
        ['Seed traceability', f'{rl.bloque.nunique()} simulation blocks', 0, bad_blocks, 'seeds of each block equal to those of its configuration file']])

    n, ctx = rl.groupby('bloque').size(), rl.groupby('bloque').product_count.sum()
    for s in (n, ctx):
        s['heuristics'] = s.get('b03_heuristicas', 0) + s.get('b03_control', 0)
    v = lambda s, b: thousands(s.get(b, 0))
    o.table('Table_S12', 'Traceability of simulation-output blocks', ['Component', 'Rows', 'Configuration file'], [
        ['Core ablation', v(n, 'b01_nucleo'), 'b01_nucleo_v1.json'],
        ['Core budget trajectories', v(ctx, 'b01_nucleo'), 'b01_nucleo_v1.json'],
        ['Core ablation, alternative closing rule', v(n, 'b01alt_cierre_alt'), 'b01alt_cierre_alt_v1.json'],
        ['Local sensitivity', v(n, 'b02_sensibilidad'), 'b02_sensibilidad_v1.json'],
        ['Heuristic baselines', v(n, 'heuristics'), 'b03_heuristicas_v1.json, b03_control_v1.json'],
        ['50-product scale expansion', v(n, 'b04_escala'), 'b04_escala_v1.json'],
        ['Convergence benchmark', v(n, 'b08_convergencia'), 'b08_convergencia_v1.json'],
        ['100-product appendix extension', v(n, 'b06_apendice'), 'b06_apendice_v1.json']])
    blocks = [('Core ablation', 'b01_nucleo', 10, 2, '4x100'), ('Core ablation, alternative closing rule', 'b01alt_cierre_alt', 10, 2, '4x100'),
              ('Local sensitivity', 'b02_sensibilidad', 10, 2, '12x100'), ('Heuristic baselines', 'heuristics', 10, 2, '6x100'),
              ('Scale expansion', 'b04_escala', 50, 10, '500'), ('Convergence benchmark', 'b08_convergencia', 10, 2, '10,000'),
              ('Appendix scale extension', 'b06_apendice', 100, 50, '500')]
    o.table('Table_S13', 'Computational workload', ['Experiment', 'Products', 'Agents', 'Config./runs', 'Rows', 'Workload'],
            [[label, p, g, r, v(n, b), v(ctx, b)] for label, b, p, g, r in blocks] + [['Total', '', '', '', '', thousands(rl.product_count.sum())]])

    # weights of the fixed schedule: average of 1 + anxiety + frustration of the full affective agent at each position
    core = core.sort_values(['seed', 'k'])
    core['weight'] = 1 + (core.ansiedad_max.fillna(0) + core.frustracion_despues.fillna(0)).groupby(core.seed).shift(fill_value=0)
    w = core.groupby('k').weight.mean()
    used = json.loads((CONFIGS / 'b03_control_v1.json').read_text(encoding='utf-8'))['configuraciones'][0]['pesos_plan_fijo']
    o.table('fixed_schedule_weights', 'Weights of the fixed schedule', ['Position', 'Core experiment', 'Configuration file'],
            [[k, f'{w.get(k, math.nan):.4f}', f'{m:.4f}'] for k, m in enumerate(used, 1)])


# ----------------------------------------------------------------------------- tables S16 to S19 and S22 to S24
def sensitivity_tables(ag, o):
    b = ag[(ag.bloque == 'b2') & (ag.agent_id == 1)]                         # the affective agent
    m = b.groupby('config')[['utility_real', 'products_awarded', 'final_budget', 'reservation_price', 'early_award_concentration',
                             'late_stage_bidding_capacity']].mean()
    name = {'A_max': 'Phi_a,max', 'F_max': 'Phi_f,max'}
    level = {'low': 'Low', 'baseline': 'Baseline', 'high': 'High'}
    cfg = an.DISENO['b2']['configs']

    def span(par, x):
        y = m.loc[[c for c in cfg if cfg[c]['parametro'] == par], x]
        return f'{y.min():.2f}--{y.max():.2f}'

    def rows(pars, cols):
        return [[name.get(d['parametro'], d['parametro']), level[d['nivel']], f"{d['valor']:.2f}"] + [f'{m.loc[c, x]:.{nd}f}' for x, nd in cols]
                for c, d in cfg.items() if d['parametro'] in pars]
    o.table('Table_S16', 'Local sensitivity of the affective agent', ['Parameter', 'Tested values', 'Reservation-price range', 'Raw payoff range', 'Products range'],
            [[name[p], '5, 10, 15', span(p, 'reservation_price'), span(p, 'utility_real'), span(p, 'products_awarded')] for p in ('A_max', 'F_max')])
    o.table('Table_S23', 'Level-by-level local sensitivity for behavioral bounds',
            ['Parameter', 'Level', 'Value', 'Raw payoff', 'Products', 'Final budget', 'Reservation price', 'Early awards', 'Late budget'],
            rows(('A_max', 'F_max'), [('utility_real', 2), ('products_awarded', 2), ('final_budget', 2), ('reservation_price', 2),
                                      ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2)]))
    o.table('Table_S24', 'Level-by-level check of the payoff weights',
            ['Parameter', 'Level', 'Value', 'Raw payoff', 'Products', 'Final budget', 'Late budget'],
            rows(('w_a', 'w_f'), [('utility_real', 2), ('products_awarded', 2), ('final_budget', 2), ('late_stage_bidding_capacity', 2)]))
    return max(abs(m.products_awarded[f'{p}_{v}'] / m.products_awarded[f'{p}_10'] - 1) for p in name for v in (5, 15))


def scale_tables(ag, o):
    s17, s22 = [], []
    for b, label in SCALE:
        a = ag[ag.bloque == b]
        g = a.groupby('semilla')
        revenue, awards = g.money_spent.sum(), g.products_awarded.sum()
        affective = a[a.model_type == 'Affective'].groupby('semilla').products_awarded.sum()
        s17.append([label, mean_sd(revenue, 2), mean_sd(awards, 2), mean_sd(an.DISENO[b]['productos'] - awards, 2), mean_sd(affective / awards, 3),
                    mean_sd(revenue / awards, 2)])
        for t in ('Affective', 'Rational'):
            x = a[a.model_type == t]
            car = x.car.mean()
            s22.append([label, t, mean_sd(x.products_awarded, 2), f'{car:.4f}' if car < 0.001 else f'{car:.3f}', mean_sd(x.final_budget, 2),
                        mean_sd(x.money_spent, 2), mean_sd(x.bid_participation_rate, 2), mean_sd(x.late_stage_bidding_capacity, 2)])
    o.table('Table_S17', 'System-level outcomes of the scale experiments, mean (standard deviation) over replications',
            ['Scenario', 'Seller revenue', 'Awarded products', 'Unsold products', 'Affective award share', 'Avg. winning payment'], s17)
    o.table('Table_S22', 'Scale experiments by agent type, mean (standard deviation) over agents and replications',
            ['Scenario', 'Agent type', 'Products', 'CAR', 'Final budget', 'Spent', 'Bid part. rate', 'Late budget'], s22)


def convergence_table(src, o):
    d = pd.read_csv(src / 'analysis' / 'resultados' / 'convergencia_diferencias_por_replica.csv', index_col=0).sort_index()
    cols = ['products_awarded', 'early_award_concentration', 'final_budget', 'reservation_price', 'late_stage_bidding_capacity']
    o.table('Table_S18', 'Convergence benchmark: affective agent minus its rational competitor',
            ['Replications', 'D products', 'D early awards', 'D final budget', 'D reservation price', 'D late budget'],
            [[n] + [f'{d[x].iloc[:n].mean():.4f}' for x in cols] for n in an.CHECKPOINTS_TABLA if n <= len(d)])
    return d


def closing_table(pr, o):
    kinds = ['vendido_sin_subir', 'vendido_tras_subir', 'sin_venta_inicial', 'sin_venta_simultanea']
    groups = [(label, pr[(pr.bloque == 'b1') & (pr.config == c)]) for c, label in CORE] + [(label, pr[pr.bloque == b]) for b, label in SCALE]
    o.table('Table_S19', 'How product auctions close (% of product auctions)',
            ['Experiment', 'Product auctions', 'Sold at the starting price', 'Sold after a price increase', 'Nobody accepts the starting price',
             'All agents leave simultaneously'],
            [[label, thousands(len(g))] + [f'{100 * (g.tipo_cierre == k).mean():.1f}' for k in kinds] for label, g in groups])


# ----------------------------------------------------------------------------- numbers quoted in the text and in the notes
def text_numbers(pr, d, k, interaction, largest, verdict, o):
    rows = []
    for x, label in (('early_award_concentration', 'early awards'), ('products_awarded', 'products awarded'), ('late_stage_bidding_capacity', 'late budget')):
        y = d[x].values[:an.N_K6]
        lo, hi = an.bootstrap_media(y, f'K6|{x}')[0.95]
        rows.append(['Convergence', f'half-width of the 95% interval with 500 replications, {label} (% of the mean difference)', f'{50 * (hi - lo) / abs(y.mean()):.1f}'])
    rows.append(['Sensitivity', 'largest change of the average award count of the affective agent (%)', f'{100 * largest:.1f}'])
    for b, label in SCALE:
        g = pr[pr.bloque == b]
        rows.append(['Scale', f'unsold products per replication, {label}', f'{(g.winner_id == 0).sum() / g.semilla.nunique():.1f}'])
        unsold = g[g.winner_id == 0].tipo_cierre
        rows.append(['Scale', f'unsold products in which all agents leave simultaneously, {label} (%)', f"{100 * (unsold == 'sin_venta_simultanea').mean():.1f}"])
    lo, hi = an.bootstrap_media(interaction.values, 'interaction|products_awarded')[0.95]
    rows.append(['Ablation', 'interaction of anxiety and frustration in products awarded, mean [95% CI]', f'{interaction.mean():.3f} [{lo:.2f}, {hi:.2f}]'])
    rows.append(['Heuristics', 'pattern of the full affective agent under the fixed schedule', verdict])
    if 'K1a' in k:
        rows.append(['Table S16', 'largest Holm-adjusted p of the 18 tests (rounded up)', ceiling(max(c['p_holm'] for c in k['K1a']['celdas']))])
    if 'K1b' in k:
        changed = [f"{c['config']}: {an.ETIQ[c['metrica']].lower()}" for c in k['K1b']['celdas'] if c['p_holm'] < an.ALFA]
        rows.append(['Table S16', 'changes with respect to the baseline that are significant', '; '.join(changed)])
        rows.append(['Table S16', 'changes with respect to the baseline that are within half of the core effect',
                     f"{sum(c['equivalente'] for c in k['K1b']['celdas'])} of {len(k['K1b']['celdas'])}"])
    if 'K7' in k:
        c = k['K7']['contrastes']
        for x, nd in (('products_awarded', 2), ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2)):
            rows.append(['Table S19', f'alternative closing rule, full affective minus rational, {an.ETIQ[x].lower()}', f"{c[x]['media']:.{nd}f}"])
        rows.append(['Table S19', 'alternative closing rule, largest p of the three tests (rounded up)', ceiling(max(w['p'] for w in c.values()))])
    o.table('numbers_in_text', 'Numbers quoted in the text and in the notes', ['Where', 'Quantity', 'Value'], rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--source', required=True, help='working folder that contains tables/ and analysis/')
    ap.add_argument('--out', required=True, help='output folder')
    a = ap.parse_args()
    src, o = Path(a.source), Output(a.out)
    ag, pr = (pd.read_csv(src / 'analysis' / 'metricas' / f) for f in ('agentes.csv', 'productos.csv'))
    k = json.loads((src / 'analysis' / 'criterios_K.json').read_text(encoding='utf-8'))
    margins = json.loads((HERE / 'equivalence_margins.json').read_text(encoding='utf-8'))['margins']
    warn_if_incomplete(ag)
    interaction = core_tables(ag, o)
    verdict = heuristic_tables(ag, margins, o)
    verification_tables(src, o)
    largest = sensitivity_tables(ag, o)
    scale_tables(ag, o)
    d = convergence_table(src, o)
    closing_table(pr, o)
    text_numbers(pr, d, k, interaction, largest, verdict, o)


if __name__ == '__main__':
    main()
