#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Analysis of the simulation experiments: metrics, tables, figures and decision criteria.

It reads the DEVS traces (states/ and messages/) and computes every metric from them; it does not use the metrics
tables written by experiments/run_experiments.py.

Usage: python3 -I analysis/analyze.py <subcommand> ...
  metrics   --source PATH [PATH ...] --out DIR
            PATH is the --out folder of `run_experiments.py run`, or any folder or .tar archive with states/ and
            messages/ subfolders. Writes in DIR: agentes.csv (one row per agent and replication), productos.csv (one
            row per product and replication), trayectorias.csv, unidades.json and controles_metricas.json.
  replica   --states F --messages F --block B --config C --seed S --out DIR
            Processes a single replication. Writes DIR/replicas/*.csv; `metrics` reads them if DIR is a --source.
  tables    --metrics DIR --out DIR
            Writes DIR/tablas/*.tex, DIR/figuras/*.pdf, DIR/macros.tex, DIR/criterios_K.json, DIR/resultados/*.csv.
  all       metrics + tables.

--mode test is for short runs with a few replications per block: every table and figure is labelled "TEST RUN" and
the results must not be interpreted.
--strict ends with exit code 3, without tables, if there are read errors, damaged batches, or missing or repeated
seeds with respect to the full design.

The seeds, replications and bootstrap settings are constants defined below. K1-K7 are the decision criteria of the
analysis; their results are in criterios_K.json.
File names, column names and most inner comments are in Spanish.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tarfile
import tempfile
import zlib
from pathlib import Path

sys.dont_write_bytecode = True

# ----------------------------------------------------------------------------- constants
SEMILLA_BOOT = 20261209          # base seed of the bootstrap
B_BOOT = 10000                   # remuestreos bootstrap (percentil)
ALFA = 0.05                      # nivel de todas las pruebas (bilaterales)
UMBRAL_PRECISION_K6 = 0.25       # semiancho relativo máximo del IC 95 % con n = 500 (K6)
N_K6 = 500
FRACCION_MARGEN = 0.5            # δ_m = 0,5·|Δ_m del núcleo| (margen de equivalencia)
CHECKPOINTS_TABLA = [25, 50, 100, 250, 500, 1000, 2500, 5000, 7500, 10000]
CHECKPOINTS_FIGURA = [5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100, 125, 150, 175, 200, 250, 300,
                      400, 500, 750, 1000, 1500, 2000, 2500, 3000, 4000, 5000, 6000, 7000, 7500, 8000,
                      9000, 10000]

# Experimental design: blocks, configurations and seeds.
def _rango(a, b):
    return list(range(a, b + 1))

SPECS_NUCLEO = {
    'rational_benchmark': dict(a=0, r=2, etiqueta='Resource-preserving rational'),
    'anxiety_only': dict(a=1, r=1, etiqueta='Anxiety-only affective'),
    'frustration_only': dict(a=1, r=1, etiqueta='Frustration-only affective'),
    'full_affective': dict(a=1, r=1, etiqueta='Full affective'),
}
def _sens():
    out = {}
    for par, semillas, niveles in [('A_max', _rango(1, 100), [(5, 'low'), (10, 'baseline'), (15, 'high')]),
                                   ('F_max', _rango(1001, 1100), [(5, 'low'), (10, 'baseline'), (15, 'high')]),
                                   ('w_a', _rango(2001, 2100), [(0.2, 'low'), (0.4, 'baseline'), (0.6, 'high')]),
                                   ('w_f', _rango(3001, 3100), [(0.2, 'low'), (0.4, 'baseline'), (0.6, 'high')])]:
        for v, nivel in niveles:
            nombre = f'{par}_{v:g}'
            out[nombre] = dict(a=1, r=1, parametro=par, valor=v, nivel=nivel, semillas=semillas,
                               etiqueta=f'{par} = {v:g}')
    return out

DISENO = {
    'b1': dict(nombre='core design', productos=10, semillas=_rango(1, 100), configs=SPECS_NUCLEO),
    'b1alt': dict(nombre='core design, alternative closing rule', productos=10, semillas=_rango(1, 100), configs=SPECS_NUCLEO),
    'b2': dict(nombre='sensitivity', productos=10, semillas=None, configs=_sens()),
    'b3': dict(nombre='heuristic baselines', productos=10, semillas=_rango(9001, 9100), configs={
        'full_affective': dict(etiqueta='Full affective agent'),
        'threshold_jump': dict(etiqueta='Threshold-jump aggressive'),
        'budget_preservation': dict(etiqueta='Rational budget preservation'),
        'shading': dict(etiqueta='Conservative bid shading'),
        'random': dict(etiqueta='Random controlled bidding'),
        'fixed_schedule': dict(etiqueta='Fixed schedule')}),
    'b4': dict(nombre='50 products, 10 agents', productos=50, semillas=_rango(42001, 42500),
               configs={'scale_50x10': dict(a=5, r=5, etiqueta='50 products, 10 agents')}),
    'b8': dict(nombre='convergence', productos=10, semillas=_rango(515001, 525000),
               configs={'convergence_10x2': dict(a=1, r=1, etiqueta='10 products, 2 agents')}),
    'b6': dict(nombre='100 products, 50 agents', productos=100, semillas=_rango(76001, 76500),
               configs={'scale_100x50': dict(a=25, r=25, etiqueta='100 products, 50 agents')}),
}

# Alias aceptados para nombres de bloque y configuración que traigan las carpetas o metadata.json.
ALIAS_BLOQUE = {
    'b1': 'b1', '1': 'b1', 'nucleo': 'b1', 'núcleo': 'b1', 'core': 'b1', 'block_01': 'b1', 'bloque1': 'b1', 'bloque_1': 'b1',
    'b1alt': 'b1alt', '1alt': 'b1alt', 'b1-alt': 'b1alt', 'b1_alt': 'b1alt', '1-alt': 'b1alt', 'cierre_alt': 'b1alt', 'cierre_alternativo': 'b1alt',
    'b2': 'b2', '2': 'b2', 'sensibilidad': 'b2', 'sensitivity': 'b2', 'block_02': 'b2', 'bloque2': 'b2', 'bloque_2': 'b2',
    'b3': 'b3', '3': 'b3', 'heuristicas': 'b3', 'heurísticas': 'b3', 'heuristic': 'b3', 'block_03': 'b3', 'bloque3': 'b3', 'bloque_3': 'b3',
    'b4': 'b4', '4': 'b4', 'escala': 'b4', 'scale': 'b4', 'block_04': 'b4', 'bloque4': 'b4', 'bloque_4': 'b4',
    'b8': 'b8', '8': 'b8', 'convergencia': 'b8', 'convergence': 'b8', 'block_08': 'b8', 'bloque8': 'b8', 'bloque_8': 'b8', 'b5': 'b8',
    'b6': 'b6', '6': 'b6', 'apendice': 'b6', 'apéndice': 'b6', 'appendix': 'b6', 'block_06': 'b6', 'bloque6': 'b6', 'bloque_6': 'b6',
}
ALIAS_CONFIG = {
    'fixed_aggressive': 'threshold_jump', 'threshold_jump_aggressive': 'threshold_jump', 'tj': 'threshold_jump',
    'rational_preservation': 'budget_preservation', 'bp': 'budget_preservation',
    'conservative_shading': 'shading', 'random_controlled': 'random', 'scheduled_weights': 'fixed_schedule',
    'large_scale_mixed': 'scale_50x10', 'appendix_scale_mixed': 'scale_100x50',
    'scale_50p_10a': 'scale_50x10', 'appendix_scale_100p_50a': 'scale_100x50', 'convergence_full_affective': 'convergence_10x2',
    'a_max_low': 'A_max_5', 'a_max_baseline': 'A_max_10', 'a_max_high': 'A_max_15',
    'f_max_low': 'F_max_5', 'f_max_baseline': 'F_max_10', 'f_max_high': 'F_max_15',
    'w_a_low': 'w_a_0.2', 'w_a_baseline': 'w_a_0.4', 'w_a_high': 'w_a_0.6',
    'w_f_low': 'w_f_0.2', 'w_f_baseline': 'w_f_0.4', 'w_f_high': 'w_f_0.6',
}

# Métricas por agente. Las de "conducta" son las que deben coincidir entre niveles de w_a y de w_f (K2).
METRICAS_CONDUCTA = ['initial_budget', 'final_budget', 'money_spent', 'products_awarded', 'car', 'bid_frequency',
                     'bid_participation_rate', 'responses', 'accepts', 'average_bid_price', 'average_bid_increment',
                     'reserve_price_mean', 'reserve_price_volatility', 'early_award_concentration',
                     'early_awards_count', 'late_stage_bidding_capacity', 'budget_depletion_rate']
METRICAS_INDICE = ['utility', 'utility_real', 'allocation_efficiency', 'allocation_efficiency_real']
METRICAS_K = ['products_awarded', 'early_award_concentration', 'late_stage_bidding_capacity']
SIGNO_ESPERADO = {'products_awarded': 1, 'early_award_concentration': 1, 'late_stage_bidding_capacity': -1}
ETIQ = {'products_awarded': 'Products', 'car': 'CAR', 'final_budget': 'Final budget', 'money_spent': 'Spent',
        'reservation_price': 'Reservation price', 'reserve_price_mean': 'Reservation price',
        'bid_frequency': 'Bid events/product', 'bid_participation_rate': 'Bid participation rate',
        'early_award_concentration': 'Early awards', 'late_stage_bidding_capacity': 'Late budget',
        'utility': 'Payoff index (scaled)', 'utility_real': 'Payoff index (raw)',
        'average_bid_increment': 'Avg. increment', 'reserve_price_volatility': 'RP volatility',
        'budget_depletion_rate': 'Depletion rate', 'allocation_efficiency': 'Alloc. eff. (scaled)',
        'allocation_efficiency_real': 'Alloc. eff. (raw)'}
ETIQ_T6 = {'products_awarded': 'Products awarded'}
TIPOS_CIERRE = ['vendido_sin_subir', 'vendido_tras_subir', 'vendido_sorteo', 'sin_venta_inicial', 'sin_venta_simultanea']
ETIQ_CIERRE = {'vendido_sin_subir': 'Sold at the starting price', 'vendido_tras_subir': 'Sold after a price increase',
               'vendido_sorteo': 'Awarded by lottery after a simultaneous exit',
               'sin_venta_inicial': 'Unsold: nobody accepts the starting price',
               'sin_venta_simultanea': 'Unsold: simultaneous exit after an increase'}


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


# ============================================================================ 1. lectura de trazas
RE_TIEMPO = re.compile(r'^\d\d+:\d\d:\d\d:\d\d\d\s*$')
RE_BID = re.compile(r'ClientID:\s*(\d+)\s+ProductID:\s*(\d+)\s+Price Proposal:\s*([-+\deE\.]+)\s+Decision:\s*(\d+)')
RE_FINAL = re.compile(r'ProductID:\s*(\d+)\s+WinnerID:\s*(\d+)\s+Best Price:\s*([-+\deE\.]+)\s+'
                      r'Initial Price:\s*([-+\deE\.]+)\s+N.{0,4}Round:\s*(\d+)')
RE_RONDA = re.compile(r'out_roundResult:\s*\{\s*ProductID:\s*(\d+)\s+Best Price:\s*([-+\deE\.]+)\s+N.{0,4}Round:\s*(\d+)')
RE_ESTADO = re.compile(r'^State for model (.+?)_(\d+) is\s+(IdAgent:.*)$')
RE_RESERVA = re.compile(r'\[\s*ID Product N\D*?(\d+)\s*:\s*([-+\deE\.]+)\s*\]')


def _campos_estado(resto):
    """'IdAgent: 1 | Wait Next Product: false | TotalBudget: … | ReservePrice …' -> dict."""
    out = {}
    for pieza in resto.split(' | '):
        k, sep, v = pieza.partition(':')
        if sep:
            out[k.strip()] = v.strip()
    return out


def _clave_utilidad(campos):
    """Devuelve (clave del índice escalado, clave del índice sin escalar o None)."""
    esc = real = None
    for k in campos:
        kl = k.lower()
        if 'util' in kl:
            if 'real' in kl or 'raw' in kl or 'unscaled' in kl:
                real = k
            elif esc is None:
                esc = k
    return esc, real


def leer_estados(ruta):
    """Una pasada por el archivo de estados. Por agente guarda el primer estado y el primer estado de cada N
    (N = número de subastas de producto cerradas)."""
    agentes = {}
    with open(ruta, encoding='utf-8', errors='replace') as fh:
        for linea in fh:
            if not linea.startswith('State for model ') or 'IdAgent:' not in linea:
                continue
            i = linea.find('| N: ')
            j = linea.find(' ', i + 5)
            n_txt = linea[i + 5:j].strip() if i >= 0 else ''
            # salida rápida: agente ya visto y N sin cambio
            m_nombre = linea[16:linea.find(' is ')]
            ag = agentes.get(m_nombre)
            if ag is not None and n_txt == ag['ultimo_n_txt']:
                continue
            m = RE_ESTADO.match(linea.rstrip('\n'))
            if not m:
                continue
            tipo, _, resto = m.groups()
            c = _campos_estado(resto)
            k_esc, k_real = _clave_utilidad(c)
            n = int(c['N'])
            compras = [int(x) for x in c.get('Purchased', '[]').strip('[] ').split(',') if x.strip() != '']
            mr = RE_RESERVA.search(c.get('ReservePrice for Current Product', ''))
            fila = dict(budget=float(c['TotalBudget']), utility=float(c[k_esc]) if k_esc else math.nan,
                        utility_real=float(c[k_real]) if k_real else math.nan, n=n, compras=compras,
                        reserva_producto=int(mr.group(1)) if mr else None,
                        reserva=float(mr.group(2)) if mr else math.nan)
            if ag is None:
                ag = agentes[m_nombre] = dict(modelo=tipo, agent_id=int(c['IdAgent']), inicial=fila, por_n={},
                                              ultimo_n_txt=n_txt, tiene_real=k_real is not None)
            ag['ultimo_n_txt'] = n_txt
            if n > 0 and n not in ag['por_n']:
                ag['por_n'][n] = fila
    return agentes


def leer_mensajes(ruta):
    """Pujas, rondas y resultados finales. Devuelve (por_agente, productos)."""
    por_agente = {}
    productos = []               # en orden de cierre (= orden de subasta)
    ventana = {}                 # producto -> [tiempo, aceptaciones, respuestas, n_ventanas]
    subidas = {}                 # producto -> número de out_roundResult
    t = None
    with open(ruta, encoding='utf-8', errors='replace') as fh:
        for linea in fh:
            if RE_TIEMPO.match(linea):
                t = linea.strip()
                continue
            if 'out_bid' in linea:
                for m in RE_BID.finditer(linea):
                    g, p, precio, dec = int(m.group(1)), int(m.group(2)), float(m.group(3)), int(m.group(4))
                    a = por_agente.setdefault(g, dict(respuestas=0, aceptaciones=0, precios=[], incrementos=[], ultimo={}))
                    if p <= 0:
                        continue
                    a['respuestas'] += 1
                    w = ventana.get(p)
                    if w is None or w[0] != t:
                        w = ventana[p] = [t, 0, 0, (w[3] + 1) if w else 1]
                    w[2] += 1
                    if dec == 1:
                        a['aceptaciones'] += 1
                        a['precios'].append(precio)
                        w[1] += 1
                        prev = a['ultimo'].get(p)
                        if prev is not None and precio - prev > 0:
                            a['incrementos'].append(precio - prev)
                        a['ultimo'][p] = precio
            if 'out_roundResult: {' in linea:
                m = RE_RONDA.search(linea)
                if m:
                    subidas[int(m.group(1))] = subidas.get(int(m.group(1)), 0) + 1
            if 'WinnerID' in linea:
                m = RE_FINAL.search(linea)
                if m:
                    p = int(m.group(1))
                    w = ventana.get(p, [None, 0, 0, 0])
                    productos.append(dict(product_id=p, winner_id=int(m.group(2)), final_price=float(m.group(3)),
                                          initial_price=float(m.group(4)), rounds=int(m.group(5)),
                                          accepts_last_window=w[1], responses_last_window=w[2], windows=w[3],
                                          rises=subidas.get(p, 0)))
    return por_agente, productos


def clasificar_cierre(pr):
    """Tipo de cierre de una subasta de producto. Se decide con la última ventana de respuestas,
    no con el precio, para que la regla alternativa de cierre (sorteo) quede identificada."""
    if pr['winner_id'] == 0:
        return 'sin_venta_inicial' if pr['rounds'] <= 1 else 'sin_venta_simultanea'
    if pr['accepts_last_window'] == 0:
        return 'vendido_sorteo'
    return 'vendido_sin_subir' if pr['rounds'] <= 1 else 'vendido_tras_subir'


def _media_pd(vals):
    import pandas as pd
    s = pd.Series(vals, dtype=float)
    return float(s.mean()) if s.notna().any() else math.nan


def _sd_pd(vals):
    import pandas as pd
    s = pd.Series(vals, dtype=float)
    return float(s.std(ddof=1)) if s.notna().sum() > 1 else 0.0


def metricas_replica(ruta_estados, ruta_mensajes, bloque, config, semilla, n_productos=None):
    """Métricas de una réplica. Devuelve (filas_agentes, filas_productos, filas_trayectoria, controles)."""
    agentes = leer_estados(ruta_estados)
    msj, productos = leer_mensajes(ruta_mensajes)
    n = len(productos)
    controles = {'productos_en_traza': n}
    if n_productos is not None and n != n_productos:
        controles['n_productos_distinto_al_diseno'] = [n, n_productos]
    n_dis = n_productos if n_productos is not None else n
    half = max(1, n_dis // 2)                    # ⌊n/2⌋
    m_tarde = max(1, math.ceil(0.8 * n_dis))     # ⌈0,8 n⌉
    ganadores = [pr['winner_id'] for pr in productos]
    filas, tray = [], []
    n_agentes = len(agentes)
    for nombre, ag in sorted(agentes.items(), key=lambda kv: kv[1]['agent_id']):
        g = ag['agent_id']
        comp = ag['por_n']
        ini = ag['inicial']
        ult = comp[max(comp)] if comp else ini
        compras = ult['compras']
        premios = sum(compras)
        gasto = ini['budget'] - ult['budget']
        early = sum(compras[:half]) / premios if premios > 0 else 0.0
        ks = sorted(k for k in comp if k >= m_tarde)
        late = comp[ks[0]]['budget'] if ks else ult['budget']
        m = msj.get(g, dict(respuestas=0, aceptaciones=0, precios=[], incrementos=[]))
        reservas = [comp[k]['reserva'] for k in sorted(comp)]
        x_traza = [1 if w == g else 0 for w in ganadores]
        fila = dict(bloque=bloque, config=config, semilla=semilla, agent_id=g, model_type=ag['modelo'].capitalize(),
                    product_count=n_dis, agent_count=n_agentes,
                    initial_budget=ini['budget'], final_budget=ult['budget'], money_spent=gasto,
                    utility=ult['utility'], utility_real=ult['utility_real'],
                    products_awarded=premios, car=premios / n_dis,
                    bid_frequency=m['aceptaciones'] / n_dis,
                    bid_participation_rate=(m['aceptaciones'] / m['respuestas']) if m['respuestas'] else math.nan,
                    responses=m['respuestas'], accepts=m['aceptaciones'],
                    average_bid_price=_media_pd(m['precios']) if m['precios'] else 0.0,
                    average_bid_increment=_media_pd(m['incrementos']) if m['incrementos'] else 0.0,
                    reserve_price_mean=_media_pd(reservas) if comp else math.nan,
                    reserve_price_volatility=_sd_pd(reservas),
                    early_award_concentration=early, early_awards_count=sum(compras[:half]),
                    late_stage_bidding_capacity=late,
                    allocation_efficiency=(ult['utility'] / gasto) if gasto > 0 else 0.0,
                    allocation_efficiency_real=(ult['utility_real'] / gasto) if gasto > 0 else 0.0,
                    budget_depletion_rate=gasto / n_dis,
                    pagado_segun_mensajes=sum(pr['final_price'] for pr in productos if pr['winner_id'] == g),
                    premios_coinciden_mensajes=int(x_traza == compras),
                    n_estados_por_n=len(comp))
        fila['reservation_price'] = fila['reserve_price_mean']
        filas.append(fila)
        for k in sorted(comp):
            tray.append(dict(bloque=bloque, config=config, semilla=semilla, agent_id=g, model_type=fila['model_type'],
                             product_index=k, remaining_budget=comp[k]['budget'],
                             products_awarded_so_far=sum(comp[k]['compras']), reserve_price=comp[k]['reserva']))
    prods = []
    for i, pr in enumerate(productos, 1):
        subio_precio = pr['final_price'] > pr['initial_price'] * (1 + 1e-9)
        prods.append(dict(bloque=bloque, config=config, semilla=semilla, orden=i, **pr,
                          tipo_cierre=clasificar_cierre(pr), subio_por_precio=int(subio_precio)))
    controles['tiene_utility_real'] = all(a['tiene_real'] for a in agentes.values()) if agentes else False
    return filas, prods, tray, controles


# ============================================================================ 2. descubrimiento de unidades
def _norm_bloque(x):
    if x is None:
        return None
    s = str(x).strip().lower()
    if s in ALIAS_BLOQUE:
        return ALIAS_BLOQUE[s]
    m = re.match(r'^b0*(\d+)(alt)?(_|$)', s)          # nombres de experiments/configs: b01_nucleo, b01alt_cierre_alt, b02_sensibilidad…
    if m:
        return ALIAS_BLOQUE.get(f'b{int(m.group(1))}{m.group(2) or ""}')
    return None


def _norm_config(x):
    if x is None:
        return None
    s = str(x).strip()
    s2 = ALIAS_CONFIG.get(s.lower(), s)
    return s2


def _config_valida(bloque, config):
    return bloque in DISENO and config in DISENO[bloque]['configs']


def _semillas_esperadas(bloque, config):
    d = DISENO[bloque]
    return d['configs'][config].get('semillas') or d['semillas']


def descubrir_unidades(raiz, mapa, bloque_def):
    """Carpetas con states/ y messages/ bajo `raiz`. Asigna bloque y configuración por, en orden:
    el mapa (--mapa), metadata.json (claves block/bloque y config/spec/tag/binary) o los nombres de carpeta."""
    unidades = []
    for d in [Path(raiz)] + sorted(p for p in Path(raiz).rglob('*') if p.is_dir()):
        if not ((d / 'states').is_dir() and (d / 'messages').is_dir()):
            continue
        meta = {}
        if (d / 'metadata.json').exists():
            try:
                meta = json.loads((d / 'metadata.json').read_text())
            except Exception:
                meta = {}
        rel = str(d.relative_to(raiz)) if d != Path(raiz) else d.name
        bloque = config = None
        for patron, destino in (mapa or {}).items():
            if re.fullmatch(patron, rel) or re.fullmatch(patron, d.name):
                bloque, config = destino['bloque'], destino['config']
                break
        if bloque is None:
            bloque = _norm_bloque(meta.get('bloque') or meta.get('block'))
            config = _norm_config(meta.get('config') or meta.get('spec') or meta.get('tag') or meta.get('binary'))
            if bloque is None:
                bloque = _norm_bloque(d.parent.name) or _norm_bloque(bloque_def)
            if not _config_valida(bloque, config or ''):
                config = _norm_config(d.name)
        unidades.append(dict(ruta=d, rel=rel, bloque=bloque, config=config, meta=meta))
    return unidades


def _sufijo(p):
    m = re.search(r'_(\d+)\.csv$', p.name)
    return int(m.group(1)) if m else None


def pares_replica(unidad):
    """[(sufijo, ruta_estados, ruta_mensajes)] y el mapeo sufijo -> semilla."""
    d = unidad['ruta']
    est = {_sufijo(p): p for p in (d / 'states').glob('ABP_output_state_*.csv')}
    msj = {_sufijo(p): p for p in (d / 'messages').glob('ABP_output_messages_*.csv')}
    claves = sorted(k for k in est if k is not None and k in msj)
    esperadas = _semillas_esperadas(unidad['bloque'], unidad['config'])
    if all(k in set(esperadas) for k in claves):
        mapeo = 'semilla'
        semillas = {k: k for k in claves}
    elif all(1 <= k <= len(esperadas) for k in claves):
        mapeo = 'posicion'
        semillas = {k: esperadas[k - 1] for k in claves}
    else:
        raise SystemExit(f"[{unidad['rel']}] the file suffixes {claves[:5]} are neither seeds of the design "
                         f"({esperadas[0]}-{esperadas[-1]}) nor positions 1..{len(esperadas)}")
    sin_par = sorted(set(est) ^ set(msj))
    return [(k, est[k], msj[k]) for k in claves], semillas, mapeo, sin_par


def _extraer(archivo, tmp):
    dst = Path(tempfile.mkdtemp(prefix='traces_', dir=tmp))
    with tarfile.open(archivo, 'r:*') as tf:
        try:
            tf.extractall(dst, filter='data')
        except TypeError:  # Python < 3.12
            tf.extractall(dst)
    return dst


def lotes_de(raiz):
    """Lotes de run_experiments.py: <bloque>/<config>/lote_<a>_<b>/{trazas.tar, COMPLETO.json}."""
    for t in sorted(Path(raiz).rglob('trazas.tar')):
        lote = t.parent
        yield dict(ruta=lote, tar=t, bloque=_norm_bloque(lote.parent.parent.name), config=_norm_config(lote.parent.name),
                   rel=str(lote.relative_to(raiz)) if lote != Path(raiz) else lote.name)


def extraer_lote(lote, tmp):
    """Descomprime <semilla>/ABP_output_{state,messages}_<semilla>.csv.xz a una unidad estándar
    (states/ y messages/) en una carpeta temporal."""
    import lzma
    dst = Path(tempfile.mkdtemp(prefix='traces_', dir=tmp))
    (dst / 'states').mkdir(); (dst / 'messages').mkdir()
    with tarfile.open(lote['tar'], 'r:*') as tf:
        for m in tf:
            if not m.isfile():
                continue
            nombre = Path(m.name).name
            sub = 'states' if nombre.startswith('ABP_output_state_') else ('messages' if nombre.startswith('ABP_output_messages_') else None)
            if sub is None:
                continue
            datos = tf.extractfile(m).read()
            if nombre.endswith('.xz'):
                datos = lzma.decompress(datos); nombre = nombre[:-3]
            (dst / sub / nombre).write_bytes(datos)
    return dst


SALIDA_ESTRICTO = 3               # exit code when --strict finds problems


def problemas_estricto(agentes, controles, inventario):
    """Problemas que invalidan los resultados (--strict): lista de textos, vacía si está completa y sin daños.
    Recorre el diseño entero, de modo que una configuración ausente también cuenta."""
    prob = [f'read error: {e}' for e in controles.get('errores', [])]
    prob += [f"batch without COMPLETO.json (cannot be verified): {i['lote']}" for i in inventario
             if 'lote' in i and i.get('verifica_completo_json') is None]
    for u, c in controles.get('unidades', {}).items():
        if c['mapeo_sufijo'] != 'semilla':
            prob.append(f'the suffix of the traces is not a seed of the design: {u}')
        if c['productos_distintos']:
            prob.append(f"{c['productos_distintos']} replications with a number of products other than the design: {u}")
    def lista(x):
        return f"{len(x)} ({', '.join(str(v) for v in x[:5])}{', …' if len(x) > 5 else ''})"
    for b, d in DISENO.items():
        for c in d['configs']:
            g = agentes[(agentes['bloque'] == b) & (agentes['config'] == c)]
            esperadas, leidas = set(_semillas_esperadas(b, c)), {int(s) for s in g['semilla']}
            repetidas = {int(s) for s in g.loc[g.duplicated(['semilla', 'agent_id']), 'semilla']}
            for texto, x in (('missing seeds', esperadas - leidas), ('seeds outside the design', leidas - esperadas),
                             ('repeated seeds', repetidas)):
                if x:
                    prob.append(f'{texto} in {b}/{c}: {lista(sorted(x))}')
    return prob


def aplicar_estricto(agentes, controles, inventario):
    prob = problemas_estricto(agentes, controles, inventario)
    if prob:
        print(f'STRICT: FAIL, {len(prob)} problem(s); no tables written.\n' + '\n'.join(f'  - {p}' for p in prob),
              file=sys.stderr, flush=True)
        raise SystemExit(SALIDA_ESTRICTO)
    pares = [(b, c) for b, d in DISENO.items() for c in d['configs']]
    print(f"STRICT: PASS, {len(pares)}/{len(pares)} configurations and {sum(len(_semillas_esperadas(b, c)) for b, c in pares)} "
          'replications; no errors, no missing or repeated seeds', flush=True)


def cmd_metricas(a):
    import pandas as pd
    out = Path(a.salida); out.mkdir(parents=True, exist_ok=True)
    mapa = json.loads(Path(a.mapa).read_text()) if a.mapa else {}
    A, P, T, inventario, controles = [], [], [], [], {'unidades': {}, 'errores': []}
    A_df, P_df, T_df = [], [], []
    semillas_vistas = {}
    temporales = []
    try:
        for fuente in a.fuente:
            fuente = Path(fuente)
            if fuente.is_file():
                raiz = _extraer(fuente, a.tmp)
                temporales.append(raiz)
                sha_fuente = sha256(fuente)
            else:
                raiz, sha_fuente = fuente, None
            # réplicas ya procesadas por `replica`
            rdir = raiz / 'replicas'
            if rdir.is_dir():
                for f in sorted(rdir.glob('*__agentes.csv')):
                    A_df.append(pd.read_csv(f))
                    P_df.append(pd.read_csv(str(f).replace('__agentes.csv', '__productos.csv')))
                    t_ = pd.read_csv(str(f).replace('__agentes.csv', '__trayectorias.csv'))
                    T_df.append(t_[t_.bloque.isin(a.trayectorias)])
                inventario.append(dict(fuente=str(fuente), tipo='replicas_csv', n=len(list(rdir.glob('*__agentes.csv')))))
            def unidades_de(raiz=raiz, fuente=fuente):
                yield from descubrir_unidades(raiz, mapa, a.bloque_por_defecto)
                for lote in (lotes_de(raiz) if fuente.is_dir() else []):   # se extraen de a uno (ver más abajo el borrado)
                    c_json = lote['ruta'] / 'COMPLETO.json'
                    sha_tar = sha256(lote['tar'])
                    verif = None
                    if c_json.exists():
                        verif = json.loads(c_json.read_text()).get('archivos', {}).get('trazas.tar') == sha_tar
                    if verif is False:
                        controles['errores'].append(f"trazas.tar does not match COMPLETO.json: {lote['rel']}")
                        continue
                    inventario.append(dict(fuente=str(fuente), lote=lote['rel'], sha256_trazas_tar=sha_tar, verifica_completo_json=verif))
                    d = extraer_lote(lote, a.tmp)
                    temporales.append(d)
                    yield dict(ruta=d, rel=lote['rel'], bloque=lote['bloque'], config=lote['config'], meta={}, temporal=True)
            for u in unidades_de():
                if not _config_valida(u['bloque'], u['config']):
                    controles['errores'].append(f"folder with no block/configuration of the design: {u['rel']} -> {u['bloque']}/{u['config']}")
                    if u.get('temporal'):
                        shutil.rmtree(u['ruta'], ignore_errors=True)
                    continue
                pares, semillas, mapeo, sin_par = pares_replica(u)
                n_dis = DISENO[u['bloque']]['productos']
                c_u = dict(fuente=str(fuente), sha256_fuente=sha_fuente, carpeta=u['rel'], replicas=len(pares),
                           mapeo_sufijo=mapeo, archivos_sin_par=sin_par, productos_distintos=0, sin_utility_real=0)
                hashes = {}
                for k, pe, pm in pares:
                    fa, fp, ft, c = metricas_replica(pe, pm, u['bloque'], u['config'], semillas[k], n_dis)
                    for f in fa:
                        f['run'] = k
                    A.extend(fa); P.extend(fp)
                    if u['bloque'] in a.trayectorias:
                        T.extend(ft)
                    if 'n_productos_distinto_al_diseno' in c:
                        c_u['productos_distintos'] += 1
                    if not c['tiene_utility_real']:
                        c_u['sin_utility_real'] += 1
                    if a.hashes:
                        hashes[str(k)] = [sha256(pe), sha256(pm)]
                if a.hashes:
                    c_u['sha256_trazas'] = hashes
                clave = f"{u['bloque']}/{u['config']}"
                vistas = semillas_vistas.setdefault(clave, set())
                repetidas = vistas & set(semillas.values())
                if repetidas:
                    controles['errores'].append(f'repeated seeds in {clave}: {sorted(repetidas)[:5]}')
                vistas |= set(semillas.values())
                controles['unidades'][f"{clave} <- {u['rel']}"] = c_u
                if u.get('temporal'):
                    shutil.rmtree(u['ruta'], ignore_errors=True)
                print(f"{clave:28s} {u['rel'][-40:]:40s} replications={len(pares):5d} mapping={mapeo:8s} "
                      f"sin_utility_real={c_u['sin_utility_real']}", flush=True)
    finally:
        for t in temporales:
            shutil.rmtree(t, ignore_errors=True)
    if not A and not A_df:
        raise SystemExit('no traces found')
    controles['semillas_por_configuracion'] = {}
    for clave, vistas in sorted(semillas_vistas.items()):
        b, c = clave.split('/')
        esperadas = set(_semillas_esperadas(b, c))
        controles['semillas_por_configuracion'][clave] = dict(leidas=len(vistas), esperadas=len(esperadas),
                                                              faltantes=len(esperadas - vistas), fuera_del_diseno=len(vistas - esperadas))
    agentes = pd.concat([pd.DataFrame(A)] + A_df, ignore_index=True)
    productos = pd.concat([pd.DataFrame(P)] + P_df, ignore_index=True)
    tray = pd.concat([pd.DataFrame(T)] + T_df, ignore_index=True)
    if tray.empty:
        tray = _tray_vacia()
    agentes.to_csv(out / 'agentes.csv', index=False)
    productos.to_csv(out / 'productos.csv', index=False)
    tray.to_csv(out / 'trayectorias.csv', index=False)
    # controles internos de las métricas (un ganador por producto, presupuesto, coherencia estados–mensajes)
    controles['filas_agentes'] = len(agentes)
    controles['filas_productos'] = len(productos)
    controles['premios_estados_vs_mensajes'] = f"{int(agentes['premios_coinciden_mensajes'].sum())}/{len(agentes)}"
    dif = (agentes['money_spent'] - agentes['pagado_segun_mensajes']).abs()
    controles['gasto_vs_precios_pagados_max_dif_abs'] = float(dif.max())
    controles['gasto_vs_precios_pagados_dentro_de_0.01'] = f"{int((dif <= 0.01).sum())}/{len(agentes)}"
    dup = productos.groupby(['bloque', 'config', 'semilla', 'orden']).size()
    controles['un_resultado_final_por_producto'] = f"{int((dup == 1).sum())}/{len(dup)}"
    rep = agentes.groupby(['bloque', 'config', 'semilla']).size()
    controles['replicas_por_unidad'] = {f'{b}/{c}': int(n) for (b, c), n in rep.groupby(level=[0, 1]).size().items()}
    controles['presupuesto_final_negativo'] = int((agentes['final_budget'] < 0).sum())
    controles['exceso_maximo_por_redondeo'] = float(max(0.0, -agentes['final_budget'].min()))
    prod_v = productos[productos['tipo_cierre'] != 'vendido_sorteo']
    controles['cierre_rondas_vs_precio_coinciden'] = (
        f"{int(((prod_v['rounds'] > 1).astype(int) == prod_v['subio_por_precio']).sum())}/{len(prod_v)}")
    controles['ventanas_igual_rondas'] = f"{int((productos['windows'] == productos['rounds']).sum())}/{len(productos)}"
    controles['subidas_igual_rondas_menos_uno'] = f"{int((productos['rises'] == productos['rounds'] - 1).sum())}/{len(productos)}"
    (out / 'unidades.json').write_text(json.dumps(inventario, indent=1, ensure_ascii=False))
    (out / 'controles_metricas.json').write_text(json.dumps(controles, indent=1, ensure_ascii=False, default=str))
    print(json.dumps({k: v for k, v in controles.items() if k != 'unidades'}, indent=1, ensure_ascii=False, default=str))
    if a.estricto:
        aplicar_estricto(agentes, controles, inventario)


def cmd_replica(a):
    import pandas as pd
    out = Path(a.salida) / 'replicas'; out.mkdir(parents=True, exist_ok=True)
    b = _norm_bloque(a.bloque); c = _norm_config(a.config)
    if not _config_valida(b, c):
        raise SystemExit(f'block/configuration outside the design: {a.bloque}/{a.config}')
    fa, fp, ft, ctl = metricas_replica(Path(a.estados), Path(a.mensajes), b, c, int(a.semilla), DISENO[b]['productos'])
    for f in fa:
        f['run'] = int(a.semilla)
    base = out / f'{b}__{c}__{a.semilla}'
    pd.DataFrame(fa).to_csv(f'{base}__agentes.csv', index=False)
    pd.DataFrame(fp).to_csv(f'{base}__productos.csv', index=False)
    pd.DataFrame(ft).to_csv(f'{base}__trayectorias.csv', index=False)
    print(json.dumps(ctl, ensure_ascii=False))


# ============================================================================ 3. inferencia
def wilcoxon_bilateral(d):
    """Wilcoxon de rangos con signo, bilateral, sobre diferencias pareadas (scipy: zero_method='wilcox',
    correction=False, method='auto'; son los valores por omisión)."""
    import numpy as np
    from scipy.stats import wilcoxon
    d = np.asarray(d, dtype=float)
    d = d[~np.isnan(d)]
    res = dict(n=int(len(d)), n_no_nulos=int((d != 0).sum()), media=float(d.mean()) if len(d) else math.nan,
               W=math.nan, p=math.nan, estado='ok')
    if len(d) == 0:
        res['estado'] = 'sin_datos'; return res
    if np.all(d == 0):
        res['estado'] = 'identicos'; return res
    try:
        r = wilcoxon(d, zero_method='wilcox', correction=False, alternative='two-sided', method='auto')
        res['W'], res['p'] = float(r.statistic), float(r.pvalue)
    except ValueError as e:
        res['estado'] = f'error: {e}'
    # dirección por rangos (r+ − r−) y por la media; si no coinciden, la dirección es ambigua
    from scipy.stats import rankdata
    nz = d[d != 0]
    rk = rankdata(np.abs(nz))
    rp, rm = float(rk[nz > 0].sum()), float(rk[nz < 0].sum())
    s_r = int(np.sign(rp - rm)); s_m = int(np.sign(res['media']))
    res['r_mas'], res['r_menos'] = rp, rm
    res['direccion'] = s_m if s_r == s_m else 0
    return res


def holm(ps):
    """p ajustados de Holm (Holm 1979), en el orden de entrada; NaN se mantiene."""
    idx = [i for i, p in enumerate(ps) if p == p]
    orden = sorted(idx, key=lambda i: ps[i])
    m = len(orden); adj = [math.nan] * len(ps); acum = 0.0
    for k, i in enumerate(orden):
        acum = max(acum, min(1.0, (m - k) * ps[i]))
        adj[i] = acum
    return adj


def bootstrap_media(x, etiqueta, niveles=(0.95,)):
    """IC percentil de la media (remuestreo de réplicas, B = B_BOOT, semilla fija por etiqueta con crc32)."""
    import numpy as np
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n == 0:
        return {nv: (math.nan, math.nan) for nv in niveles}
    rng = np.random.default_rng(SEMILLA_BOOT + zlib.crc32(etiqueta.encode('utf-8')) % (2 ** 31))
    medias = np.empty(B_BOOT)
    bloque = max(1, min(B_BOOT, 2_000_000 // max(n, 1)))
    hecho = 0
    while hecho < B_BOOT:
        b = min(bloque, B_BOOT - hecho)
        idx = rng.integers(0, n, size=(b, n))
        medias[hecho:hecho + b] = x[idx].mean(axis=1)
        hecho += b
    out = {}
    for nv in niveles:
        a = (1 - nv) / 2
        lo, hi = np.percentile(medias, [100 * a, 100 * (1 - a)])
        out[nv] = (float(lo), float(hi))
    return out


def contraste_pareado(d, etiqueta, margen=None):
    """Wilcoxon bilateral, media, IC 95 % bootstrap y, si hay margen, TOST por inclusión del IC 90 %."""
    w = wilcoxon_bilateral(d)
    ci = bootstrap_media(d, etiqueta, niveles=(0.95, 0.90))
    w['ic95'] = ci[0.95]; w['ic90'] = ci[0.90]
    if margen is not None:
        w['margen'] = margen
        w['equivalente'] = bool(ci[0.90][0] > -margen and ci[0.90][1] < margen)
    return w


# ============================================================================ 4. formato, tablas y macros
def fmt(x, nd=3):
    """Formato de los números de las tablas."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return '--'
    if abs(x) < 0.0005 and x != 0:
        return f'{x:.2e}'
    return f'{x:.{nd}f}'


def fmt_p(p):
    if p is None or p != p:
        return '--'
    return f'{p:.2e}' if p < 0.001 else f'{p:.3f}'


def esc(s):
    s = str(s)
    for k, v in {'_': '\\_', '%': '\\%', '&': '\\&', '#': '\\#'}.items():
        s = s.replace(k, v)
    return s


class Salida:
    def __init__(self, raiz, prueba):
        self.raiz = Path(raiz)
        self.prueba = prueba
        for sub in ('tablas', 'figuras', 'resultados'):
            (self.raiz / sub).mkdir(parents=True, exist_ok=True)
        self.macros = {}
        self.figuras = []

    def tabla(self, archivo, caption, label, colspec, header, rows, nota=None, tam='small'):
        if self.prueba:
            caption = '[TEST RUN: do not interpret] ' + caption
        L = ['\\begin{table}[htbp]', '\\centering', f'\\caption{{{caption}}}', f'\\label{{{label}}}', f'\\{tam}',
             '\\setlength{\\tabcolsep}{3pt}', '\\resizebox{\\textwidth}{!}{%', f'\\begin{{tabular}}{{{colspec}}}',
             '\\toprule', ' & '.join(header) + ' \\\\', '\\midrule']
        L += [' & '.join(r) + ' \\\\' for r in rows]
        L += ['\\bottomrule', '\\end{tabular}%', '}']
        if nota:
            L += ['\\vspace{0.4em}',
                  f'\\begin{{minipage}}{{0.96\\linewidth}}\\scriptsize\\textit{{Note:}} {nota}\\end{{minipage}}']
        L += ['\\end{table}']
        (self.raiz / 'tablas' / archivo).write_text('\n'.join(L) + '\n')

    def macro(self, partes, valor):
        nombre = 'Rg' + ''.join(_palabra(p) for p in partes)
        if nombre in self.macros and self.macros[nombre] != valor:
            raise SystemExit(f'duplicate macro with another value: {nombre}')
        self.macros[nombre] = valor

    def escribir_macros(self, encabezado):
        L = ['% macros.tex: written by analysis/analyze.py (do not edit by hand)']
        L += [f'% {x}' for x in encabezado]
        if self.prueba:
            L.append('% TEST RUN: do not interpret')
        for k in sorted(self.macros):
            L.append(f'\\newcommand{{\\{k}}}{{{self.macros[k]}}}')
        (self.raiz / 'macros.tex').write_text('\n'.join(L) + '\n')


_DIG = {'0': 'Cero', '1': 'Uno', '2': 'Dos', '3': 'Tres', '4': 'Cuatro', '5': 'Cinco', '6': 'Seis', '7': 'Siete',
        '8': 'Ocho', '9': 'Nueve', '.': 'Punto'}
_COD = {'b1': 'Nucleo', 'b1alt': 'CierreAlt', 'b2': 'Sens', 'b3': 'Heur', 'b4': 'EscalaA', 'b6': 'EscalaB', 'b8': 'Conv',
        'rational_benchmark': 'RB', 'anxiety_only': 'AO', 'frustration_only': 'FO', 'full_affective': 'FA',
        'threshold_jump': 'TJ', 'budget_preservation': 'BP', 'shading': 'SH', 'random': 'RND',
        'products_awarded': 'Prod', 'car': 'CAR', 'final_budget': 'FinBud', 'money_spent': 'Spent',
        'reservation_price': 'ResPrice', 'reserve_price_mean': 'ResPrice', 'bid_frequency': 'BidEv',
        'bid_participation_rate': 'BPR', 'early_award_concentration': 'Early', 'late_stage_bidding_capacity': 'Late',
        'utility': 'IdxSc', 'utility_real': 'IdxRaw', 'average_bid_increment': 'AvgInc',
        'reserve_price_volatility': 'RPVol', 'budget_depletion_rate': 'Depl', 'allocation_efficiency': 'AllocSc',
        'allocation_efficiency_real': 'AllocRaw'}


def _palabra(p):
    p = _COD.get(str(p), str(p))
    s = ''.join(_DIG.get(ch, ch) for ch in p)
    s = re.sub(r'[^A-Za-z]', ' ', s)
    return ''.join(w[:1].upper() + w[1:] for w in s.split())


# ============================================================================ 5. bloques
def _focal(ag, bloque, config, agent_id=1):
    return ag[(ag.bloque == bloque) & (ag.config == config) & (ag.agent_id == agent_id)].set_index('semilla')


def _intra(ag, bloque, config):
    """Diferencias dentro de la réplica afectivo − racional (diseños 1 × 1)."""
    g = ag[(ag.bloque == bloque) & (ag.config == config)]
    af = g[g.model_type == 'Affective'].set_index('semilla')
    ra = g[g.model_type == 'Rational'].set_index('semilla')
    comunes = af.index.intersection(ra.index)
    return af.loc[comunes], ra.loc[comunes]


def bloque_nucleo(ag, pr, tr, S, res, bloque='b1', sufijo=''):
    import pandas as pd
    from scipy.stats import friedmanchisquare
    specs = list(SPECS_NUCLEO)
    f = ag[(ag.bloque == bloque) & (ag.agent_id == 1)]
    if f.empty:
        return
    # ---- ablación (medias del agente focal)
    cols4 = [('utility', 3), ('products_awarded', 2), ('car', 3), ('final_budget', 2), ('reservation_price', 2),
             ('bid_frequency', 2), ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2)]
    rows, t4 = [], []
    for s in specs:
        g = f[f.config == s]
        if g.empty:
            continue
        fila = [esc(SPECS_NUCLEO[s]['etiqueta'])]
        reg = {'spec': s, 'n': len(g)}
        for c, nd in cols4:
            v = float(g[c].mean())
            fila.append(fmt(v, nd)); reg[c] = v
            S.macro([bloque, s, c], fmt(v, nd))
        rows.append(fila); t4.append(reg)
    pd.DataFrame(t4).to_csv(S.raiz / 'resultados' / f'ablacion{sufijo}.csv', index=False)
    S.tabla(f'tabla_ablacion{sufijo}.tex', 'Core ablation experiment across rational and affective specifications.',
            f'tab:ablation_v6{sufijo}', 'lrrrrrrrr',
            ['Specification', 'Payoff index (scaled)', 'Products', 'CAR', 'Final budget', 'Reservation price',
             'Bid events/product', 'Early awards', 'Late budget'], rows,
            nota='Reported values are run-level means for the focal agent in each specification. CAR is the common award rate, '
                 'equal to products awarded divided by the 10-product catalogue size. Early awards is the share of awards '
                 'concentrated in the early product sequence; late budget is the late-stage bidding capacity. Payoff index: '
                 'Equation~(27); its scale differs between rational and affective agents, so it is not compared across agent types.')
    # ---- diagnósticos
    cols5 = [('car', 3), ('bid_frequency', 2), ('average_bid_increment', 2), ('reserve_price_volatility', 2),
             ('budget_depletion_rate', 2), ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2),
             ('allocation_efficiency', 4)]
    rows = []
    for s in specs:
        g = f[f.config == s]
        if g.empty:
            continue
        rows.append([esc(SPECS_NUCLEO[s]['etiqueta'])] + [fmt(float(g[c].mean()), nd) for c, nd in cols5])
        for c, nd in cols5[2:5]:
            S.macro([bloque, s, c], fmt(float(g[c].mean()), nd))
    S.tabla(f'tabla_diagnosticos{sufijo}.tex', 'Behavioral diagnostics from run-level simulation traces.',
            f'tab:behavioral_diagnostics_v6{sufijo}', 'lrrrrrrrr',
            ['Specification', 'CAR', 'Bid events/product', 'Avg. increment', 'RP volatility', 'Depletion rate',
             'Early awards', 'Late budget', 'Alloc. eff. (scaled)'], rows,
            nota='These diagnostics are computed from run-level traces and are not direct restatements of the affective payoff-index equation.')
    # ---- inferencia pareada por semilla, bilateral
    fa = f[f.config == 'full_affective'].set_index('semilla')
    rb = f[f.config == 'rational_benchmark'].set_index('semilla')
    comunes = fa.index.intersection(rb.index)
    filas6, ps = [], []
    for c in ['products_awarded', 'reservation_price', 'final_budget', 'early_award_concentration', 'late_stage_bidding_capacity']:
        d = (fa.loc[comunes, c] - rb.loc[comunes, c]).values
        w = contraste_pareado(d, f'{bloque}|T6|{c}')
        filas6.append((c, w)); ps.append(w['p'])
    adj = holm(ps)
    rows, ext = [], []
    for (c, w), ph in zip(filas6, adj):
        w['p_holm'] = ph
        rows.append([ETIQ_T6.get(c, ETIQ[c]), 'Full affective - rational', 'Wilcoxon signed-rank', fmt(w['W'], 2), fmt_p(w['p']),
                     'Mean paired diff.', fmt(w['media'], 3)])
        ext.append(dict(resultado=c, **{k: (list(v) if isinstance(v, tuple) else v) for k, v in w.items()}))
        for k, v in [('W', fmt(w['W'], 2)), ('p', fmt_p(w['p'])), ('pholm', fmt_p(ph)), ('media', fmt(w['media'], 3)),
                     ('icinf', fmt(w['ic95'][0], 3)), ('icsup', fmt(w['ic95'][1], 3))]:
            S.macro([bloque, 'T', 'seis', c, k], v)
    piv = f[f.config.isin(specs)].pivot(index='semilla', columns='config', values='products_awarded').dropna()
    if piv.shape[1] == 4 and len(piv) >= 2:
        fr = friedmanchisquare(*[piv[s].values for s in specs])
        kw = float(fr.statistic) / (len(piv) * 3)
        rows.append(['Products awarded', 'All four specifications', 'Friedman', fmt(float(fr.statistic), 2),
                     fmt_p(float(fr.pvalue)), 'Kendall W', fmt(kw, 3)])
        ext.append(dict(resultado='products_awarded_friedman', W=float(fr.statistic), p=float(fr.pvalue), kendall_w=kw, n=len(piv)))
        S.macro([bloque, 'T', 'seis', 'friedman', 'chi'], fmt(float(fr.statistic), 2))
        S.macro([bloque, 'T', 'seis', 'friedman', 'p'], fmt_p(float(fr.pvalue)))
        S.macro([bloque, 'T', 'seis', 'friedman', 'kendall'], fmt(kw, 3))
    pd.DataFrame(ext).to_csv(S.raiz / 'resultados' / f'inferencia{sufijo}.csv', index=False)
    S.tabla(f'tabla_inferencia{sufijo}.tex', 'Paired run-level inference for the core ablation experiment.',
            f'tab:inferential_tests_v12{sufijo}', 'p{2.5cm}p{3.5cm}p{2.7cm}rrrr',
            ['Outcome', 'Contrast', 'Test', 'Statistic', '$p$-value', 'Effect summary', 'Value'], rows,
            nota='The tests use paired run-level focal-agent summaries; pairs share the replication seed. All $p$-values are two-sided.')
    res[f'tabla6{sufijo}'] = ext
    # ---- intervalos bootstrap
    rows = []
    for s in specs:
        g = f[f.config == s]
        if g.empty:
            continue
        fila = [esc(SPECS_NUCLEO[s]['etiqueta'])]
        for c in ['utility', 'products_awarded', 'final_budget', 'reservation_price']:
            ci = bootstrap_media(g[c].values, f'{bloque}|S15|{s}|{c}')[0.95]
            fila.append(f'{fmt(float(g[c].mean()), 3)} [{fmt(ci[0], 3)}, {fmt(ci[1], 3)}]')
        rows.append(fila)
    S.tabla(f'tablaS_bootstrap_nucleo{sufijo}.tex', 'Bootstrap confidence intervals for core ablation outcomes.',
            f'tab:bootstrap_ci_v6{sufijo}', 'lrrrr', ['Specification', 'Payoff index (scaled)', 'Products', 'Final budget',
                                                      'Reservation price'], rows,
            nota=f'Entries report mean [2.5\\%, 97.5\\%] percentile bootstrap intervals from {B_BOOT:,} resamples of replications.')
    # ---- tipos de cierre
    tabla_cierres(pr[pr.bloque == bloque], S, res, bloque)
    # ---- figura de trayectorias de presupuesto
    t = tr[(tr.bloque == bloque) & (tr.agent_id == 1) & (tr.config.isin(['rational_benchmark', 'full_affective']))]
    if not t.empty:
        figura_trayectorias(t, S, sufijo)


def tabla_cierres(p, S, res, bloque, sufijo=''):
    import pandas as pd
    if p.empty:
        return
    rows, regs = [], []
    configs = [c for c in DISENO[bloque]['configs'] if c in set(p.config)]
    for c in configs:
        g = p[p.config == c]
        n = len(g)
        cnt = g['tipo_cierre'].value_counts()
        fila = [esc(DISENO[bloque]['configs'][c]['etiqueta'])]
        reg = dict(config=c, productos=n, rondas_media=float(g['rounds'].mean()))
        for k in TIPOS_CIERRE:
            v = int(cnt.get(k, 0)); reg[k] = v
            fila.append(f'{v} ({100 * v / n:.1f}\\%)' if n else '--')
            S.macro([bloque, c, 'cierre', k], f'{100 * v / n:.1f}' if n else '--')
        fila.append(fmt(float(g['rounds'].mean()), 2))
        rows.append(fila); regs.append(reg)
    pd.DataFrame(regs).to_csv(S.raiz / 'resultados' / f'cierres_{bloque}{sufijo}.csv', index=False)
    res[f'cierres_{bloque}'] = regs
    S.tabla(f'tablaS_cierres_{bloque}{sufijo}.tex', f'How product auctions close ({DISENO[bloque]["nombre"]}).',
            f'tab:closure_types_{bloque}{sufijo}', 'l' + 'r' * (len(TIPOS_CIERRE) + 1),
            ['Specification'] + [ETIQ_CIERRE[k] for k in TIPOS_CIERRE] + ['Rounds per product'], rows,
            nota='Counts (percentages) of product auctions by closing type, pooled over replications. A round is one synchronous '
                 'response window. Awards by lottery occur only under the alternative closing rule.')


def bloque_cierre_alt(ag, pr, S, res, margenes):
    """K7 y tablas del bloque 1-alt."""
    import numpy as np
    if ag[ag.bloque == 'b1alt'].empty:
        return
    bloque_nucleo(ag, pr, _tray_vacia(), S, res, 'b1alt', '_cierre_alt')
    out = dict(contrastes={}, dif_en_dif={})
    alt = {s: _focal(ag, 'b1alt', s) for s in ('full_affective', 'rational_benchmark')}
    nuc = {s: _focal(ag, 'b1', s) for s in ('full_affective', 'rational_benchmark')}
    clases = []
    for c in METRICAS_K:
        com = alt['full_affective'].index.intersection(alt['rational_benchmark'].index)
        d_alt = (alt['full_affective'].loc[com, c] - alt['rational_benchmark'].loc[com, c])
        w = contraste_pareado(d_alt.values, f'K7|{c}')
        signo_nucleo = None
        if not nuc['full_affective'].empty:
            comn = nuc['full_affective'].index.intersection(nuc['rational_benchmark'].index)
            d_n = nuc['full_affective'].loc[comn, c] - nuc['rational_benchmark'].loc[comn, c]
            signo_nucleo = int(np.sign(d_n.mean()))
            com2 = d_alt.index.intersection(d_n.index)
            did = (d_alt.loc[com2] - d_n.loc[com2]).values
            out['dif_en_dif'][c] = contraste_pareado(did, f'K7did|{c}', margenes.get(c))
        w['signo_nucleo'] = signo_nucleo
        w['mantiene'] = bool(w['p'] < ALFA and w['direccion'] != 0 and w['direccion'] == signo_nucleo)
        out['contrastes'][c] = w
        clases.append(w['mantiene'])
    out['clase'] = 'mantiene' if all(clases) else 'cambia'
    out['equivalencia_todas'] = bool(out['dif_en_dif']) and all(v.get('equivalente') for v in out['dif_en_dif'].values())
    res['K7'] = out
    S.macro(['K', 'siete', 'clase'], out['clase'])


def _tray_vacia():
    import pandas as pd
    return pd.DataFrame(columns=['bloque', 'agent_id', 'config', 'product_index', 'remaining_budget'])


def bloque_sensibilidad(ag, pr, S, res, margenes):
    import pandas as pd
    b = ag[ag.bloque == 'b2']
    if b.empty:
        return
    cfgs = [c for c in DISENO['b2']['configs'] if c in set(b.config)]
    # ---- tabla completa nivel a nivel (afectivo y racional)
    cols = [('utility', 3), ('utility_real', 2), ('products_awarded', 2), ('final_budget', 2), ('reservation_price', 2),
            ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2)]
    rows = []
    for c in cfgs:
        meta = DISENO['b2']['configs'][c]
        for tipo in ('Affective', 'Rational'):
            g = b[(b.config == c) & (b.model_type == tipo)]
            rows.append([esc(meta['parametro']), meta['nivel'], f"{meta['valor']:g}", tipo] +
                        [fmt(float(g[x].mean()), nd) for x, nd in cols])
            for x, nd in cols:
                S.macro(['b2', c, tipo, x], fmt(float(g[x].mean()), nd))
    S.tabla('tablaS_sensibilidad_completa.tex', 'One-factor-at-a-time sensitivity: level-by-level means.',
            'tab:sensitivity_full', 'llrlrrrrrrr',
            ['Parameter', 'Level', 'Value', 'Agent', 'Payoff index (scaled)', 'Payoff index (raw)', 'Products',
             'Final budget', 'Reservation price', 'Early awards', 'Late budget'], rows,
            nota='Means over replications; each parameter uses its own common seeds across its three levels. The payoff indices are '
                 'model-specific and are not compared between agent types.')
    # ---- K1a: patrón dentro de la réplica (afectivo − racional) en las 6 configuraciones de A_max y F_max
    k1 = []
    for c in [x for x in cfgs if DISENO['b2']['configs'][x]['parametro'] in ('A_max', 'F_max')]:
        af, ra = _intra(ag, 'b2', c)
        for m in METRICAS_K:
            w = contraste_pareado((af[m] - ra[m]).values, f'K1a|{c}|{m}')
            k1.append(dict(config=c, metrica=m, **w))
    if k1:
        adj = holm([x['p'] for x in k1])
        for x, ph in zip(k1, adj):
            x['p_holm'] = ph
            x['esperado'] = SIGNO_ESPERADO[x['metrica']]
            x['sig_esperado'] = bool(x['p'] < ALFA and x['direccion'] == x['esperado'])
            x['invertido_holm'] = bool(ph < ALFA and x['direccion'] == -x['esperado'])
        if all(x['sig_esperado'] for x in k1) and len(k1) == 18:
            clase = 'mantiene'
        elif any(x['invertido_holm'] for x in k1):
            clase = 'invertido'
        else:
            clase = 'no_invertido_parcial'
        res['K1a'] = dict(clase=clase, celdas=k1, n_celdas=len(k1))
        S.macro(['K', 'uno', 'a', 'clase'], clase)
        rows = [[esc(x['config']), ETIQ[x['metrica']], fmt(x['media'], 3), f"[{fmt(x['ic95'][0], 3)}, {fmt(x['ic95'][1], 3)}]",
                 fmt(x['W'], 1), fmt_p(x['p']), fmt_p(x['p_holm'])] for x in k1]
        S.tabla('tablaS_K1a_patron_sensibilidad.tex', 'Affective minus rational competitor within replication, by sensitivity configuration.',
                'tab:sensitivity_pattern', 'llrrrrr', ['Configuration', 'Outcome', 'Mean diff.', '95\\% CI', 'W', '$p$', 'Holm $p$'], rows,
                nota='Two-sided Wilcoxon signed-rank tests on within-replication differences; Holm adjustment over the 18 comparisons. '
                     'Confidence intervals: percentile bootstrap over replications.')
    # ---- K1b: cambio del afectivo frente al nivel base del mismo parámetro (pareado por semilla), con equivalencia
    k1b = []
    for par in ('A_max', 'F_max'):
        base = f'{par}_10'
        if base not in cfgs:
            continue
        ab = b[(b.config == base) & (b.model_type == 'Affective')].set_index('semilla')
        for v in (5, 15):
            c = f'{par}_{v}'
            if c not in cfgs:
                continue
            al = b[(b.config == c) & (b.model_type == 'Affective')].set_index('semilla')
            com = al.index.intersection(ab.index)
            for m in METRICAS_K:
                w = contraste_pareado((al.loc[com, m] - ab.loc[com, m]).values, f'K1b|{c}|{m}', margenes.get(m))
                k1b.append(dict(config=c, base=base, metrica=m, **w))
    if k1b:
        adj = holm([x['p'] for x in k1b])
        for x, ph in zip(k1b, adj):
            x['p_holm'] = ph
            sig = ph < ALFA
            if x['estado'] == 'identicos':
                x['clase'] = 'identico'
            elif x['equivalente'] and sig:
                x['clase'] = 'equivalente_con_cambio_pequeno'
            elif x['equivalente']:
                x['clase'] = 'equivalente'
            elif sig:
                x['clase'] = 'diferente'
            else:
                x['clase'] = 'inconcluso'
        cuenta = {}
        for x in k1b:
            cuenta[x['clase']] = cuenta.get(x['clase'], 0) + 1
        res['K1b'] = dict(clase=';'.join(f'{k}={v}' for k, v in sorted(cuenta.items())), celdas=k1b)
        rows = [[esc(x['config']), ETIQ[x['metrica']], fmt(x['media'], 3), f"[{fmt(x['ic90'][0], 3)}, {fmt(x['ic90'][1], 3)}]",
                 fmt(x['margen'], 3), fmt_p(x['p_holm']), x['clase'].replace('_', ' ')] for x in k1b]
        S.tabla('tablaS_K1b_equivalencia_sensibilidad.tex', 'Change of the affective agent relative to the baseline bound (paired by seed).',
                'tab:sensitivity_equivalence', 'llrrrrl', ['Configuration', 'Outcome', 'Mean diff.', '90\\% CI', 'Margin', 'Holm $p$', 'Verdict'], rows,
                nota='Equivalence: the 90\\% percentile bootstrap interval lies inside $\\pm$ the margin (two one-sided tests at 5\\%). '
                     'Margins are half of the core full-affective minus rational paired difference. Holm adjustment over the 12 comparisons.')
    # ---- K2: w_a y w_f sólo cambian el índice
    k2 = {}
    for par in ('w_a', 'w_f'):
        niveles = [c for c in cfgs if DISENO['b2']['configs'][c]['parametro'] == par]
        if len(niveles) < 2:
            continue
        ok = tot = 0
        for s in sorted(set(b[b.config.isin(niveles)].semilla)):
            bloques = []
            for c in niveles:
                g = b[(b.config == c) & (b.semilla == s)].sort_values('agent_id')[['agent_id'] + METRICAS_CONDUCTA]
                pp = pr[(pr.bloque == 'b2') & (pr.config == c) & (pr.semilla == s)].sort_values('orden')[
                    ['product_id', 'winner_id', 'final_price', 'rounds']]
                bloques.append((g.reset_index(drop=True), pp.reset_index(drop=True)))
            tot += 1
            iguales = all(bloques[0][0].equals(x[0]) and bloques[0][1].equals(x[1]) for x in bloques[1:])
            ok += int(iguales)
        k2[par] = dict(semillas_identicas=ok, semillas=tot)
    if k2:
        res['K2'] = dict(clase='cumple' if all(v['semillas_identicas'] == v['semillas'] for v in k2.values()) else 'falla', detalle=k2)
        S.macro(['K', 'dos', 'clase'], res['K2']['clase'])
        for par, v in k2.items():
            S.macro(['K', 'dos', par, 'identicas'], f"{v['semillas_identicas']}")
            S.macro(['K', 'dos', par, 'total'], f"{v['semillas']}")


def bloque_heuristicas(ag, pr, S, res, margenes=None):
    import pandas as pd
    b = ag[(ag.bloque == 'b3') & (ag.agent_id == 1)]
    if b.empty:
        return
    orden = [c for c in DISENO['b3']['configs'] if c in set(b.config)]
    cols = [('utility_real', 2), ('products_awarded', 2), ('car', 3), ('final_budget', 2), ('reservation_price', 2),
            ('bid_participation_rate', 3), ('early_award_concentration', 3), ('late_stage_bidding_capacity', 2),
            ('allocation_efficiency_real', 3)]
    rows = []
    for c in orden:
        g = b[b.config == c]
        rows.append([esc(DISENO['b3']['configs'][c]['etiqueta'])] + [fmt(float(g[x].mean()), nd) for x, nd in cols])
        for x, nd in cols:
            S.macro(['b3', c, x], fmt(float(g[x].mean()), nd))
    S.tabla('tabla_heuristicas.tex', 'Comparison with non-affective heuristic bidding baselines.', 'tab:heuristic_baselines_v6',
            'lrrrrrrrrr', ['Strategy', 'Raw payoff index', 'Products', 'CAR', 'Final budget', 'Reservation price',
                           'Bid participation rate', 'Early awards', 'Late budget', 'Raw alloc. eff.'], rows,
            nota='All strategies are evaluated against a rational competitor under paired 10-product, two-agent settings with common seeds. '
                 'In the ascending clock every strategy is an acceptance threshold; threshold-jump and budget preservation reduce to the '
                 'rational rule and coincide replication by replication. Payoff indices are not compared across agent types.')
    # TJ ≡ BP
    ident4 = None
    if {'threshold_jump', 'budget_preservation'} <= set(orden):
        tj = b[b.config == 'threshold_jump'].set_index('semilla')[METRICAS_CONDUCTA]
        bp = b[b.config == 'budget_preservation'].set_index('semilla')[METRICAS_CONDUCTA]
        com = tj.index.intersection(bp.index)
        ident4 = dict(identicas=int((tj.loc[com] == bp.loc[com]).all(axis=1).sum()), total=len(com))
    # K3: pares entre estrategias distintas (TJ representa a TJ ≡ BP), 6 pares × 3 métricas, Holm sobre 18
    distintas = [c for c in ['full_affective', 'threshold_jump', 'shading', 'random'] if c in orden]
    celdas = []
    for i in range(len(distintas)):
        for j in range(i + 1, len(distintas)):
            x, y = distintas[i], distintas[j]
            gx = b[b.config == x].set_index('semilla'); gy = b[b.config == y].set_index('semilla')
            com = gx.index.intersection(gy.index)
            for m in METRICAS_K:
                es_fa_tj = {x, y} == {'full_affective', 'threshold_jump'}
                w = contraste_pareado((gx.loc[com, m] - gy.loc[com, m]).values, f'K3|{x}|{y}|{m}',
                                      (margenes or {}).get(m) if es_fa_tj else None)
                celdas.append(dict(a=x, b=y, metrica=m, **w))
    if celdas:
        adj = holm([c['p'] for c in celdas])
        for c, ph in zip(celdas, adj):
            c['p_holm'] = ph
            c['distinguible'] = bool(ph < ALFA and c['direccion'] != 0)
        fa_tj = [c for c in celdas if {c['a'], c['b']} == {'full_affective', 'threshold_jump'}]
        # 'equivalente' sólo si las 3 métricas FA–TJ pasan el TOST (±δ); si no, 'no_detectable'
        clase = ('difiere' if any(c['distinguible'] for c in fa_tj) else
                 ('equivalente' if fa_tj and all(c.get('equivalente') for c in fa_tj) else 'no_detectable'))
        orden_m = {}
        for m in METRICAS_K:
            medias = {c: float(b[b.config == c][m].mean()) for c in distintas}
            orden_m[m] = sorted(distintas, key=lambda c: -medias[c])
        res['K3'] = dict(clase=clase, identidad4=ident4, celdas=celdas, orden_por_media=orden_m)
        S.macro(['K', 'tres', 'clase'], clase)
        rows = [[esc(DISENO['b3']['configs'][c['a']]['etiqueta']), esc(DISENO['b3']['configs'][c['b']]['etiqueta']), ETIQ[c['metrica']],
                 fmt(c['media'], 3), f"[{fmt(c['ic95'][0], 3)}, {fmt(c['ic95'][1], 3)}]", fmt_p(c['p']), fmt_p(c['p_holm'])] for c in celdas]
        S.tabla('tablaS_K3_pares_heuristicas.tex', 'Pairwise comparisons between bidding strategies (paired by seed).',
                'tab:heuristic_pairs', 'lllrrrr', ['Strategy A', 'Strategy B', 'Outcome', 'Mean diff. (A$-$B)', '95\\% CI', '$p$', 'Holm $p$'], rows,
                nota='Two-sided Wilcoxon signed-rank tests on seed-paired differences of the strategy agent; Holm adjustment over all 18 comparisons. '
                     'Budget preservation is omitted because it coincides with threshold-jump replication by replication.')
    elif ident4 is not None:
        res['K3'] = dict(clase='sin_datos', identidad4=ident4)


def bloque_escala(ag, pr, S, res, bloque, archivo, label, caption):
    import numpy as np
    import pandas as pd
    b = ag[ag.bloque == bloque]
    if b.empty:
        return None
    n_prod = DISENO[bloque]['productos']
    cols = [('utility_real', 2), ('products_awarded', 2), ('car', 3), ('final_budget', 2), ('money_spent', 2),
            ('reservation_price', 2), ('bid_participation_rate', 2), ('early_award_concentration', 2),
            ('late_stage_bidding_capacity', 2), ('allocation_efficiency_real', 2)]
    rows = []
    for tipo in ('Affective', 'Rational'):
        g = b[b.model_type == tipo]
        fila = [tipo]
        for x, nd in cols:
            if x == 'car':
                fila.append(fmt(float(g[x].mean()), nd))
            else:
                fila.append(f'{fmt(float(g[x].mean()), nd)} ({fmt(float(g[x].std(ddof=1)), nd)})')
            S.macro([bloque, tipo, x], fmt(float(g[x].mean()), nd))
        rows.append(fila)
    S.tabla(archivo, caption, label, 'lrrrrrrrrrr',
            ['Agent type', 'Raw payoff index', 'Products', 'CAR', 'Final budget', 'Spent', 'Reservation price',
             'Bid participation rate', 'Early awards', 'Late budget', 'Raw alloc. eff.'], rows,
            nota=f'Entries report mean (standard deviation) across agent-level run outputs. CAR is products awarded divided by the '
                 f'{n_prod}-product catalogue size. Early awards is set to 0 for agents without awards (Table S8). Payoff indices are not compared across agent types.')
    # resultados de sistema y diferencias por réplica (unidad de análisis: la réplica)
    p = pr[pr.bloque == bloque]
    por = []
    for s, g in b.groupby('semilla'):
        af, ra = g[g.model_type == 'Affective'], g[g.model_type == 'Rational']
        pp = p[p.semilla == s]
        tot_aw = int(g['products_awarded'].sum())
        por.append(dict(semilla=s, d_prod=af['products_awarded'].mean() - ra['products_awarded'].mean(),
                        d_presup=ra['final_budget'].mean() - af['final_budget'].mean(),
                        cuota_afectiva=(af['products_awarded'].sum() / tot_aw) if tot_aw > 0 else math.nan,
                        ingreso=float(pp.loc[pp.winner_id > 0, 'final_price'].sum()),
                        adjudicados=int((pp.winner_id > 0).sum()), sin_venta=int((pp.winner_id == 0).sum()),
                        pago_medio=float(pp.loc[pp.winner_id > 0, 'final_price'].mean()) if (pp.winner_id > 0).any() else math.nan))
    por = pd.DataFrame(por).sort_values('semilla')
    por.to_csv(S.raiz / 'resultados' / f'escala_por_replica_{bloque}.csv', index=False)
    fila = [esc(DISENO[bloque]['configs'][next(iter(DISENO[bloque]['configs']))]['etiqueta'])]
    for x, nd in [('ingreso', 2), ('adjudicados', 2), ('sin_venta', 2), ('cuota_afectiva', 3), ('pago_medio', 2)]:
        fila.append(f'{fmt(float(por[x].mean()), nd)} ({fmt(float(por[x].std(ddof=1)), nd)})')
        S.macro([bloque, 'sistema', x], fmt(float(por[x].mean()), nd))
    S.tabla(f'tablaS_sistema_{bloque}.tex', f'System-level auction outcomes ({DISENO[bloque]["nombre"]}).', f'tab:system_outcomes_{bloque}',
            'lrrrrr', ['Scenario', 'Seller revenue', 'Awarded products', 'Unsold products', 'Affective award share', 'Avg. winning payment'],
            [fila], nota='Entries report mean (standard deviation) across replications.')
    # K4/K5: Wilcoxon bilateral sobre las diferencias por réplica; IUT (ambas al 5 %)
    w1 = contraste_pareado(por['d_prod'].values, f'{bloque}|K45|prod')
    w2 = contraste_pareado(por['d_presup'].values, f'{bloque}|K45|presup')
    s1 = bool(w1['p'] < ALFA and w1['direccion'] == 1)
    s2 = bool(w2['p'] < ALFA and w2['direccion'] == 1)
    inv = bool((w1['p'] < ALFA and w1['direccion'] == -1) or (w2['p'] < ALFA and w2['direccion'] == -1))
    clase = 'invertida' if inv else ('ambas' if s1 and s2 else ('solo_productos' if s1 else ('solo_presupuesto' if s2 else 'ninguna')))
    # precisión con n = 500 (K6, parte de escala): semiancho relativo del IC 95 %
    prec = {}
    for nombre, w in (('d_prod', w1), ('d_presup', w2)):
        lo, hi = w['ic95']
        prec[nombre] = (hi - lo) / 2 / abs(w['media']) if w['media'] else math.inf
    out = dict(clase=clase, productos=w1, presupuesto=w2, semiancho_relativo=prec, n_replicas=len(por),
               cuota_afectiva=dict(media=float(por['cuota_afectiva'].mean()),
                                   ic95=bootstrap_media((por['cuota_afectiva'] - 0.5).values, f'{bloque}|cuota')[0.95]))
    for k, w in (('prod', w1), ('presup', w2)):
        S.macro([bloque, 'K', k, 'media'], fmt(w['media'], 3)); S.macro([bloque, 'K', k, 'p'], fmt_p(w['p']))
        S.macro([bloque, 'K', k, 'icinf'], fmt(w['ic95'][0], 3)); S.macro([bloque, 'K', k, 'icsup'], fmt(w['ic95'][1], 3))
    return out, por


def clase_atenuacion(p, brecha_b4, brecha_b6):
    """Clase de K5(b), con brecha = cuota de premios afectiva − ½. "Se atenúa" y "se acentúa" sólo tienen sentido si los
    afectivos ganan más de la mitad de los premios en los dos bloques. Si no es así en el bloque 4: 'sin_brecha_base'. Si lo
    es en el 4 y no en el 6: 'ventaja_no_se_mantiene', sea cual sea el p."""
    diferencia = brecha_b6 - brecha_b4
    if not brecha_b4 > 0:
        return 'sin_brecha_base'
    if not brecha_b6 > 0:
        return 'ventaja_no_se_mantiene'
    if p < ALFA and diferencia < 0:
        return 'se_atenua'
    if p < ALFA and diferencia > 0:
        return 'se_acentua'
    return 'sin_cambio_detectable'


def bloque_convergencia(ag, S, res, paneles):
    import numpy as np
    import pandas as pd
    b = ag[ag.bloque == 'b8']
    if b.empty:
        return
    af, ra = _intra(ag, 'b8', 'convergence_10x2')
    orden = sorted(af.index)
    af, ra = af.loc[orden], ra.loc[orden]
    metr = ['utility_real', 'products_awarded', 'final_budget', 'reservation_price', 'late_stage_bidding_capacity',
            'early_award_concentration']
    D = pd.DataFrame({m: (af[m] - ra[m]).values for m in metr}, index=orden)
    N = len(D)
    D.to_csv(S.raiz / 'resultados' / 'convergencia_diferencias_por_replica.csv')
    rows, regs = [], []
    for n in [x for x in CHECKPOINTS_TABLA if x <= N] or [N]:
        m = D.iloc[:n].mean()
        rows.append([str(n), fmt(m['utility_real'], 4), fmt(m['products_awarded'], 4), fmt(m['final_budget'], 4),
                     fmt(m['reservation_price'], 4), fmt(m['late_stage_bidding_capacity'], 4)])
        regs.append(dict(n=n, **{k: float(v) for k, v in m.items()}))
    pd.DataFrame(regs).to_csv(S.raiz / 'resultados' / 'convergencia_checkpoints.csv', index=False)
    S.tabla('tablaS_convergencia.tex', 'Dense convergence benchmark.', 'tab:convergence_10000_v22', 'rrrrrr',
            ['Replications', '$\\Delta$ raw payoff', '$\\Delta$ products', '$\\Delta$ final budget', '$\\Delta$ reservation price',
             '$\\Delta$ late budget'], rows,
            nota='Cumulative means over replications (in seed order) of the within-replication difference between the affective agent and its '
                 'rational competitor. The payoff-index difference compares indices on different scales and is reported for traceability only.', tam='scriptsize')
    # K6: precisión con n = 500
    k6 = {}
    if N >= 1:
        n5 = min(N_K6, N)
        for m in ('products_awarded', 'late_stage_bidding_capacity'):
            ref = float(D[m].mean())                     # media con las 10.000: sólo descriptiva (cubre_media_N)
            media_n = float(D[m].iloc[:n5].mean())       # denominador: la misma muestra de 500 que da el semiancho
            ci = bootstrap_media(D[m].iloc[:n5].values, f'K6|{m}')[0.95]
            h = (ci[1] - ci[0]) / 2 / abs(media_n) if media_n else math.inf
            k6[m] = dict(n=n5, N=N, media_n=media_n, media_N=ref, ic95_n=ci, semiancho_relativo=h,
                         cubre_media_N=bool(ci[0] <= ref <= ci[1]), cumple=bool(h <= UMBRAL_PRECISION_K6))
            S.macro(['K', 'seis', m, 'semiancho'], f'{100 * h:.1f}')
            S.macro(['K', 'seis', m, 'mediaN'], fmt(ref, 3))
        res['K6_convergencia'] = dict(clase='cumple' if all(v['cumple'] for v in k6.values()) and N >= N_K6 else
                                      ('insuficiente_n' if N < N_K6 else 'no_cumple'), detalle=k6)
        S.macro(['K', 'seis', 'clase'], res['K6_convergencia']['clase'])
    figura_convergencia(D, S, paneles)


# ============================================================================ 6. figuras (tipografía Computer Modern)
def _matplotlib():
    import matplotlib
    matplotlib.use('pdf')
    import matplotlib.pyplot as plt
    tex = shutil.which('latex') or ('/Library/TeX/texbin/latex' if Path('/Library/TeX/texbin/latex').exists() else None)
    if tex and shutil.which('latex') is None:
        os.environ['PATH'] = str(Path(tex).parent) + os.pathsep + os.environ.get('PATH', '')
    if tex:
        plt.rcParams.update({'text.usetex': True, 'font.family': 'serif', 'font.serif': ['Computer Modern Roman']})
    else:
        plt.rcParams.update({'font.family': 'serif', 'font.serif': ['cmr10'], 'mathtext.fontset': 'cm',
                             'axes.formatter.use_mathtext': True})
    plt.rcParams.update({'font.size': 9, 'axes.labelsize': 9, 'legend.fontsize': 8, 'xtick.labelsize': 8,
                         'ytick.labelsize': 8, 'pdf.fonttype': 42})
    return plt, bool(tex)


def fuentes_pdf(ruta):
    data = Path(ruta).read_bytes()
    out = set(re.findall(rb'/BaseFont\s*/([A-Za-z0-9+\-_,]+)', data))
    for m in re.finditer(rb'stream\r?\n(.*?)endstream', data, re.S):
        try:
            out |= set(re.findall(rb'/BaseFont\s*/([A-Za-z0-9+\-_,]+)', zlib.decompress(m.group(1))))
        except Exception:
            pass
    nombres = sorted({x.decode().split('+')[-1] for x in out})
    prohibidas = [n for n in nombres if re.search(r'DejaVu|Helvetica|Arial|Liberation|Bitstream', n)]
    return nombres, prohibidas


def figura_trayectorias(t, S, sufijo=''):
    import numpy as np
    plt, _ = _matplotlib()
    fig, ax = plt.subplots(figsize=(5.6, 3.3))
    for c, etiq, est in [('rational_benchmark', 'Resource-preserving rational', '-'), ('full_affective', 'Full affective', '--')]:
        g = t[t.config == c].groupby('product_index')['remaining_budget'].agg(['mean', 'std', 'count']).reset_index()
        if g.empty:
            continue
        se = g['std'] / np.sqrt(g['count'])
        ax.plot(g['product_index'], g['mean'], est, marker='o', ms=3, color='black', lw=1, label=etiq)
        ax.fill_between(g['product_index'], g['mean'] - 1.96 * se, g['mean'] + 1.96 * se, color='0.6', alpha=0.25, lw=0)
    ax.set_xlabel('Product sequence'); ax.set_ylabel('Remaining budget')
    ax.legend(frameon=False)
    if S.prueba:
        ax.set_title('TEST RUN: do not interpret')
    fig.tight_layout()
    ruta = S.raiz / 'figuras' / f'figura_trayectorias_presupuesto{sufijo}.pdf'
    fig.savefig(ruta); plt.close(fig)
    S.figuras.append(str(ruta))


def figura_convergencia(D, S, paneles):
    import numpy as np
    plt, _ = _matplotlib()
    paneles = [p for p in paneles if p in D.columns]
    N = len(D)
    ns = [n for n in CHECKPOINTS_FIGURA if n <= N] or [N]
    fig, axs = plt.subplots(1, len(paneles), figsize=(2.6 * len(paneles) + 0.4, 2.8), squeeze=False)
    for ax, m in zip(axs[0], paneles):
        x = D[m].values
        med = [x[:n].mean() for n in ns]
        se = [x[:n].std(ddof=1) / math.sqrt(n) if n > 1 else 0 for n in ns]
        med, se = np.array(med), np.array(se)
        ax.plot(ns, med, color='black', lw=1, marker='o', ms=2)
        ax.fill_between(ns, med - 1.96 * se, med + 1.96 * se, color='0.6', alpha=0.3, lw=0)
        ax.axhline(x.mean(), ls='--', color='0.3', lw=0.8)
        ax.set_xscale('log'); ax.set_xlabel('Replications')
        ax.set_title('$\\Delta$ ' + ETIQ.get(m, m).lower(), fontsize=9)
    if S.prueba:
        fig.suptitle('TEST RUN: do not interpret')
    fig.tight_layout()
    ruta = S.raiz / 'figuras' / 'figura_convergencia.pdf'
    fig.savefig(ruta); plt.close(fig)
    S.figuras.append(str(ruta))


# ============================================================================ 7. orquestación de tablas
def cmd_tablas(a):
    import numpy as np
    import pandas as pd
    import scipy
    md = Path(a.metricas)
    ag = pd.read_csv(md / 'agentes.csv')
    if a.estricto and a.cmd == 'tables':       # en `all` ya lo comprobó cmd_metricas
        aplicar_estricto(ag, json.loads((md / 'controles_metricas.json').read_text()), json.loads((md / 'unidades.json').read_text()))
    pr = pd.read_csv(md / 'productos.csv')
    tr = pd.read_csv(md / 'trayectorias.csv')
    prueba = a.modo == 'test'
    S = Salida(a.salida, prueba)
    margenes = {}
    if a.margenes and Path(a.margenes).exists():
        margenes = json.loads(Path(a.margenes).read_text())['margins']
    res = dict(modo=a.modo, alfa=ALFA, b_boot=B_BOOT, semilla_boot=SEMILLA_BOOT, margenes=margenes,
               versiones=dict(python=sys.version.split()[0], numpy=np.__version__, pandas=pd.__version__, scipy=scipy.__version__),
               sha256_script=sha256(__file__), sha256_entradas={f: sha256(md / f) for f in ('agentes.csv', 'productos.csv', 'trayectorias.csv')},
               bloques_presentes=sorted(set(ag.bloque)))
    # márgenes recalculados desde el bloque 1 (deben coincidir con los de equivalence_margins.json)
    if not ag[ag.bloque == 'b1'].empty:
        fa, rb = _focal(ag, 'b1', 'full_affective'), _focal(ag, 'b1', 'rational_benchmark')
        com = fa.index.intersection(rb.index)
        rec = {m: FRACCION_MARGEN * abs(float((fa.loc[com, m] - rb.loc[com, m]).mean())) for m in METRICAS_K}
        res['margenes_desde_b1'] = rec
        if margenes:
            res['margenes_coinciden'] = all(abs(rec[m] - margenes[m]) <= 1e-9 * max(1, abs(margenes[m])) for m in METRICAS_K)
        else:
            margenes = rec
            res['margenes'] = rec
    bloque_nucleo(ag, pr, tr, S, res, 'b1')
    if not ag[ag.bloque == 'b1alt'].empty:
        bloque_cierre_alt(ag, pr, S, res, margenes)
    bloque_sensibilidad(ag, pr, S, res, margenes)
    bloque_heuristicas(ag, pr, S, res, margenes)
    k45 = {}
    for bl, arch, lab, cap in [('b4', 'tablaS_escala_50x10.tex', 'tab:scale_expansion_v6', 'Scale expansion with 50 products, 10 agents, and 500 replications.'),
                               ('b6', 'tablaS_escala_100x50.tex', 'tab:appendix_scale_v6', 'Appendix scale extension with 100 products, 50 agents, and 500 replications.')]:
        r = bloque_escala(ag, pr, S, res, bl, arch, lab, cap)
        if r:
            k45[bl] = r
    if 'b4' in k45:
        res['K4'] = k45['b4'][0]
        S.macro(['K', 'cuatro', 'clase'], res['K4']['clase'])
    if 'b6' in k45:
        res['K5'] = dict(k45['b6'][0])
        S.macro(['K', 'cinco', 'clase'], res['K5']['clase'])
        if 'b4' in k45:
            from scipy.stats import mannwhitneyu
            g4 = (k45['b4'][1]['cuota_afectiva'] - 0.5).dropna().values
            g6 = (k45['b6'][1]['cuota_afectiva'] - 0.5).dropna().values
            if len(g4) and len(g6):
                mw = mannwhitneyu(g6, g4, alternative='two-sided')
                d = float(g6.mean() - g4.mean())
                at = clase_atenuacion(float(mw.pvalue), float(g4.mean()), float(g6.mean()))
                res['K5']['atenuacion'] = dict(clase=at, U=float(mw.statistic), p=float(mw.pvalue), brecha_b4=float(g4.mean()),
                                               brecha_b6=float(g6.mean()), diferencia=d)
                S.macro(['K', 'cinco', 'atenuacion'], at)
                S.macro(['K', 'cinco', 'atenuacion', 'p'], fmt_p(float(mw.pvalue)))
        # K6(b): precisión con 500 réplicas en los bloques 4 y 6, en productos y presupuesto final (las cantidades de K4 y K5);
        # semiancho del IC 95 % / |media| de las mismas réplicas
    det = {bl: dict(semiancho_relativo=k45[bl][0]['semiancho_relativo'], n=k45[bl][0]['n_replicas'],
                    cumple=all(v <= UMBRAL_PRECISION_K6 for v in k45[bl][0]['semiancho_relativo'].values()) and k45[bl][0]['n_replicas'] >= N_K6)
           for bl in k45}
    if det:
        res['K6_escala'] = dict(clase='cumple' if all(v['cumple'] for v in det.values()) else 'no_cumple', detalle=det)
        S.macro(['K', 'seis', 'escala', 'clase'], res['K6_escala']['clase'])
        for bl, v in det.items():
            for k, h in v['semiancho_relativo'].items():
                S.macro(['K', 'seis', bl, k, 'semiancho'], f'{100 * h:.1f}')
    res['identidades'] = identidades(ag, pr, a.referencia)
    bloque_convergencia(ag, S, res, a.paneles_convergencia)
    # figuras: verificación de tipografía
    res['figuras'] = {}
    for f in S.figuras:
        nombres, prohibidas = fuentes_pdf(f)
        res['figuras'][Path(f).name] = dict(fuentes=nombres, fuentes_prohibidas=prohibidas)
    S.escribir_macros([f'modo={a.modo}', f"sha256 agentes.csv={res['sha256_entradas']['agentes.csv']}",
                       f"sha256 script={res['sha256_script']}"])
    (S.raiz / 'criterios_K.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=_json_default))
    resumen = {k: (v.get('clase') if isinstance(v, dict) else None) for k, v in res.items() if k.startswith('K')}
    print(json.dumps(dict(modo=a.modo, bloques=res['bloques_presentes'], criterios=resumen,
                          tablas=sorted(p.name for p in (S.raiz / 'tablas').glob('*.tex')),
                          figuras={k: v['fuentes_prohibidas'] for k, v in res['figuras'].items()},
                          macros=len(S.macros)), indent=1, ensure_ascii=False))


def identidades(ag, pr, referencia):
    """Comparaciones del bloque 1 con una tabla de referencia (opcional) y de A_max = 10 con el bloque 1."""
    import pandas as pd
    out = {}
    cols = ['initial_budget', 'final_budget', 'money_spent', 'utility', 'products_awarded', 'bid_frequency', 'average_bid_price',
            'average_bid_increment', 'reserve_price_mean', 'reserve_price_volatility', 'early_award_concentration',
            'late_stage_bidding_capacity', 'allocation_efficiency', 'budget_depletion_rate']
    def iguales(x, y):
        return (x == y) | (x.isna() & y.isna()) | ((x - y).abs() <= 1e-9 * pd.concat([x.abs(), y.abs()], axis=1).max(axis=1))
    b1 = ag[ag.bloque == 'b1']
    if referencia and Path(referencia).exists() and not b1.empty:
        of = pd.read_csv(referencia)
        m = b1.merge(of, left_on=['config', 'semilla', 'agent_id'], right_on=['spec', 'run', 'agent_id'], suffixes=('', '_of'))
        ok = pd.concat([iguales(m[c].astype(float), m[c + '_of'].astype(float)) for c in cols], axis=1).all(axis=1)
        out['bloque1_filas_iguales_a_la_referencia'] = f'{int(ok.sum())}/{len(m)}'
        out['bloque1_filas_de_la_referencia_cubiertas'] = f'{len(m)}/{len(of)}'
    a2 = ag[(ag.bloque == 'b2') & (ag.config == 'A_max_10')]
    fa = b1[b1.config == 'full_affective']
    if not a2.empty and not fa.empty:
        m = a2.merge(fa, on=['semilla', 'agent_id'], suffixes=('', '_b1'))
        ok = pd.concat([iguales(m[c].astype(float), m[c + '_b1'].astype(float)) for c in cols], axis=1).all(axis=1)
        sem = ok.groupby(m['semilla']).all()
        out['A_max_10_igual_a_full_affective_semillas'] = f'{int(sem.sum())}/{len(sem)}'
    return out


def _json_default(o):
    try:
        import numpy as np
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
    except Exception:
        pass
    return str(o)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['metrics', 'tables', 'all', 'replica'])
    ap.add_argument('--source', dest='fuente', nargs='+', help='results folder(s)')
    ap.add_argument('--out', dest='salida', required=True, help='output folder')
    ap.add_argument('--metrics', dest='metricas', help='output folder of `metrics` (for `tables`)')
    ap.add_argument('--map', dest='mapa', help='JSON file: folder name pattern -> block and configuration')
    ap.add_argument('--default-block', dest='bloque_por_defecto', default=None)
    ap.add_argument('--tmp', default=None, help='temporary folder to extract the traces')
    ap.add_argument('--hashes', action='store_true', help='record the SHA-256 of each trace file')
    ap.add_argument('--strict', dest='estricto', action='store_true', help='exit code 3 if there are errors, damaged batches, or '
                    'missing or repeated seeds with respect to the full design')
    ap.add_argument('--mode', dest='modo', choices=['full', 'test'], default='full')
    ap.add_argument('--margins', dest='margenes', default=str(Path(__file__).resolve().parent / 'equivalence_margins.json'))
    ap.add_argument('--convergence-panels', dest='paneles_convergencia', nargs='+', default=['products_awarded', 'late_stage_bidding_capacity'])
    ap.add_argument('--reference', dest='referencia', default=None, help='run_level.csv of another run, to compare block 1 with (optional)')
    ap.add_argument('--trajectories', dest='trayectorias', nargs='+', default=['b1', 'b1alt'], help='blocks whose trajectories are stored')
    ap.add_argument('--states', dest='estados'); ap.add_argument('--messages', dest='mensajes'); ap.add_argument('--block', dest='bloque')
    ap.add_argument('--config'); ap.add_argument('--seed', dest='semilla')
    a = ap.parse_args()
    if a.cmd in ('metrics', 'all') and not a.fuente:
        raise SystemExit('--source is required')
    if a.cmd == 'metrics':
        cmd_metricas(a)
    elif a.cmd == 'replica':
        cmd_replica(a)
    elif a.cmd == 'tables':
        if not a.metricas:
            raise SystemExit('--metrics is required')
        cmd_tablas(a)
    else:
        met = Path(a.salida) / 'metricas'
        a2 = argparse.Namespace(**vars(a)); a2.salida = str(met)
        cmd_metricas(a2)
        a.metricas = str(met)
        cmd_tablas(a)


if __name__ == '__main__':
    main()
