# Auction System DEVS Simulation

This repository contains the autonomous intelligent purchasing system model under the DEVS formalism to simulate an auction scenario with multiple affective and rational agents.

## Requirements

* Windows, Linux o macOS
* Cadmium Simulation Environment
* Python 3.x
* Dependencias de Python: `pandas`, `matplotlib`

## Folder structure

```text
C:/Cadmium-Simulation-Environment/DEVS-Models/Auction System/
│
├─ run_auction.sh              # Ejecutable principal de la simulación
├─ casos_de_estudio/
│   ├─ caso_de_estudio_{n}/    # Carpetas de salida numeradas donde n = {1, 2}
│       ├─ messages/           # Registros de mensajes intercambiados
│       └─ states/             # Registros de estados de los agentes
```

## Simulation execution

### 1. Position yourself in the project folder

```bash
cd "C:/Cadmium-Simulation-Environment/DEVS-Models/DEVS_SMART_AUCTION"
```

### 2. Run the simulator

```bash
./run_auction -a <number of affective agents> -r <number of rational agents> -l <minimum budget> -h <maximum budget>
```

* **-a**: number of affective agents in the auction
* **-r**: number of rational agents in the auction
* **-l**: minimum budget (lower bound) of each agent
* **-h**: maximum budget (upper bound) of each agent

### 3. Example

```bash
./run_auction -a 5 -r 10 -n 10 -l 100 -h 500
```

This simulates an auction with 5 affective agents, 10 rational agents, with budgets between 100 and 500, and saves the records in `casos_de_estudio/caso_de_estudio_2/`.


942 / 5.000
## Viewing Simulation Results

After running the simulation, you will find two main folders within each case study:

* `messages/`: Contains logs of all messages exchanged between agents.
* `states/`: Contains logs of the internal states of each agent.

## Viewing Graphics

You can view the results using two Python scripts:

* `CS.py`: Generates line and box plots.
* `CS_BARRAS.py`: Generates bar charts.

To do this:

1. Go to the `graphics` directory, located in the main branch of the repository.

2. Run the scripts with Python:

```bash
cd graphics
python CS.py
python CS_BARRAS.py

## Notes

* If you clone the repository to another system, using relative paths is fine:

```bash
cd "Auction System"
```
* Make sure you have the Python dependencies installed:

```bash
pip install pandas matplotlib, seaborn, glob
```
