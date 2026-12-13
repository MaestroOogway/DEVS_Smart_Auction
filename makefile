CC = g++ 
CFLAGS = -std=c++17
INCLUDECADMIUM = -I ../../cadmium/include
INCLUDEDESTIMES = -I ../../DESTimes/include

# Create folders to store compiled files
bin_folder := $(shell mkdir -p bin)
build_folder := $(shell mkdir -p build)
results_folder := $(shell mkdir -p simulation_results)
casos_de_estudio := $(shell mkdir -p casos_de_estudio)
caso_de_estudio_1 := $(shell mkdir -p ./casos_de_estudio/caso_de_estudio_1)
caso_de_estudio_1_messages := $(shell mkdir -p ./casos_de_estudio/caso_de_estudio_1/messages)
caso_de_estudio_1_states := $(shell mkdir -p ./casos_de_estudio/caso_de_estudio_1/states)
caso_de_estudio_2 := $(shell mkdir -p ./casos_de_estudio/caso_de_estudio_2)
caso_de_estudio_2_messages := $(shell mkdir -p ./casos_de_estudio/caso_de_estudio_2/messages)
caso_de_estudio_2_states := $(shell mkdir -p ./casos_de_estudio/caso_de_estudio_2/states)

# Compile message.cpp
message.o: data_structures/message.cpp
	$(CC) -g -c $(CFLAGS) $(INCLUDECADMIUM) $(INCLUDEDESTIMES) \
	data_structures/message.cpp -o build/message.o

# Compile main_top.cpp (ABP SIMULATOR)
main_top.o: top_model/main.cpp
	$(CC) -g -c $(CFLAGS) $(INCLUDECADMIUM) $(INCLUDEDESTIMES) top_model/main.cpp -o build/main_top.o

# Link files to create the ABP SIMULATOR executable
simulator: main_top.o message.o
	$(CC) -g -o bin/ABP build/main_top.o build/message.o

# Compile everything
all: simulator

# Clean compiled files
clean:
	rm -f bin/* build/*
