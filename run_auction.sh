#!/usr/bin/env bash

# Absolute path to project root 
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

EJECUCIONES=100
PRODUCTOS="../input_data/initial_product_information_test.txt"

usage() {
  echo "Usage: $0 -a num_afectivos -r num_racionales -l min_budget -u max_budget"
  exit 1
}

# Option parsing
while getopts ":a:r:l:u:p:" opt; do
  case $opt in
    a) N_AFECTIVOS="$OPTARG" ;;
    r) N_RACIONALES="$OPTARG" ;;
    l) P_MIN="$OPTARG" ;;
    u) P_MAX="$OPTARG" ;;
    *) usage ;;
  esac
done

# Check that all required flags are present
if [ -z "$N_AFECTIVOS" ] || [ -z "$N_RACIONALES" ] || [ -z "$P_MIN" ] || [ -z "$P_MAX" ]; then
  echo "Missing required parameters."
  usage
fi

if [ "$N_AFECTIVOS" -gt 1 ] || [ "$N_RACIONALES" -gt 1 ]; then
    numero_salida=2
else
    numero_salida=1
fi

echo "Parameters:"
echo "  Affective:          $N_AFECTIVOS"
echo "  Rational:           $N_RACIONALES"
echo "  Minimum budget:     $P_MIN"
echo "  Maximum budget:     $P_MAX"
echo "$EJECUCIONES iterations will be executed..."
echo "Output directory: ../casos_de_estudio/caso_de_estudio_$numero_salida"
echo "Messages directory: ../casos_de_estudio/caso_de_estudio_$numero_salida/messages"
echo "State directory: ../casos_de_estudio/caso_de_estudio_$numero_salida/states"

# Clean and compile the project
echo "Cleaning previous files..."
make clean

echo "Compiling the project..."
if ! make all; then
  echo "Compilation error. Aborting."
  exit 1
fi

# Change directory and run in a loop
echo "Running $EJECUCIONES times..."
cd bin || { echo "Error: 'bin' directory not found"; exit 1; }

for ((i=1; i<=EJECUCIONES; i++)); do
    echo "Run $i"
  ./ABP.exe \
    -a "$N_AFECTIVOS" \
    -r "$N_RACIONALES" \
    -l "$P_MIN" \
    -u "$P_MAX" \
    "$PRODUCTOS" \
    "$i"
done

echo "Simulation Completed"
echo "Generating graphs..."

PYTHON_CMD=$(command -v python || command -v python3)

DATA_DIR="$PROJECT_DIR/casos_de_estudio/caso_de_estudio_$numero_salida"
GRAPHICS_DIR="$PROJECT_DIR/graphics/CS$numero_salida"

mkdir -p "$GRAPHICS_DIR"

# Convertir rutas a formato Windows para Python
WIN_PROJECT_DIR=$(cygpath -w "$PROJECT_DIR")
WIN_DATA_DIR=$(cygpath -w "$DATA_DIR")
WIN_GRAPHICS_DIR=$(cygpath -w "$GRAPHICS_DIR")

"$PYTHON_CMD" "$WIN_PROJECT_DIR\\graphics\\CS.py" "$WIN_DATA_DIR" "$WIN_GRAPHICS_DIR"
"$PYTHON_CMD" "$WIN_PROJECT_DIR\\graphics\\CS_BARRAS.py" "$WIN_DATA_DIR" "$WIN_GRAPHICS_DIR"

echo "Script finished successfully."

exit 0