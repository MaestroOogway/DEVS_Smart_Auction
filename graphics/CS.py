import os, re, sys
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path

# Check arguments
if len(sys.argv) != 3:
    print("Usage: python CS.py <data_path> <output_graphics_path>")
    sys.exit(1)

# Paths
data_path = Path(sys.argv[1]) / "states"
output_dir = Path(sys.argv[2])
output_dir.mkdir(parents=True, exist_ok=True)

# Load files
files = sorted(data_path.glob("ABP_output_state_*.csv"))

# Regex patterns
pat_reserve  = re.compile(r"ReservePrice for Current Product: \[ ID Product N°\d+ : ([\d.]+) \]")
pat_utility = re.compile(r"Utility: ([\d.]+)")
pat_SP       = re.compile(r"SP: (\d+)")
pat_N        = re.compile(r"\bN: (\d+)\b")
pat_anxiety  = re.compile(r"Anxiety: ([\d.]+)")
pat_frustration = re.compile(r"Frustration: ([\d.]+)")
pat_wait     = re.compile(r"Wait Next Product: (true|false)")

data = []

# Parse simulation logs
for file in files:
    with open(file, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip()]

    SP = None
    for line in lines:
        if "State for model auctioneer_model" in line:
            m_sp = pat_SP.search(line)
            if m_sp:
                SP = int(m_sp.group(1))

        if "State for model affective_" in line:
            agent_id = int(re.search(r"affective_(\d+)", line).group(1))
            m_wait = pat_wait.search(line)
            if not (m_wait and m_wait.group(1) == "true"):
                continue

            m_u = pat_utility.search(line)
            m_r = pat_reserve.search(line)
            m_n = pat_N.search(line)
            m_a = pat_anxiety.search(line)
            m_f = pat_frustration.search(line)

            if m_u and m_r and SP is not None and m_n and m_a and m_f:
                data.append({
                    "SP": SP,
                    "N": int(m_n.group(1)),
                    "Type": "Affective",
                    "Agent_ID": agent_id,
                    "Reserve": float(m_r.group(1)),
                    "Utility": float(m_u.group(1)),
                    "Anxiety": float(m_a.group(1)),
                    "Frustration": float(m_f.group(1)),
                })

        if "State for model rational_" in line:
            agent_id = int(re.search(r"rational_(\d+)", line).group(1))
            m_wait = pat_wait.search(line)
            if not (m_wait and m_wait.group(1) == "true"):
                continue

            m_u = pat_utility.search(line)
            m_r = pat_reserve.search(line)
            m_n = pat_N.search(line)

            if m_u and m_r and SP is not None and m_n:
                data.append({
                    "SP": SP,
                    "N": int(m_n.group(1)),
                    "Type": "Rational",
                    "Agent_ID": agent_id,
                    "Reserve": float(m_r.group(1)),
                    "Utility": float(m_u.group(1)),
                    "Anxiety": np.nan,
                    "Frustration": np.nan,
                })

# Create dataframe
df = pd.DataFrame(data)
dataset_path = output_dir / "dataset_final.csv"
df.to_csv(dataset_path, index=False)
print(f"Dataset saved: {dataset_path}")

sns.set(style="whitegrid")
order_sp = sorted(df["SP"].unique())

# BOX PLOTS

# Reserve price boxplot
plt.figure(figsize=(12,6))
sns.boxplot(data=df, x="SP", y="Reserve", hue="Type", order=order_sp)
plt.title("Reserve Price Distribution per Auctioned Product")
plt.xlabel("Product n°")
plt.ylabel("Reserve Price")
plt.legend(title="Agent Type")
plt.tight_layout()
file_path = output_dir / "boxplot_reserve_price.png"
plt.savefig(file_path)
plt.clf()
print(f"Graph saved: {file_path}")

# Utility boxplot
plt.figure(figsize=(12,6))
sns.boxplot(data=df, x="SP", y="Utility", hue="Type", order=order_sp)
plt.title("Utility Distribution per Auctioned Product")
plt.xlabel("Product n°")
plt.ylabel("Utility")
plt.legend(title="Agent Type")
plt.tight_layout()
file_path = output_dir / "boxplot_utility.png"
plt.savefig(file_path)
plt.clf()
print(f"Graph saved: {file_path}")

# Anxiety boxplot
df_aff = df[df["Type"]=="Affective"]
plt.figure(figsize=(12,6))
sns.boxplot(data=df_aff, x="SP", y="Anxiety", order=sorted(df_aff["SP"].unique()))
plt.title("Anxiety Distribution per Auctioned Product")
plt.xlabel("Product n°")
plt.ylabel("Anxiety Level")
plt.tight_layout()
file_path = output_dir / "boxplot_anxiety.png"
plt.savefig(file_path)
plt.clf()
print(f"Graph saved: {file_path}")

# Frustration boxplot
plt.figure(figsize=(12,6))
sns.boxplot(data=df_aff, x="SP", y="Frustration", order=sorted(df_aff["SP"].unique()))
plt.title("Frustration Distribution per Auctioned Product")
plt.xlabel("Product n°")
plt.ylabel("Frustration Level")
plt.tight_layout()
file_path = output_dir / "boxplot_frustration.png"
plt.savefig(file_path)
plt.clf()
print(f"Graph saved: {file_path}")

# LINE PLOTS WITH STD

def plot_mean_std(df_grouped, title, ylabel, filename):
    plt.figure(figsize=(12,6))
    for t in df_grouped["Type"].unique():
        sub = df_grouped[df_grouped["Type"]==t].sort_values("SP")
        plt.plot(sub["SP"], sub["mean"], marker='o', label=f"{t} Mean")
        plt.fill_between(sub["SP"], sub["mean"]-sub["std"], sub["mean"]+sub["std"], alpha=0.25)
    plt.title(title)
    plt.xlabel("Product n°")
    plt.ylabel(ylabel)
    plt.legend(title="Agent Type")
    plt.xticks(sorted(df["SP"].unique()))
    plt.tight_layout()
    file_path = output_dir / filename
    plt.savefig(file_path)
    plt.clf()
    print(f"Graph saved: {file_path}")

# Reserve line
df_res = df.groupby(["SP","Type"])["Reserve"].agg(["mean","std"]).reset_index()
plot_mean_std(df_res,
              "Mean Reserve Price ± Standard Deviation per Product",
              "Reserve Price",
              "line_mean_reserve_std.png")

# Utility line
df_util = df.groupby(["SP","Type"])["Utility"].agg(["mean","std"]).reset_index()
plot_mean_std(df_util,
              "Mean Utility ± Standard Deviation per Product",
              "Utility",
              "line_mean_utility_std.png")

# Anxiety line
df_anx = df_aff.groupby(["SP","Type"])["Anxiety"].agg(["mean","std"]).reset_index()
plot_mean_std(df_anx,
              "Mean Anxiety ± Standard Deviation per Product",
              "Anxiety Level",
              "line_mean_anxiety_std.png")

# Frustration line
df_fru = df_aff.groupby(["SP","Type"])["Frustration"].agg(["mean","std"]).reset_index()
plot_mean_std(df_fru,
              "Mean Frustration ± Standard Deviation per Product",
              "Frustration Level",
              "line_mean_frustration_std.png")

# SUMMARY TABLE
cols_to_summarize = ['Reserve', 'Utility', 'Anxiety', 'Frustration']

df_summary = (
    df
    .groupby('Type')[cols_to_summarize]
    .agg(['min', 'max', 'mean', 'std'])
)

df_summary.columns = ['_'.join(col) for col in df_summary.columns]
df_summary = df_summary.reset_index()

summary_path = output_dir / "summary_statistics_by_type.csv"
df_summary.to_csv(summary_path, index=False)

print("All graphs generated successfully.")
print(f"Output directory: {output_dir}")
