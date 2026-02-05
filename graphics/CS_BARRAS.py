import os, re, sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

# Check arguments
if len(sys.argv) != 3:
    print("Usage: python CS_BARRAS.py <data_path> <output_graphics_path>")
    sys.exit(1)

# Paths
data_path = Path(sys.argv[1]) / "states"
output_dir = Path(sys.argv[2])
output_dir.mkdir(parents=True, exist_ok=True)

files = sorted(data_path.glob("ABP_output_state_*.csv"))

# Number of products in simulation
N_PRODUCTS = 10

# Pattern to extract purchase vector
pat_purchased = re.compile(
    r"Purchased:\s*\[\s*([01]" +
    r"(?:\s*,\s*[01]){" + str(N_PRODUCTS-1) + r"})\s*\]"
)

# Global accumulators
purchases_affective = [0] * N_PRODUCTS
purchases_rational  = [0] * N_PRODUCTS

# Process each simulation file
for file_path in files:
    latest_affectives = {}   # agent_id -> last purchase vector
    latest_rationals  = {}

    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            # Detect agent type and ID
            m_mod = re.match(r"State for model (affective|rational)_(\d+)", line)
            if not m_mod:
                continue

            agent_type, agent_id = m_mod.group(1), int(m_mod.group(2))

            # Extract purchase vector
            m_pur = pat_purchased.search(line)
            if not m_pur:
                continue

            vector = [int(x) for x in m_pur.group(1).split(",")]

            # Keep only the LAST purchase vector per agent
            if agent_type == "affective":
                latest_affectives[agent_id] = vector
            else:
                latest_rationals[agent_id] = vector

    # Ensure both types appear
    if not latest_affectives or not latest_rationals:
        print(f"⚠ Missing agents in {os.path.basename(file_path)}")
        continue

    # Sum purchases per product for this run
    combined_aff = [sum(col) for col in zip(*latest_affectives.values())]
    combined_rat = [sum(col) for col in zip(*latest_rationals.values())]

    # Accumulate globally
    for i in range(N_PRODUCTS):
        purchases_affective[i] += combined_aff[i]
        purchases_rational[i]  += combined_rat[i]

# Save dataset
products = [i+1 for i in range(N_PRODUCTS)]
df = pd.DataFrame({
    "Product": products,
    "Affective_Purchases": purchases_affective,
    "Rational_Purchases": purchases_rational
})

csv_path = output_dir / "dataset_purchases.csv"
df.to_csv(csv_path, index=False)
print(f"Dataset purchases: {csv_path}")

# BAR CHART
indices = np.arange(N_PRODUCTS)
bar_width = 0.35

plt.figure(figsize=(12,6))
plt.bar(indices - bar_width/2, purchases_affective, width=bar_width,
        label="Affective", edgecolor="black")
plt.bar(indices + bar_width/2, purchases_rational, width=bar_width,
        label="Rational", edgecolor="black")

plt.xticks(indices, products)
plt.xlabel("Auctioned Product")
plt.ylabel("Number of Purchases")
ax = plt.gca()
ax.yaxis.set_major_locator(MultipleLocator(10))
plt.title("Number of Purchases per Product by Agent Type")
plt.legend(title="Agent Type")
plt.tight_layout()

img_path = output_dir / "barplot_purchases_per_product.png"
plt.savefig(img_path)
plt.close()

print(f"Bar chart saved: {img_path}")
print(f"All bar graphs generated successfully in: {output_dir}")
