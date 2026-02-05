Auction System DEVS Simulation

This repository contains an autonomous intelligent purchasing system modeled under the DEVS formalism to simulate an auction scenario with multiple affective and rational agents.

Requirements

Windows, Linux, or macOS

Cadmium Simulation Environment

Python 3.x

Python dependencies: pandas, matplotlib, seaborn, numpy

Folder Structure
C:/Cadmium-Simulation-Environment/DEVS-Models/DEVS_SMART_AUCTION/
│
├─ run_auction.sh              # Main simulation and analysis script
├─ casos_de_estudio/
│   ├─ caso_de_estudio_{n}/    # Numbered output folders where n = {1,2,...}
│       ├─ messages/           # Logs of messages exchanged between agents
│       └─ states/             # Logs of agent states during simulation
├─ graphics/
│   ├─ CS.py                   # Statistical analysis (boxplots + line plots)
│   └─ CS_BARRAS.py            # Purchase aggregation (bar charts)

Running the Simulation
1. Navigate to the project folder
cd "C:/Cadmium-Simulation-Environment/DEVS-Models/DEVS_SMART_AUCTION"

2. Run the simulator
./run_auction.sh -a <affective_agents> -r <rational_agents> -l <min_budget> -u <max_budget>


Parameters

-a: Number of affective agents

-r: Number of rational agents

-l: Minimum budget (lower bound) for each agent

-u: Maximum budget (upper bound) for each agent

3. Example
./run_auction.sh -a 3 -r 3 -l 700 -u 800


This runs 100 auction simulations with 3 affective agents and 3 rational agents. Budgets range from 700 to 800.

Automatic Output Generation

At the end of the simulation, the system automatically:

Parses the generated states logs

Builds statistical datasets

Generates all graphs

No manual execution of Python scripts is required.

All results are saved in a new folder inside:

graphics/CS{n}


Where {n} corresponds to the case study number.

Generated Datasets

Each run automatically produces:

dataset_final.csv
Contains per-agent metrics:

Reserve price

Utility

Anxiety (affective agents only)

Frustration (affective agents only)

dataset_purchases.csv
Total number of purchases per product, separated by agent type.

summary_statistics_by_type.csv
Descriptive statistics (min, max, mean, std) grouped by agent type.

Generated Graphs

The following visualizations are automatically created:

Boxplots

Reserve price distribution per product

Utility distribution per product

Anxiety distribution (affective agents)

Frustration distribution (affective agents)

Line plots (Mean ± Standard Deviation)

Reserve price per product

Utility per product

Anxiety per product (affective agents)

Frustration per product (affective agents)

Bar chart

Number of purchases per product, comparing affective vs rational agents

All graphs are saved as .png files inside the corresponding graphics/CS{n} folder.

Simulation Logs

Inside each case study folder:

messages/ — Interaction logs between agents

states/ — Internal state logs used for statistical processing

These raw files are the input for the automatic analysis stage.

Notes

The project uses relative paths, so it can be cloned and executed on another machine without modifying the code.

Make sure Python and required libraries are installed:

pip install pandas matplotlib seaborn numpy


If graphs are not generated, verify that Python is correctly installed and accessible from the system path.