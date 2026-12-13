#!/usr/bin/env python3
"""Runs the simulation experiments.

Usage: python3 -I experiments/run_experiments.py <subcommand> ...   (see the README for a complete example)
Subcommands:
  prepare   copy the model to --work and link Cadmium and DESTimes next to it.
  test      build and run the unit tests (experiments/tests/unit_tests.cpp).
  build     build one binary per configuration of the block given in --config.
  run       run the replications in batches: simulate, process, compress and verify the traces, one replication at a
            time (the raw traces are deleted as soon as the compressed copy is verified). A finished batch is skipped,
            so an interrupted run can be resumed. Without --reps it runs the whole block and requires --full.
  collect   join the tables of all the finished batches under --out into --dest.
  check     consistency checks between configurations, on the tables written by `collect`.
  estimate  estimate the time of the whole set of experiments from the times recorded by `collect`.
  compare   compare, byte by byte, the traces of two runs of the same seeds.
--work holds the build and the raw traces: use a folder outside the repository and outside any synced folder.
File names, column names and most inner comments are in Spanish.
"""
import sys
sys.dont_write_bytecode = True
import argparse, datetime, hashlib, json, lzma, math, os, platform, re, shutil, subprocess, tarfile, time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent                      # experiments/
ARBOL = HERE.parent                                         # repository root: the model
MODELO = ('atomics', 'data_structures', 'input_data', 'top_model')   # with the makefile, all the simulator needs
TESTS = HERE / 'tests' / 'unit_tests.cpp'
INPUT_REL = Path('input_data') / 'initial_product_information_test.txt'
FLAGS_PLATAFORMA = '-include set'         # client.hpp uses std::set without including it
FLAG_FP = '-ffp-contract=off'             # no fused multiply-add: same arithmetic on arm64 and x86-64
NUM = r'(\S+)'


# =============================================================== utilidades
def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def arbol_files(root):
    """Files of the model under root: the makefile and the folders in MODELO."""
    root = Path(root)
    files = [root / 'makefile'] + [p for d in MODELO for p in (root / d).rglob('*')]
    return sorted(p for p in files if p.is_file() and p.name != '.DS_Store')


def arbol_hash(root):
    lines = [f'{p.relative_to(root).as_posix()}\t{sha256(p)}' for p in arbol_files(root)]
    return sha256_bytes('\n'.join(lines).encode()), lines


def ahora():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def run(cmd, cwd, env=None, timeout=1200):
    return subprocess.run(cmd, cwd=str(cwd), env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)


def compilador():
    try:
        return subprocess.run(['c++', '--version'], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.splitlines()[0]
    except Exception as e:  # pragma: no cover
        return f'unknown ({e})'


def maquina():
    import numpy, pandas
    return {'plataforma': platform.platform(), 'maquina': platform.machine(), 'python': platform.python_version(),
            'numpy': numpy.__version__, 'pandas': pandas.__version__, 'compilador': compilador(),
            'nucleos': os.cpu_count()}


def cargar_config(path):
    cfg = json.loads(Path(path).read_text())
    cfg['_sha256'] = sha256(path)
    cfg['_ruta'] = str(Path(path).resolve())
    return cfg


def proyecto(work):
    return Path(work) / 'proyecto' / 'DEVS-Models' / 'DEVS_Smart_Auction'


def semillas(conf, reps=None):
    ini, fin = conf['semillas']
    s = list(range(int(ini), int(fin) + 1))
    return s[:reps] if reps else s


def isystem(boost):
    return f' -isystem {boost}' if boost else ''             # without --boost: the headers of the system


def cflags_de(cfg, conf, boost):
    macros = ' '.join(f'-D{k}={v}' for k, v in conf['macros'].items())
    return f"{cfg['cflags_base']} {macros} {FLAGS_PLATAFORMA}{isystem(boost)} {FLAG_FP}"


# =============================================================== prepare and test
def cmd_prepare(a):
    work = Path(a.work); cadmium = Path(a.cadmium).resolve(); destimes = Path(a.destimes).resolve()
    for p in (cadmium / 'include' / 'cadmium', destimes / 'include' / 'NDTime.hpp'):
        if not p.exists():
            sys.exit(f'not found: {p}')
    root = work / 'proyecto'
    if root.exists():
        shutil.rmtree(root)
    (root / 'DEVS-Models').mkdir(parents=True)
    os.symlink(cadmium, root / 'cadmium')
    os.symlink(destimes, root / 'DESTimes')
    for p in arbol_files(ARBOL):
        dst = proyecto(work) / p.relative_to(ARBOL); dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
    h_src, _ = arbol_hash(ARBOL)
    h_dst, _ = arbol_hash(proyecto(work))
    info = {'fecha': ahora(), 'arbol_sha256': h_src, 'copia_sha256': h_dst, 'identicos': h_src == h_dst,
            'cadmium': str(cadmium), 'destimes': str(destimes)}
    (work / 'preparacion.json').write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))
    if h_src != h_dst:
        sys.exit('the copy of the model differs from the repository')


def cmd_test(a):
    work = Path(a.work); proj = proyecto(work); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    flags = f'-std=c++17 -O0 -Wall -Wextra {FLAGS_PLATAFORMA}{isystem(a.boost)} {FLAG_FP}'
    binp = work / 'unit_tests'
    cmd = ['c++'] + flags.split() + ['-I', '../../cadmium/include', '-I', '../../DESTimes/include', '-I', '.',
                                      str(TESTS), 'data_structures/message.cpp', '-o', str(binp)]
    t0 = time.time(); r = run(cmd, proj)
    log = [f'# {ahora()}  unit_tests.cpp SHA-256 {sha256(TESTS)}', '$ ' + ' '.join(cmd), f'rc={r.returncode} ({time.time()-t0:.1f} s)']
    if r.returncode != 0:
        log.append(r.stdout[-4000:])
        (out / 'unit_tests.log').write_text('\n'.join(log)); sys.exit('the unit tests do not build (see unit_tests.log)')
    env = os.environ.copy(); env.pop('SMART_SEED', None)
    p = run([str(binp)], work, env=env)
    log += [p.stdout, f'rc={p.returncode}']
    (out / 'unit_tests.log').write_text('\n'.join(log))
    resumen = [l for l in p.stdout.splitlines() if l.startswith('TESTS:') or l.startswith('[FAIL]')]
    print('\n'.join(resumen))
    if p.returncode != 0:
        sys.exit(1)


# =============================================================== build
def cmd_build(a):
    cfg = cargar_config(a.config); work = Path(a.work); proj = proyecto(work)
    h_arbol, _ = arbol_hash(ARBOL)
    h_proj, _ = arbol_hash(proj)
    if h_arbol != h_proj:
        sys.exit('the copy of the model in --work differs from the repository: run `prepare`')
    for conf in cfg['configuraciones']:
        if a.only and conf['id'] not in a.only.split(','):
            continue
        dest = work / 'bins' / cfg['bloque'] / conf['id']; dest.mkdir(parents=True, exist_ok=True)
        cflags = cflags_de(cfg, conf, a.boost)
        meta_p = dest / 'compilacion.json'
        if meta_p.exists() and (dest / 'ABP').exists():
            m = json.loads(meta_p.read_text())
            if m['cflags'] == cflags and m['arbol_sha256'] == h_arbol and m['binario_sha256'] == sha256(dest / 'ABP'):
                print(f"{cfg['bloque']}/{conf['id']}: already built ({m['binario_sha256'][:16]})"); continue
        env = os.environ.copy(); env['ZERO_AR_DATE'] = '1'   # ld64: sin fechas en las referencias de depuración
        t0 = time.time()
        r1 = run(['make', 'clean'], proj, env=env)
        r2 = run(['make', f'CFLAGS={cflags}', 'all'], proj, env=env)
        (dest / 'compilacion.log').write_text(f'$ make clean (rc={r1.returncode})\n$ make CFLAGS="{cflags}" all (rc={r2.returncode})\n{r2.stdout}')
        if r2.returncode != 0:
            print(r2.stdout[-3000:]); sys.exit(f"build failed: {conf['id']}")
        shutil.copy2(proj / 'bin' / 'ABP', dest / 'ABP')
        m = {'bloque': cfg['bloque'], 'config': conf['id'], 'cflags': cflags, 'arbol_sha256': h_arbol,
             'binario_sha256': sha256(dest / 'ABP'), 'segundos': round(time.time() - t0, 2), 'compilador': compilador(),
             'config_sha256': cfg['_sha256'], 'fecha': ahora()}
        meta_p.write_text(json.dumps(m, indent=1))
        print(f"{cfg['bloque']}/{conf['id']}: built in {m['segundos']} s; binary {m['binario_sha256'][:16]}")


# =============================================================== lectura de trazas
TIME_RE = re.compile(r'^(\d+):(\d\d):(\d\d):(\d\d\d)\s*$')
STATE_RE = re.compile(
    r'State for model ([A-Za-z]+)_(\d+) is\s+IdAgent:\s+(\d+)\s+\| Wait Next Product:\s+(true|false)\s+\| TotalBudget:\s+' + NUM +
    r'\s+\| Utility:\s+' + NUM + r'\s+\| N:\s+(\d+)\s+\| Anxiety:\s+' + NUM + r'\s+\| Frustration:\s+' + NUM +
    r'\s+\| Purchased:\s+\[([^\]]*)\].*?ReservePrice for Current Product:\s+(?:\[ ID Product N°(\d+) :\s*' + NUM +
    r' \]\s*)?(?:\[ Alpha N°(\d+) :\s*' + NUM + r' \]\s*)?\| UtilityReal:\s+' + NUM)
BID_RE = re.compile(r'ClientID:\s*(\d+)\s+ProductID:\s*(\d+)\s+Price Proposal:\s*([-+\deE\.]+)\s+Decision:\s*(\d+)')
FINAL_RE = re.compile(r'ProductID:\s*(\d+)\s+WinnerID:\s*(\d+)\s+Best Price:\s*([-+\deE\.]+)\s+Initial Price:\s*([-+\deE\.]+)\s+N° Round:\s*(\d+)')
ROUND_RE = re.compile(r'ProductID:\s*(\d+)\s+Best Price:\s*([-+\deE\.]+)\s+N° Round:\s*(\d+)')
HEUR_RE = re.compile(r'^HEUR;(.*)$')
ALT_RE = re.compile(r'^CIERRE_ALT;(.*)$')
ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')


def t_ms(m):
    return ((int(m.group(1)) * 60 + int(m.group(2))) * 60 + int(m.group(3))) * 1000 + int(m.group(4))


def kv(s):
    return dict(x.split('=', 1) for x in s.split(';'))


def leer_estados(path):
    """Filas de estado de los agentes, en orden de archivo: dict con presupuesto, utilidad, emociones, compras y precio de reserva."""
    rows = []; cur = None; cur_ms = None; orden_ok = True; prev_ms = -1
    with open(path, errors='ignore') as f:
        for line in f:
            c = line[:1]
            if c.isdigit():
                m = TIME_RE.match(line)
                if m:
                    cur = line.strip(); cur_ms = t_ms(m)
                    if cur_ms < prev_ms: orden_ok = False
                    prev_ms = cur_ms
                    continue
            if 'IdAgent' not in line:
                continue
            m = STATE_RE.search(line)
            if not m:
                raise ValueError(f'unrecognized state line in {path}: {line[:200]}')
            typ, model_id, agent_id, wait, budget, util, n, anx, frus, purch, prod_id, reserve, alpha_id, alpha, ureal = m.groups()
            purch = purch.strip()
            rows.append({'time': cur, 'ms': cur_ms, 'model_type': typ.capitalize(), 'agent_id': int(agent_id),
                         'wait_next_product': wait == 'true', 'budget': float(budget), 'utility': float(util), 'N': int(n),
                         'anxiety': float(anx), 'frustration': float(frus),
                         'purchased_list': [int(x) for x in purch.split(',') if x.strip() != ''] if purch else [],
                         'current_product_id': int(prod_id) if prod_id else math.nan,
                         'reserve_price': float(reserve) if reserve else math.nan,
                         'alpha': float(alpha) if alpha else math.nan, 'utility_real': float(ureal)})
    return rows, orden_ok


def leer_mensajes(path):
    bids = []; finals = []; rounds = []; cur = None; cur_ms = None; orden_ok = True; prev_ms = -1
    with open(path, errors='ignore') as f:
        for line in f:
            c = line[:1]
            if c.isdigit():
                m = TIME_RE.match(line)
                if m:
                    cur = line.strip(); cur_ms = t_ms(m)
                    if cur_ms < prev_ms: orden_ok = False
                    prev_ms = cur_ms
                    continue
            if 'generated by model' not in line or 'input_reader' in line:
                continue
            if 'ClientID' in line:
                for m in BID_RE.finditer(line):
                    bids.append({'time': cur, 'ms': cur_ms, 'client_id': int(m.group(1)), 'product_id': int(m.group(2)),
                                 'price_proposal': float(m.group(3)), 'decision': int(m.group(4))})
            elif 'WinnerID' in line:
                for m in FINAL_RE.finditer(line):
                    finals.append({'time': cur, 'ms': cur_ms, 'product_id': int(m.group(1)), 'winner_id': int(m.group(2)),
                                   'best_price': float(m.group(3)), 'initial_price': float(m.group(4)), 'number_round': int(m.group(5))})
            else:
                for m in ROUND_RE.finditer(line):
                    rounds.append({'time': cur, 'ms': cur_ms, 'product_id': int(m.group(1)), 'best_price': float(m.group(2)),
                                   'round': int(m.group(3))})
    return bids, finals, rounds, orden_ok


def leer_stdout(path):
    heur = []; alt = []; otras = 0
    if path.exists():
        for line in path.read_text(errors='ignore').splitlines():
            line = ANSI_RE.sub('', line)          # Cadmium escribe un reinicio de color ANSI ("\x1b[0m") al terminar
            m = HEUR_RE.match(line)
            if m:
                heur.append(kv(m.group(1))); continue
            m = ALT_RE.match(line)
            if m:
                alt.append(kv(m.group(1))); continue
            if line.strip():
                otras += 1
    return heur, alt, otras


# =============================================================== flujos aleatorios recomputados en Python
class MT32:
    """std::mt19937(seed) recomputado con numpy (RandomState usa init_genrand, igual que std::mt19937)."""
    def __init__(self, seed):
        import numpy as np
        self.rs = np.random.RandomState(seed % (2 ** 32))

    def next(self):
        return int(self.rs.randint(0, 2 ** 32, dtype='uint64'))


def u_float32(raw):
    import numpy as np
    u = np.float32(raw) / np.float32(4294967296.0)
    if u >= np.float32(1.0):
        u = np.nextafter(np.float32(1.0), np.float32(0.0))
    return np.float32(u)


def uid_libstdcxx(g, a, b):
    rng = (b - a + 1) & 0xFFFFFFFF
    product = g.next() * rng; low = product & 0xFFFFFFFF
    if low < rng:
        thr = ((-rng) & 0xFFFFFFFF) % rng
        while low < thr:
            product = g.next() * rng; low = product & 0xFFFFFFFF
    return (product >> 32) + a


# =============================================================== métricas por agente y réplica
def resumen_replica(states, bids, product_count, spec, run, etiquetas):
    """Métricas por agente (run_level) de una réplica."""
    import numpy as np, pandas as pd
    st = pd.DataFrame(states)
    st['products_awarded_so_far'] = st['purchased_list'].apply(sum)
    bd = pd.DataFrame(bids) if bids else pd.DataFrame(columns=['time', 'client_id', 'product_id', 'price_proposal', 'decision'])
    out = []
    for agent_id, g in st.groupby('agent_id'):
        comp = g[g['N'] > 0].sort_values(['N', 'time']).drop_duplicates('N', keep='first')
        init = g.sort_values('time').iloc[0]
        last = g.sort_values(['N', 'time']).iloc[-1]
        if not comp.empty:
            last = comp.sort_values('N').iloc[-1]
        p_list = last['purchased_list'] if isinstance(last['purchased_list'], list) else []
        awarded = sum(p_list)
        spent = float(init['budget']) - float(last['budget'])
        half = max(1, product_count // 2)
        early = sum(p_list[:half]) / awarded if awarded > 0 else 0.0
        threshold = max(1, math.ceil(0.8 * product_count))
        late_row = comp[comp['N'] >= threshold]
        late_budget = float(late_row.iloc[0]['budget']) if not late_row.empty else float(last['budget'])
        bdf = bd[bd['client_id'] == agent_id] if not bd.empty else pd.DataFrame()
        positive_bids = bdf[(bdf.get('decision', 0) == 1) & (bdf.get('product_id', 0) > 0)] if not bdf.empty else pd.DataFrame()
        bid_freq = len(positive_bids) / product_count
        avg_bid_prop = positive_bids['price_proposal'].mean() if len(positive_bids) > 0 else 0.0
        if len(positive_bids) > 0:
            diffs = positive_bids.sort_values(['product_id', 'time']).groupby('product_id')['price_proposal'].diff()
            avg_bid_increment = diffs[diffs > 0].mean()
            avg_bid_increment = 0.0 if pd.isna(avg_bid_increment) else float(avg_bid_increment)
        else:
            avg_bid_increment = 0.0
        reserve_vol = comp['reserve_price'].std(ddof=1) if comp['reserve_price'].notna().sum() > 1 else 0.0
        model_type = last['model_type']
        treatment = etiquetas.get(str(int(agent_id)), model_type)
        out.append({'spec': spec, 'run': run, 'agent_id': int(agent_id), 'model_type': model_type, 'treatment': treatment,
                    'initial_budget': float(init['budget']), 'final_budget': float(last['budget']), 'money_spent': spent,
                    'utility': float(last['utility']), 'products_awarded': awarded, 'bid_frequency': bid_freq,
                    'average_bid_price': avg_bid_prop, 'average_bid_increment': avg_bid_increment,
                    'reserve_price_mean': comp['reserve_price'].mean() if not comp.empty else np.nan,
                    'reservation_price': comp['reserve_price'].mean() if not comp.empty else np.nan,
                    'reserve_price_volatility': reserve_vol, 'early_award_concentration': early,
                    'late_stage_bidding_capacity': late_budget,
                    'allocation_efficiency': float(last['utility']) / spent if spent > 0 else 0.0,
                    'budget_depletion_rate': spent / product_count,
                    'utility_real': float(last['utility_real'])})
    return out


# =============================================================== plan fijo: precio de reserva esperado
def round_to_f32(x, n=3):
    """roundTo de atomics/functions.hpp, en float32."""
    import numpy as np
    f32 = np.float32
    x = f32(x)
    if x != x: return x
    if x == 0: return f32(0)
    d = np.ceil(np.log10(np.abs(x)))
    mag = f32(10.0 ** (n - int(d)))
    y = f32(x * mag); r = f32(math.floor(float(abs(y)) + 0.5)) * (f32(1) if y > 0 else f32(-1))   # round(): mitades hacia afuera
    res = f32(r / mag)
    return f32(0) if abs(res) < f32(1e-4) else res


def precio_plan_fijo(alfa, m, alfas_despues, Y, suma_log):
    """Ecuación (12) con peso m. Devuelve (precio en float32, suma coherente). El denominador del registro se exige
    igual al recomputado salvo el orden de la suma en float (2e-6 relativo)."""
    import numpy as np
    f32 = np.float32
    num = f32(f32(alfa) * f32(m)); tot = num
    for x in alfas_despues: tot = f32(tot + f32(x))
    coherente = abs(float(tot) - float(suma_log)) <= 2e-6 * max(float(tot), 1e-6)
    with np.errstate(all='ignore'):
        return round_to_f32(f32(f32(num / f32(suma_log)) * f32(Y))), coherente


# =============================================================== tablas por producto y por agente-producto, invariantes
def procesar_replica(states, bids, finals, rounds, heur, alt, ctx):
    """Devuelve (productos, agente_producto, invariantes, exceso) para una réplica.
    ctx: bloque, config, seed, product_count, cierre_alt (bool), heur_offset, alt_offset, theta, pesos."""
    import numpy as np
    f32 = np.float32
    seed = ctx['seed']; n = ctx['product_count']
    inv = defaultdict(lambda: [0, 0])          # nombre -> [chequeos, fallas]

    def chk(nombre, ok):
        inv[nombre][0] += 1
        if not ok: inv[nombre][1] += 1

    rounds_by_p = defaultdict(list)
    for r in rounds: rounds_by_p[r['product_id']].append(r)
    bids_by_p = defaultdict(list)
    for b in bids:
        if b['product_id'] > 0: bids_by_p[b['product_id']].append(b)
    # Índices por agente (una pasada): tipo, primera fila con cada N, filas por producto en curso
    model_of = {}; first_by_N = defaultdict(dict); rows_by_cp = defaultdict(lambda: defaultdict(list)); first_row = {}; last_row = {}
    for s in states:
        a2 = s['agent_id']
        model_of.setdefault(a2, s['model_type']); first_row.setdefault(a2, s); last_row[a2] = s
        first_by_N[a2].setdefault(s['N'], s)
        cp = s['current_product_id']
        if cp == cp:  # no NaN
            rows_by_cp[a2][int(cp)].append(s)
    agents = sorted(model_of)
    heur_by = {(int(h['agente']), int(h['producto'])): h for h in heur}
    alt_by = {int(x['producto']): x for x in alt}

    chk('I1_finales_igual_a_productos', len(finals) == n and len({f['product_id'] for f in finals}) == n)
    productos = []; agprod = []
    budget_paid = defaultdict(float)
    g_heur = {}; g_alt = None
    for k, fr in enumerate(finals, start=1):
        P = fr['product_id']
        prices = [fr['initial_price']] + [r['best_price'] for r in rounds_by_p[P]]
        bl = bids_by_p[P]
        times = []
        for b in bl:
            if not times or times[-1] != b['ms']: times.append(b['ms'])
        idx = {t: i for i, t in enumerate(times)}
        acc = [0] * len(times); dec_by = defaultdict(dict)
        for b in bl:
            i = idx[b['ms']]; acc[i] += b['decision']; dec_by[b['client_id']][i] = b
        n_sub = len(rounds_by_p[P]); w = fr['winner_id']
        t_ann = (times[0] - 5000) if times else fr['ms']   # los agentes responden 5 s después del anuncio
        chk('I2_rondas_coherentes', len(times) == n_sub + 1 and all(len(dec_by[a2]) == len(times) for a2 in agents))
        chk('I3_reloj_creciente', all(prices[i] < prices[i + 1] for i in range(len(prices) - 1)))
        acc_last = acc[-1] if acc else -1
        if n_sub == 0 and w != 0: tipo = 'vendido_sin_subir'
        elif n_sub >= 1 and w != 0 and acc_last == 1: tipo = 'vendido_tras_subir'
        elif n_sub == 0 and w == 0: tipo = 'sin_venta_inicial'
        elif n_sub >= 1 and w == 0: tipo = 'sin_venta_salida_simultanea'
        elif n_sub >= 1 and w != 0 and acc_last == 0: tipo = 'sorteo_cierre_alt'
        else: tipo = 'otro'
        chk('I4_tipo_de_cierre_reconocido', tipo != 'otro')
        # Un ganador como máximo, coherente con las compras registradas por los agentes
        compradores = []
        for a2 in agents:
            post = first_by_N[a2].get(k)
            if post is not None and len(post['purchased_list']) >= k and post['purchased_list'][k - 1] == 1:
                compradores.append(a2)
        chk('I5_a_lo_sumo_un_ganador', len(compradores) <= 1 and (compradores == ([w] if w != 0 else [])))
        if w != 0:
            budget_paid[w] += fr['best_price']
            last_acc = max((i for i, b in dec_by[w].items() if b['decision'] == 1), default=None)
            chk('I6_precio_ganador_es_su_ultima_aceptacion',
                last_acc is not None and f32(dec_by[w][last_acc]['price_proposal']) == f32(fr['best_price']))
        # Regla de cierre según el binario
        if ctx['cierre_alt']:
            if tipo == 'sin_venta_salida_simultanea':
                ok = False
            elif tipo == 'sorteo_cierre_alt' or P in alt_by:
                x = alt_by.get(P)
                ok = x is not None and tipo == 'sorteo_cierre_alt' and len(acc) >= 2 and acc[-2] >= 2
                if ok:
                    cands = [b['client_id'] for b in bl if idx[b['ms']] == len(acc) - 2 and b['decision'] == 1]
                    if g_alt is None: g_alt = MT32(seed + ctx['alt_offset'])
                    kk = uid_libstdcxx(g_alt, 0, len(cands) - 1)
                    ok = (x['candidatos'] == ','.join(map(str, cands)) and int(x['k']) == kk and int(x['ganador']) == cands[kk] == w
                          and f32(float(x['precio'])) == f32(prices[-2]) == f32(fr['best_price']))
            else:
                ok = True
        else:
            ok = tipo != 'sorteo_cierre_alt' and P not in alt_by
        chk('I7_regla_de_cierre_segun_binario', ok)
        productos.append({'bloque': ctx['bloque'], 'config': ctx['config'], 'seed': seed, 'k': k, 'product_id': P,
                          'initial_price': fr['initial_price'], 'final_price': fr['best_price'], 'winner_id': w,
                          'number_round': fr['number_round'], 'n_subidas': n_sub,
                          'aceptaciones_por_ronda': '|'.join(map(str, acc)), 'tipo_cierre': tipo,
                          'precios_reloj': '|'.join(f'{p:g}' for p in prices)})
        # Agente-producto
        for a2 in agents:
            cand = [s for s in rows_by_cp[a2].get(P, []) if s['ms'] >= t_ann]
            ann = cand[0] if cand else None
            post = first_by_N[a2].get(k)
            durante = [s for s in cand if s['N'] == k - 1]
            d = dec_by[a2]
            nacc = sum(b['decision'] for b in d.values())
            iacc = [i for i, b in d.items() if b['decision'] == 1]
            irej = [i for i, b in d.items() if b['decision'] == 0]
            mt = model_of[a2]
            # Regla de decisión: acepta si y sólo si c <= umbral
            if mt in ('Rational', 'Affective'):
                umbral = ann['reserve_price'] if ann is not None else math.nan
                ok = ann is not None and len(d) == len(times) and all((b['decision'] == 1) == bool(f32(prices[i]) <= f32(umbral)) for i, b in d.items())
                chk('I8_decision_igual_c_menor_igual_precio_reserva', ok)
            else:
                h = heur_by.get((a2, P))
                ok = h is not None and ann is not None
                umbral = math.nan
                if ok:
                    umbral = float(h['umbral'])
                    ok = all((b['decision'] == 1) == bool(f32(prices[i]) <= f32(umbral)) for i, b in d.items())
                    pR = f32(float(h['pR'])); Y = f32(float(h['Y'])); H = min(pR, Y); c0 = f32(float(h['c0']))   # plan fijo: H no se usa (acepta c <= p)
                    ok = ok and pR == f32(ann['reserve_price']) and abs(float(Y) - ann['budget']) <= 1e-3 * max(1.0, abs(ann['budget']))
                    ok = ok and c0 == f32(prices[0])
                    if mt == 'Shading':
                        ok = ok and f32(umbral) == f32(f32(ctx['theta']) * H)
                    elif mt == 'Random':
                        if a2 not in g_heur: g_heur[a2] = MT32(seed + ctx['heur_offset'])
                        u = u_float32(g_heur[a2].next())
                        exp = f32(-1.0) if H < c0 else f32(min(max(f32(u * f32(H - c0)) + c0, c0), H))
                        ok = ok and f32(float(h['u'])) == u and f32(umbral) == exp
                    elif mt == 'Planfijo':
                        despues = [rows_by_cp[a2][f['product_id']][0]['alpha'] for f in finals[k:]]
                        exp, coh = precio_plan_fijo(ann['alpha'], ctx['pesos'][k - 1], despues, float(h['Y']), float(h['suma']))
                        ok = (ok and h['tipo'] == 'plan_fijo' and int(h['k']) == k and f32(float(h['m'])) == f32(ctx['pesos'][k - 1])
                              and coh and f32(umbral) == pR == exp)
                chk('I9_heuristica_umbral_y_decision', ok)
            agprod.append({'bloque': ctx['bloque'], 'config': ctx['config'], 'seed': seed, 'agent_id': a2, 'model_type': mt,
                           'k': k, 'product_id': P,
                           'presupuesto_antes': ann['budget'] if ann else math.nan,
                           'precio_reserva': ann['reserve_price'] if ann else math.nan,
                           'alpha': ann['alpha'] if ann else math.nan, 'umbral': umbral,
                           'aceptaciones': nacc,
                           'ultimo_precio_aceptado': prices[max(iacc)] if iacc else math.nan,
                           'primer_precio_rechazado': prices[min(irej)] if irej else math.nan,
                           'gano': int(w == a2), 'precio_pagado': fr['best_price'] if w == a2 else 0.0,
                           'presupuesto_despues': post['budget'] if post else math.nan,
                           'utilidad_escalada_despues': post['utility'] if post else math.nan,
                           'utilidad_real_despues': post['utility_real'] if post else math.nan,
                           'ansiedad_max': max((s['anxiety'] for s in durante), default=math.nan),
                           'frustracion_despues': post['frustration'] if post else math.nan})
    # Conservación del presupuesto y exceso de gasto por el redondeo del precio de reserva
    exceso = 0.0
    for a2 in agents:
        ini = first_row[a2]['budget']
        fin = first_by_N[a2].get(n, last_row[a2])['budget']
        chk('I10_conservacion_presupuesto', abs(ini - budget_paid[a2] - fin) <= 0.01)
        exceso = max(exceso, -fin)
    exp_heur = n * sum(1 for a2 in agents if model_of[a2] in ('Shading', 'Random', 'Planfijo'))
    chk('I11_una_linea_HEUR_por_anuncio', len(heur) == exp_heur)
    if not ctx['cierre_alt']:
        chk('I12_sin_lineas_CIERRE_ALT_sin_macro', len(alt) == 0)
    return productos, agprod, inv, exceso


# =============================================================== run
def correr_replica(binp, run_dir, conf, cfg, seed, input_file):
    case = 2 if (conf['a'] > 1 or conf['r'] > 1) else 1
    cdir = run_dir / 'casos_de_estudio' / f'caso_de_estudio_{case}'
    for sub in ('messages', 'states'):
        (cdir / sub).mkdir(parents=True, exist_ok=True)
    (run_dir / 'bin').mkdir(parents=True, exist_ok=True)
    (run_dir / 'stdout').mkdir(parents=True, exist_ok=True)
    env = os.environ.copy(); env['SMART_SEED'] = str(seed); env['SMART_PRODUCT_COUNT'] = str(cfg['product_count'])
    cmd = [str(binp), '-a', str(conf['a']), '-r', str(conf['r']), '-l', str(cfg['pmin']), '-u', str(cfg['pmax']), str(input_file), str(seed)]
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(run_dir / 'bin'), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=1800)
    secs = time.time() - t0
    sp = run_dir / 'stdout' / f'ABP_stdout_{seed}.txt'
    sp.write_bytes(p.stdout)
    files = {'states': cdir / 'states' / f'ABP_output_state_{seed}.csv',
             'messages': cdir / 'messages' / f'ABP_output_messages_{seed}.csv', 'stdout': sp}
    return p.returncode, p.stderr.decode(errors='ignore'), secs, files, cmd


def comprimir_y_verificar(src, dst):
    raw = src.read_bytes(); h_raw = sha256_bytes(raw)
    comp = lzma.compress(raw, preset=6)
    dst.write_bytes(comp)
    back = lzma.decompress(dst.read_bytes())
    return {'bytes': len(raw), 'sha256': h_raw, 'xz_bytes': len(comp), 'xz_sha256': sha256_bytes(comp),
            'verificado': sha256_bytes(back) == h_raw}


def escribir_csv(rows, path, columns=None):
    import pandas as pd
    df = pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns or [])
    if str(path).endswith('.gz'):   # gzip con fecha 0: el mismo contenido da el mismo SHA-256
        df.to_csv(path, index=False, compression={'method': 'gzip', 'mtime': 0})
    else:
        df.to_csv(path, index=False)
    return len(df)


def cmd_run(a):
    cfg = cargar_config(a.config); work = Path(a.work); out = Path(a.out)
    if not a.reps and not a.full:
        sys.exit('Without --reps this runs the whole block: add --full to confirm.')
    h_arbol, _ = arbol_hash(ARBOL)
    input_file = proyecto(work) / INPUT_REL
    if sha256(input_file) != sha256(ARBOL / INPUT_REL):
        sys.exit('the input file in --work differs from the repository: run `prepare`')
    blo = out / cfg['bloque']; blo.mkdir(parents=True, exist_ok=True)
    lote = a.batch or cfg.get('lote', 100)
    resumen = {'bloque': cfg['bloque'], 'config_sha256': cfg['_sha256'], 'config_ruta': cfg['_ruta'], 'arbol_sha256': h_arbol,
               'maquina': maquina(), 'inicio': ahora(), 'modo': 'full' if a.full else f'{a.reps} replications per configuration',
               'configuraciones': {}}
    for conf in cfg['configuraciones']:
        if a.only and conf['id'] not in a.only.split(','):
            continue
        bdir = work / 'bins' / cfg['bloque'] / conf['id']
        meta = json.loads((bdir / 'compilacion.json').read_text())
        binp = bdir / 'ABP'
        if meta['arbol_sha256'] != h_arbol or meta['cflags'] != cflags_de(cfg, conf, a.boost) or sha256(binp) != meta['binario_sha256']:
            sys.exit(f"the binary of {conf['id']} is out of date: run `build`")
        seeds = semillas(conf, a.reps)
        lotes = [seeds[i:i + lote] for i in range(0, len(seeds), lote)]
        cdir = blo / conf['id']; cdir.mkdir(parents=True, exist_ok=True)
        etiquetas = conf.get('tratamiento', {})
        ctx0 = {'bloque': cfg['bloque'], 'config': conf['id'], 'product_count': cfg['product_count'],
                'cierre_alt': str(conf['macros'].get('SMART_CIERRE_ALT', '0')) not in ('0', ''),
                'heur_offset': int(str(conf['macros'].get('HEUR_RANDOM_SEED_OFFSET', '1299709')).rstrip('uU')),
                'alt_offset': int(str(conf['macros'].get('CIERRE_ALT_SEED_OFFSET', '15485863')).rstrip('uU')),
                'theta': float(str(conf['macros'].get('HEUR_SHADING_THETA', '0.85f')).rstrip('fF')),
                'pesos': conf.get('pesos_plan_fijo')}
        rc_conf = {'binario_sha256': meta['binario_sha256'], 'cflags': meta['cflags'], 'lotes': [], 'replicas': 0}
        for L in lotes:
            nombre = f'lote_{L[0]}_{L[-1]}'
            final = cdir / nombre
            if (final / 'COMPLETO.json').exists():
                c = json.loads((final / 'COMPLETO.json').read_text())
                if c['binario_sha256'] == meta['binario_sha256'] and all(sha256(final / k) == v for k, v in c['archivos'].items()):
                    print(f"{cfg['bloque']}/{conf['id']}/{nombre}: finished, skipped")
                    rc_conf['lotes'].append(nombre); rc_conf['replicas'] += len(L); continue
                sys.exit(f'{final} exists but does not verify: check it by hand (it is not overwritten)')
            wl = work / 'lotes' / cfg['bloque'] / conf['id'] / nombre
            if wl.exists(): shutil.rmtree(wl)
            (wl / 'xz').mkdir(parents=True)
            run_dir = work / 'runs' / cfg['bloque'] / conf['id']
            R_run = []; R_prod = []; R_ap = []; R_inv = []; manif = []
            t_lote = time.time()
            for seed in L:
                rc, err, secs, files, cmd = correr_replica(binp, run_dir, conf, cfg, seed, input_file)
                if rc != 0:
                    sys.exit(f"run failed: {conf['id']} seed {seed} rc={rc}: {err[-2000:]}")
                t1 = time.time()
                states, ok_t1 = leer_estados(files['states'])
                bids, finals, rounds, ok_t2 = leer_mensajes(files['messages'])
                heur, alt, otras = leer_stdout(files['stdout'])
                ctx = dict(ctx0, seed=seed)
                rl = resumen_replica(states, bids, cfg['product_count'], conf['id'], seed, etiquetas)
                for r in rl: r.update({'bloque': cfg['bloque'], 'config': conf['id'], 'seed': seed,
                                       'product_count': cfg['product_count'], 'n_agentes': conf['a'] + conf['r']})
                prods, ap, inv, exceso = procesar_replica(states, bids, finals, rounds, heur, alt, ctx)
                inv['I13_tiempos_en_orden'] = [1, 0 if (ok_t1 and ok_t2) else 1]
                inv['I14_stdout_sin_lineas_extranas'] = [1, 0 if otras == 0 else 1]
                t2 = time.time()
                if a.export_raw:
                    ed = Path(a.export_raw) / 'raw_traces' / conf['id']
                    for sub, key in (('states', 'states'), ('messages', 'messages')):
                        (ed / sub).mkdir(parents=True, exist_ok=True)
                        shutil.copy2(files[key], ed / sub / files[key].name)
                xzinfo = {}
                (wl / 'xz' / str(seed)).mkdir()
                for key, fp in files.items():
                    xzinfo[key] = comprimir_y_verificar(fp, wl / 'xz' / str(seed) / (fp.name + '.xz'))
                if not all(v['verificado'] for v in xzinfo.values()):
                    sys.exit(f'compression does not verify: {conf["id"]} seed {seed}')
                for fp in files.values():
                    fp.unlink()
                t3 = time.time()
                fallas = sum(v[1] for v in inv.values())
                R_run += rl; R_prod += prods; R_ap += ap
                R_inv.append({'bloque': cfg['bloque'], 'config': conf['id'], 'seed': seed, 'exceso_redondeo': exceso,
                              'chequeos': sum(v[0] for v in inv.values()), 'fallas': fallas,
                              **{f'{k}_chequeos': v[0] for k, v in sorted(inv.items())}, **{f'{k}_fallas': v[1] for k, v in sorted(inv.items())}})
                manif.append({'bloque': cfg['bloque'], 'config': conf['id'], 'seed': seed, 'fecha': ahora(),
                              'cmd': ' '.join(cmd[1:]), 'env': {'SMART_SEED': str(seed), 'SMART_PRODUCT_COUNT': str(cfg['product_count'])},
                              'binario_sha256': meta['binario_sha256'], 'arbol_sha256': h_arbol, 'config_sha256': cfg['_sha256'],
                              'rc': rc, 'stderr': err[-500:], 'segundos_simulacion': round(secs, 4),
                              'segundos_proceso': round(t2 - t1, 4), 'segundos_compresion': round(t3 - t2, 4),
                              'crudos': xzinfo, 'invariantes_chequeos': sum(v[0] for v in inv.values()), 'invariantes_fallas': fallas,
                              'exceso_redondeo': exceso})
                if fallas and a.stop_on_failure:
                    sys.exit(f"failed invariants in {conf['id']} seed {seed}: {dict((k, v) for k, v in inv.items() if v[1])}")
            # Cierre del lote: tablas, tar de trazas comprimidas, verificación, copia a --out
            escribir_csv(R_run, wl / 'run_level.csv.gz')
            escribir_csv(R_prod, wl / 'productos.csv.gz')
            escribir_csv(R_ap, wl / 'agente_producto.csv.gz')
            escribir_csv(R_inv, wl / 'invariantes.csv.gz')
            (wl / 'manifiesto_corridas.jsonl').write_text(''.join(json.dumps(m, ensure_ascii=False) + '\n' for m in manif))
            with tarfile.open(wl / 'trazas.tar', 'w', format=tarfile.PAX_FORMAT) as tf:
                for seed in L:
                    for fp in sorted((wl / 'xz' / str(seed)).iterdir()):
                        tf.add(fp, arcname=f'{seed}/{fp.name}')
            ok_tar = True
            with tarfile.open(wl / 'trazas.tar', 'r') as tf:
                for m in manif:
                    for key, v in m['crudos'].items():
                        nm = {'states': f"ABP_output_state_{m['seed']}.csv.xz", 'messages': f"ABP_output_messages_{m['seed']}.csv.xz",
                              'stdout': f"ABP_stdout_{m['seed']}.txt.xz"}[key]
                        data = tf.extractfile(f"{m['seed']}/{nm}").read()
                        ok_tar &= sha256_bytes(data) == v['xz_sha256'] and sha256_bytes(lzma.decompress(data)) == v['sha256']
            if not ok_tar:
                sys.exit(f'the trace archive does not verify: {wl}')
            archivos = ['run_level.csv.gz', 'productos.csv.gz', 'agente_producto.csv.gz', 'invariantes.csv.gz', 'manifiesto_corridas.jsonl', 'trazas.tar']
            hashes = {k: sha256(wl / k) for k in archivos}
            parcial = cdir / f'.{nombre}.parcial'
            if parcial.exists():
                sys.exit(f'{parcial} is left from a previous attempt: check it by hand')
            parcial.mkdir()
            for k in archivos:
                shutil.copy2(wl / k, parcial / k)
            if not all(sha256(parcial / k) == v for k, v in hashes.items()):
                sys.exit(f'the copy to {parcial} does not verify')
            os.rename(parcial, final)
            fallas_lote = sum(r['fallas'] for r in R_inv)
            (final / 'COMPLETO.json').write_text(json.dumps({'bloque': cfg['bloque'], 'config': conf['id'], 'semillas': [L[0], L[-1]],
                                                            'replicas': len(L), 'binario_sha256': meta['binario_sha256'],
                                                            'arbol_sha256': h_arbol, 'config_sha256': cfg['_sha256'],
                                                            'invariantes_fallas': fallas_lote, 'segundos': round(time.time() - t_lote, 2),
                                                            'fecha': ahora(), 'archivos': hashes}, indent=1))
            shutil.rmtree(wl)
            rc_conf['lotes'].append(nombre); rc_conf['replicas'] += len(L)
            print(f"{cfg['bloque']}/{conf['id']}/{nombre}: {len(L)} replications in {time.time()-t_lote:.1f} s; failed invariants: {fallas_lote}")
        resumen['configuraciones'][conf['id']] = rc_conf
    resumen['fin'] = ahora()
    mp = blo / 'MANIFIESTO_BLOQUE.json'
    if mp.exists():
        prev = json.loads(mp.read_text()); prev.setdefault('ejecuciones', []).append(resumen); doc = prev
    else:
        doc = {'ejecuciones': [resumen]}
    mp.write_text(json.dumps(doc, indent=1, ensure_ascii=False))


# =============================================================== collect
def lotes_completos(out):
    for c in sorted(Path(out).glob('*/*/lote_*/COMPLETO.json')):
        yield c.parent, json.loads(c.read_text())


def cmd_collect(a):
    import pandas as pd
    dest = Path(a.dest); dest.mkdir(parents=True, exist_ok=True)
    tablas = defaultdict(list); corridas = []
    for d, c in lotes_completos(a.out):
        for t in ('run_level', 'productos', 'agente_producto', 'invariantes'):
            tablas[t].append(pd.read_csv(d / f'{t}.csv.gz') if (d / f'{t}.csv.gz').exists() else pd.read_csv(d / f'{t}.csv'))
        for line in (d / 'manifiesto_corridas.jsonl').read_text().splitlines():
            m = json.loads(line)
            corridas.append({'bloque': m['bloque'], 'config': m['config'], 'seed': m['seed'], 'binario_sha256': m['binario_sha256'],
                             'segundos_simulacion': m['segundos_simulacion'], 'segundos_proceso': m['segundos_proceso'],
                             'segundos_compresion': m['segundos_compresion'],
                             'states_sha256': m['crudos']['states']['sha256'], 'messages_sha256': m['crudos']['messages']['sha256'],
                             'stdout_sha256': m['crudos']['stdout']['sha256'], 'states_bytes': m['crudos']['states']['bytes'],
                             'messages_bytes': m['crudos']['messages']['bytes'],
                             'invariantes_chequeos': m['invariantes_chequeos'], 'invariantes_fallas': m['invariantes_fallas'],
                             'lote': d.name})
    comp = '.gz' if a.gzip else ''
    res = {}
    for t, dfs in tablas.items():
        df = pd.concat(dfs, ignore_index=True)
        df.to_csv(dest / f'{t}.csv{comp}', index=False); res[t] = len(df)
    pd.DataFrame(corridas).to_csv(dest / f'corridas.csv{comp}', index=False); res['corridas'] = len(corridas)
    print(json.dumps(res, indent=1))


# =============================================================== check
def cmd_check(a):
    import numpy as np, pandas as pd
    src = Path(a.tables)
    rl = pd.read_csv(src / 'run_level.csv'); ap = pd.read_csv(src / 'agente_producto.csv')
    pr = pd.read_csv(src / 'productos.csv'); inv = pd.read_csv(src / 'invariantes.csv'); co = pd.read_csv(src / 'corridas.csv')
    lines = [f'# Consistency checks on {src} ({ahora()})']
    ok_total = 0; n_total = 0

    def res(nombre, ok, n, detalle=''):
        nonlocal ok_total, n_total
        ok_total += ok; n_total += n
        lines.append(f'{nombre}: {ok}/{n} {"PASS" if ok == n and n > 0 else ("NO DATA" if n == 0 else "FAIL")} {detalle}')

    def eq(x, y):
        if pd.isna(x) and pd.isna(y): return True
        if pd.isna(x) or pd.isna(y): return False
        return abs(x - y) <= 1e-6 * max(abs(x), abs(y)) or x == y

    # 1. Bloque 1 frente a una tabla de referencia (opcional)
    if a.reference:
        of = pd.read_csv(a.reference)
        b1 = rl[rl['bloque'] == 'b01_nucleo']
        key = ['spec', 'run', 'agent_id']
        num = [c for c in of.columns if c not in key + ['model_type', 'treatment']]
        m = b1.merge(of, on=key, how='inner', suffixes=('_n', '_o'))
        filas_ok = sum(all(eq(r[f'{c}_n'], r[f'{c}_o']) for c in num) and r['model_type_n'] == r['model_type_o'] and r['treatment_n'] == r['treatment_o']
                       for _, r in m.iterrows())
        res('Check 1 (block 1 = reference table, agent-replication rows, all metrics)', filas_ok, len(b1),
            f'(rows found in the reference: {len(m)}; columns compared: {len(num) + 2})')
    # 2. Bloque 2 A_max baseline = bloque 1 full_affective (misma semilla)
    hx = co.set_index(['bloque', 'config', 'seed'])
    b2 = co[(co['bloque'] == 'b02_sensibilidad') & (co['config'] == 'A_max_baseline')]
    ok = 0
    for s in b2['seed']:
        k1 = ('b01_nucleo', 'full_affective', s)
        if k1 in hx.index:
            r1 = hx.loc[k1]; r2 = hx.loc[('b02_sensibilidad', 'A_max_baseline', s)]
            ok += int(r1['states_sha256'] == r2['states_sha256'] and r1['messages_sha256'] == r2['messages_sha256'])
    n2 = sum(('b01_nucleo', 'full_affective', s) in hx.index for s in b2['seed'])
    res('Check 2 (block 2, A_max = 10, equals block 1, full_affective: traces byte by byte)', ok, n2)
    # 3. w_a y w_f: sólo cambia el índice de pago
    no_util = ['presupuesto_antes', 'precio_reserva', 'alpha', 'umbral', 'aceptaciones', 'ultimo_precio_aceptado',
               'primer_precio_rechazado', 'gano', 'precio_pagado', 'presupuesto_despues', 'ansiedad_max', 'frustracion_despues']
    for fac in ('w_a', 'w_f'):
        confs = [f'{fac}_low', f'{fac}_baseline', f'{fac}_high']
        sub = co[(co['bloque'] == 'b02_sensibilidad') & (co['config'].isin(confs))]
        seeds = sorted(set.intersection(*[set(sub[sub['config'] == c]['seed']) for c in confs])) if len(sub) else []
        ok_m = 0; ok_ap = 0; cambia_util = 0
        for s in seeds:
            hs = [hx.loc[('b02_sensibilidad', c, s)]['messages_sha256'] for c in confs]
            ok_m += int(len(set(hs)) == 1)
            tabs = [ap[(ap['bloque'] == 'b02_sensibilidad') & (ap['config'] == c) & (ap['seed'] == s)].sort_values(['agent_id', 'k'])[no_util].reset_index(drop=True) for c in confs]
            ok_ap += int(all(t.equals(tabs[0]) for t in tabs[1:]))
            us = [rl[(rl['bloque'] == 'b02_sensibilidad') & (rl['config'] == c) & (rl['seed'] == s)].sort_values('agent_id')['utility_real'].tolist() for c in confs]
            cambia_util += int(len({tuple(u) for u in us}) > 1)
        res(f'Check 3 ({fac}: identical messages at the three levels, by seed)', ok_m, len(seeds))
        res(f'Check 3 ({fac}: identical awards, budgets, reservation prices and bids)', ok_ap, len(seeds),
            f'(seeds in which the payoff index does change between levels: {cambia_util}/{len(seeds)})')
    # 4. Bloque 3: threshold-jump = budget preservation
    b3a = co[(co['bloque'] == 'b03_heuristicas') & (co['config'] == 'fixed_aggressive')]
    ok = 0; n4 = 0
    for s in b3a['seed']:
        k2 = ('b03_heuristicas', 'rational_preservation', s)
        if k2 in hx.index:
            n4 += 1; r1 = hx.loc[('b03_heuristicas', 'fixed_aggressive', s)]; r2 = hx.loc[k2]
            ok += int(r1['states_sha256'] == r2['states_sha256'] and r1['messages_sha256'] == r2['messages_sha256'])
    res('Check 4 (block 3: threshold-jump equals budget preservation, traces byte by byte)', ok, n4)
    # 5. Un ganador por producto y presupuesto
    c5 = [c for c in inv.columns if c.startswith('I5_') and c.endswith('_chequeos')][0]
    f5 = c5.replace('_chequeos', '_fallas')
    res('Check 5a (at most one winner per product, all blocks; product-replication checks)',
        int(inv[c5].sum() - inv[f5].sum()), int(inv[c5].sum()))
    # 5b. El gasto no supera el presupuesto salvo el redondeo del precio de reserva: toda compra con precio > presupuesto debe
    # tener p (reserva o umbral) >= precio y p − Y <= media unidad de la tercera cifra significativa de Y (roundTo(., 3)).
    compras = ap[ap['gano'] == 1].copy()
    sobre = compras[compras['precio_pagado'] > compras['presupuesto_antes'] + 1e-9]
    def por_redondeo(r):
        Y = r['presupuesto_antes']; p = r['precio_reserva']
        cota = 0.5 * 10 ** (math.ceil(math.log10(abs(Y))) - 3) if Y > 0 else 0.0
        return bool(r['precio_pagado'] <= p + 1e-6 and p > Y and p - Y <= cota + 1e-3)
    expl = int(sum(por_redondeo(r) for _, r in sobre.iterrows()))
    filas_neg = rl[rl['final_budget'] < 0]
    res('Check 5b (spending <= budget, except for the rounding of the reservation price; purchases)',
        int(len(compras) - len(sobre) + expl), int(len(compras)),
        f'(purchases above the budget: {len(sobre)}, explained by rounding: {expl}; agent-replication rows with final budget < 0: '
        f'{len(filas_neg)}; largest excess: {max(0.0, -rl["final_budget"].min()):.6g})')
    lines.append(f'INVARIANTS: {int(inv["chequeos"].sum() - inv["fallas"].sum())}/{int(inv["chequeos"].sum())} checks pass '
                 f'in {len(inv)} replications')
    for c in sorted(x for x in inv.columns if x.endswith('_chequeos') and x != 'chequeos'):
        f = c.replace('_chequeos', '_fallas')
        lines.append(f'  {c[:-9]}: {int(inv[c].sum() - inv[f].sum())}/{int(inv[c].sum())}')
    lines.append(f'TOTAL: {ok_total}/{n_total}')
    txt = '\n'.join(lines) + '\n'
    if a.log:
        Path(a.log).write_text(txt)
    print(txt)


# =============================================================== estimate
def cmd_estimate(a):
    import pandas as pd
    co = pd.read_csv(Path(a.tables) / 'corridas.csv')
    co['total'] = co['segundos_simulacion'] + co['segundos_proceso'] + co['segundos_compresion']
    # La primera corrida de cada binario nuevo incluye su arranque en frío (macOS revisa el ejecutable nuevo): se separa.
    co['primera'] = co.groupby(['bloque', 'config'])['seed'].transform('min') == co['seed']
    n_por_conf = co.groupby(['bloque', 'config'])['seed'].transform('count')
    caliente = co[~co['primera'] | (n_por_conf == 1)]
    frio = (co[co['primera']]['total'].mean() - caliente['total'].mean())
    lines = [f'# Estimated time of the whole set of experiments, from the times in {a.tables} ({ahora()})',
             'block | replications | s/replication (simulation + processing + compression) | estimated hours | raw MB/replication']
    tot = 0.0; tot_mb = 0.0
    for cpath in sorted(Path(a.configs).glob('*.json')):
        cfg = json.loads(cpath.read_text())
        n = sum(len(semillas(c)) for c in cfg['configuraciones'])
        g = caliente[caliente['bloque'] == cfg['bloque']]
        if g.empty:
            lines.append(f"{cfg['bloque']} | {n} | no data | - | -"); continue
        s = float(g['total'].mean()); mb = float((g['states_bytes'] + g['messages_bytes']).mean() / 1e6)
        tot += n * s; tot_mb += n * mb
        lines.append(f"{cfg['bloque']} | {n} | {s:.3f} (sim {g['segundos_simulacion'].mean():.3f}; proc {g['segundos_proceso'].mean():.3f}; "
                     f"xz {g['segundos_compresion'].mean():.3f}) | {n*s/3600:.2f} | {mb:.2f}")
    n_bin = sum(len(json.loads(c.read_text())['configuraciones']) for c in Path(a.configs).glob('*.json'))
    lines.append(f'Cold start of each new binary: {frio:.3f} s ({n_bin} binaries: {n_bin*max(frio, 0)/60:.1f} min); building not included.')
    lines.append(f'TOTAL: {tot/3600:.2f} h in one process; {tot_mb/1e3:.1f} GB of raw traces processed (deleted replication by replication)')
    txt = '\n'.join(lines) + '\n'
    if a.log: Path(a.log).write_text(txt)
    print(txt)


# =============================================================== compare
def cmd_compare(a):
    """Compara réplica a réplica las trazas de dos configuraciones ya corridas, con reemplazos opcionales de texto en A."""
    def cargar(d):
        res = {}
        for lot in sorted(Path(d).glob('lote_*')):
            with tarfile.open(lot / 'trazas.tar') as tf:
                for mem in tf.getmembers():
                    seed, nm = mem.name.split('/', 1)
                    res.setdefault(int(seed), {})[nm.split('_')[2] if nm.startswith('ABP_output') else 'stdout'] = lzma.decompress(tf.extractfile(mem).read())
        return res
    A = cargar(a.a); B = cargar(a.b)
    reemplazos = [tuple(x.split('=', 1)) for x in (a.replace or [])]
    iguales = 0; distintas = []; prefijo = []
    for s in sorted(set(A) & set(B)):
        same = True
        for k in ('state', 'messages'):
            ta = A[s][k].decode(errors='ignore'); tb = B[s][k].decode(errors='ignore')
            for x, y in reemplazos:
                ta = ta.replace(x, y)
            if ta != tb:
                same = False
                la, lb = ta.splitlines(), tb.splitlines()
                i = next((j for j in range(min(len(la), len(lb))) if la[j] != lb[j]), min(len(la), len(lb)))
                prefijo.append((s, k, i, len(la), len(lb)))
        if same: iguales += 1
        else: distintas.append(s)
    txt = (f'# Comparison of traces ({ahora()})\nA = {a.a}\nB = {a.b}\nreplacements in A: {reemplazos}\n'
           f'IDENTICAL REPLICATIONS: {iguales}/{len(set(A) & set(B))}\ndifferent replications: {distintas}\n'
           + ''.join(f'  seed {s} {k}: first different line {i} (lines {la} / {lb})\n' for s, k, i, la, lb in prefijo))
    if a.log: Path(a.log).write_text(txt)
    print(txt)


# =============================================================== main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    BOOST = 'folder that contains boost/ (default: the headers of the system)'
    p = sp.add_parser('prepare', help='copy the model and link Cadmium and DESTimes'); p.add_argument('--work', required=True)
    p.add_argument('--cadmium', required=True, help='Cadmium v1 folder (contains include/cadmium)')
    p.add_argument('--destimes', required=True, help='DESTimes folder (contains include/NDTime.hpp)')
    p = sp.add_parser('test', help='build and run the unit tests'); p.add_argument('--work', required=True)
    p.add_argument('--out', required=True, help='folder for unit_tests.log'); p.add_argument('--boost', help=BOOST)
    p = sp.add_parser('build', help='build the binaries of a block'); p.add_argument('--work', required=True); p.add_argument('--config', required=True)
    p.add_argument('--boost', help=BOOST); p.add_argument('--only', help='configurations, separated by commas')
    p = sp.add_parser('run', help='run a block'); p.add_argument('--work', required=True); p.add_argument('--config', required=True)
    p.add_argument('--out', required=True, help='folder for the results'); p.add_argument('--boost', help=BOOST)
    p.add_argument('--reps', type=int, help='run only the first REPS seeds of each configuration')
    p.add_argument('--full', action='store_true', help='run all the replications of the block')
    p.add_argument('--batch', type=int, help='replications per batch'); p.add_argument('--only', help='configurations, separated by commas')
    p.add_argument('--export-raw', help='also keep the raw traces in this folder')
    p.add_argument('--stop-on-failure', action='store_true', help='stop if an invariant fails')
    p = sp.add_parser('collect', help='join the tables'); p.add_argument('--out', required=True, help='the --out of `run`'); p.add_argument('--dest', required=True)
    p.add_argument('--gzip', action='store_true')
    p = sp.add_parser('check', help='consistency checks'); p.add_argument('--tables', required=True, help='the --dest of `collect`')
    p.add_argument('--reference', help='run_level.csv of another run, to compare block 1 with (optional)'); p.add_argument('--log')
    p = sp.add_parser('estimate', help='estimate the running time'); p.add_argument('--tables', required=True); p.add_argument('--configs', default=str(HERE / 'configs'))
    p.add_argument('--log')
    p = sp.add_parser('compare', help='compare the traces of two runs'); p.add_argument('--a', required=True, help='folder of one configuration'); p.add_argument('--b', required=True)
    p.add_argument('--replace', action='append', help='text replacement in A, OLD=NEW'); p.add_argument('--log')
    a = ap.parse_args()
    {'prepare': cmd_prepare, 'test': cmd_test, 'build': cmd_build, 'run': cmd_run, 'collect': cmd_collect,
     'check': cmd_check, 'estimate': cmd_estimate, 'compare': cmd_compare}[a.cmd](a)


if __name__ == '__main__':
    main()
