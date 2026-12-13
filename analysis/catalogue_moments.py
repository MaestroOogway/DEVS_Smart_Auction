#!/usr/bin/env python3
"""Descriptive moments of the product catalogue (Table S21).

Usage: python3 -I analysis/catalogue_moments.py [--source FILE] [--out FILE.csv]
"""
import argparse
import csv
import statistics
from collections import Counter
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parent.parent / 'input_data' / 'initial_product_information_test.txt'

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('--source', type=Path, default=CATALOGUE, help='catalogue (default: the one that the model reads)')
ap.add_argument('--out', type=Path, help='also write the table in this file')
a = ap.parse_args()

# fields, separated by spaces: time, identifier, name, category, subcategory, starting price, final price, rating, availability
products = [line.strip(' \n').split(' ') for line in a.source.read_text(encoding='utf-8').splitlines() if line.strip()]
assert all(len(p) == 9 for p in products), 'unexpected number of fields'
prices = [float(p[5]) for p in products]
categories = Counter(p[3] for p in products)
rows = [('Products retained in submitted simulation input file', len(products)),
        ('Available products', sum(p[8] == '1' for p in products)),
        ('Starting-price minimum', f'{min(prices):.2f} USD'),
        ('Starting-price median', f'{statistics.median(prices):.2f} USD'),
        ('Starting-price maximum', f'{max(prices):.2f} USD'),
        ('Mean starting price', f'{statistics.mean(prices):.2f} USD'),
        ('Mean rating', f'{statistics.mean(float(p[7]) for p in products):.2f} on 0-5 scale'),
        ('Macro-categories', len(categories)),
        ('Subcategories', len({p[4] for p in products})),
        ('Largest macro-categories', '; '.join(f'{c} ({n})' for c, n in categories.most_common(6)))]
for name, value in rows:
    print(f'{name}: {value}')
if a.out:
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, 'w', newline='', encoding='utf-8') as f:
        csv.writer(f, lineterminator='\n').writerows([('Statistic', 'Value'), *rows])
