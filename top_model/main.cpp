// Cadmium Simulator headers
#include <cadmium/modeling/ports.hpp>
#include <cadmium/modeling/dynamic_model.hpp>
#include <cadmium/modeling/dynamic_model_translator.hpp>
#include <cadmium/engine/pdevs_dynamic_runner.hpp>
#include <cadmium/logger/common_loggers.hpp>

// Time class header
#include <NDTime.hpp>

// Messages structures
#include "../data_structures/message.hpp"

// Atomic model headers
#include <cadmium/basic_model/pdevs/iestream.hpp> //Atomic model for inputs
#include "../atomics/client.hpp"
#include "../atomics/affective.hpp"
#include "../atomics/auctioneer.hpp"
#include "../atomics/rational.hpp"
// Optional variants, selected at compile time; without these macros the base model is built.
#if defined(SMART_HEURISTICA) && (SMART_HEURISTICA != 0)
#include "../atomics/heuristicas.hpp"
#endif
#if defined(SMART_HEURISTICA) && (SMART_HEURISTICA == 3) // fixed schedule
#include "../atomics/plan_fijo.hpp"
#endif
#if defined(SMART_CIERRE_ALT) && (SMART_CIERRE_ALT != 0)
#include "../atomics/auctioneer_cierre_alt.hpp"
#endif

// C++ headers
#include <iostream>
#include <chrono>
#include <string>
#include <random>
#include <unistd.h> // for getopt
#include <cstdlib>  // for atoi, atof
#include <limits>
#include <stdexcept>

using namespace std;
using namespace cadmium;
using namespace cadmium::basic_models::pdevs;
using TIME = NDTime;


// validation func
int parse_int_strict(const char* arg, const std::string& name) {
    try {
        size_t pos;
        int value = std::stoi(arg, &pos);

        if (pos != std::string(arg).length())
            throw std::invalid_argument("extra characters");

        return value;
    } catch (...) {
        std::cerr << "Error: parameter " << name << " must be a valid integer. Received: " << arg << "\n";
        exit(1);
    }
}

float parse_float_strict(const char* arg, const std::string& name) {
    try {
        size_t pos;
        float value = std::stof(arg, &pos);

        if (pos != std::string(arg).length())
            throw std::invalid_argument("extra characters");

        return value;
    } catch (...) {
        std::cerr << "Error: parameter " << name << " must be a valid number. Received: " << arg << "\n";
        exit(1);
    }
}

float generateBudget(float lower, float upper)
{
    static bool seeded = false;
    static std::mt19937 rng;
    if (!seeded) {
        const char* env = std::getenv("SMART_SEED");
        unsigned int seed = 123u;
        if (env != nullptr) {
            try { seed = static_cast<unsigned int>(std::stoul(std::string(env))); } catch (...) { seed = 123u; }
        }
        rng.seed(seed + 104729u);
        seeded = true;
    }
    std::uniform_real_distribution<float> dist(lower, upper);
    return dist(rng);
}

/***** Define input port for coupled models *****/
struct in_initialPI_ABP : public in_port<Message_initialPI_t> // Informacion inicial del producto
{
};
/***** Define output ports for coupled model *****/
struct out_bid_ABP : public out_port<Message_bid_t> // Ofertas de los clientes
{
};
struct out_roundResult_ABP : public out_port<Message_roundResult_t> // Resultado de la ronda
{
};
struct out_finalResult_ABP : public out_port<Message_finalResult_t> // Resultado de la subasta
{
};

/****** Input Reader atomic model declaration *******************/
template <typename T>
class InputReader_initialPI_t : public iestream_input<Message_initialPI_t, T>
{
public:
    InputReader_initialPI_t() = default;
    InputReader_initialPI_t(const char *file_path) : iestream_input<Message_initialPI_t, T>(file_path) {}
};

int main(int argc, char **argv)
{
    // MAIN ARGUMENT PARSING
    int num_affective_clients = -1;
    int num_rational_clients  = -1;
    float P_MIN = -1.0f;
    float P_MAX = -1.0f;

    int opt;
    while ((opt = getopt(argc, argv, "a:r:l:u:")) != -1)
    {
        switch (opt)
        {
            case 'a':
                num_affective_clients = parse_int_strict(optarg, "-a");
                break;
            case 'r':
                num_rational_clients = parse_int_strict(optarg, "-r");
                break;
            case 'l':
                P_MIN = parse_float_strict(optarg, "-l");
                break;
            case 'u':
                P_MAX = parse_float_strict(optarg, "-u");
                break;
            default:
                std::cerr << "Uso: " << argv[0]
                        << " -a num_afectivos -r num_racionales -l Pmin -u Pmax input_file run_id\n";
                return 1;
        }
    }

    // check number of flags
    if (num_affective_clients < 0 || num_rational_clients < 0 || P_MIN < 0 || P_MAX < 0) {
        std::cerr << "Error: missing required parameters.\n";
        std::cerr << "Uso: " << argv[0]
                << " -a num_afectivos -r num_racionales -l Pmin -u Pmax input_file run_id\n";
        return 1;
    }

    // check ranges
    if (num_affective_clients == 0 && num_rational_clients == 0) {
        std::cerr << "Error: At least one client is required.\n";
        return 1;
    }

    if (P_MIN >= P_MAX) {
        std::cerr << "Error: Pmin must be less than Pmax. Received: "
                << P_MIN << " >= " << P_MAX << "\n";
        return 1;
    }
#if defined(SMART_HEURISTICA) && (SMART_HEURISTICA != 0)
    if (num_affective_clients != 0 || num_rational_clients < 1) {
        std::cerr << "Error: SMART_HEURISTICA requires -a 0 and -r >= 1 (agent 1 applies the heuristic).\n";
        return 1;
    }
#endif

    // posicional args
    if (optind + 2 > argc) {
        std::cerr << "Error: missing input_file or run_id.\n";
        std::cerr << "Uso: " << argv[0]
                << " -a num_afectivos -r num_racionales -l Pmin -u Pmax input_file run_id\n";
        return 1;
    }

    std::string input_file = argv[optind];
    std::string run_id     = argv[optind + 1];

    // output directory
    int output_dir = (num_affective_clients > 1 || num_rational_clients > 1) ? 2 : 1;
    std::string base_dir = "../casos_de_estudio/caso_de_estudio_" + std::to_string(output_dir);

    // output paths
    std::string messages_filename = base_dir + "/messages/ABP_output_messages_" + run_id + ".csv";
    std::string state_filename = base_dir + "/states/ABP_output_state_" + run_id + ".csv";

    /****** Input Reader atomic model instantiation *******************/
    string input = input_file;
    const char *i_input = input.c_str();

    shared_ptr<dynamic::modeling::model> input_reader = dynamic::translate::make_dynamic_atomic_model<InputReader_initialPI_t, TIME, const char *>("input_reader", move(i_input));
    /****** Auctioneer Instantiation *******************/
#if defined(SMART_CIERRE_ALT) && (SMART_CIERRE_ALT != 0)
    shared_ptr<dynamic::modeling::model> auctioneer_model = dynamic::translate::make_dynamic_atomic_model<AuctioneerCierreAlt, TIME>("auctioneer_model");
#else
    shared_ptr<dynamic::modeling::model> auctioneer_model = dynamic::translate::make_dynamic_atomic_model<Auctioneer, TIME>("auctioneer_model");
#endif
    /****** Dynamic Instantiation of Affective and Rational Clients *******************/
    vector<shared_ptr<dynamic::modeling::model>> affective_clients;
    vector<shared_ptr<dynamic::modeling::model>> rational_clients;

    for (int i = 1; i <= num_affective_clients; i++)
    {
        float randomBudget = generateBudget(P_MIN, P_MAX);
        affective_clients.push_back(dynamic::translate::make_dynamic_atomic_model<Affective, TIME, int, float>("affective_" + to_string(i), move(i), move(randomBudget)));
    }

    for (int i = num_affective_clients + 1; i <= num_rational_clients + num_affective_clients; i++)
    {
        float randomBudget = generateBudget(P_MIN, P_MAX);
#if defined(SMART_HEURISTICA) && (SMART_HEURISTICA != 0)
        if (i == 1) // agent 1 applies the heuristic (same budget and interests as a rational agent 1)
        {
#if SMART_HEURISTICA == 1
            rational_clients.push_back(dynamic::translate::make_dynamic_atomic_model<Shading, TIME, int, float>("shading_" + to_string(i), move(i), move(randomBudget)));
#elif SMART_HEURISTICA == 2
            rational_clients.push_back(dynamic::translate::make_dynamic_atomic_model<RandomHeur, TIME, int, float>("random_" + to_string(i), move(i), move(randomBudget)));
#elif SMART_HEURISTICA == 3
            rational_clients.push_back(dynamic::translate::make_dynamic_atomic_model<PlanFijo, TIME, int, float>("planfijo_" + to_string(i), move(i), move(randomBudget)));
#else
#error "SMART_HEURISTICA must be 0, 1 (shading), 2 (random) or 3 (fixed schedule)"
#endif
            continue;
        }
#endif
        rational_clients.push_back(dynamic::translate::make_dynamic_atomic_model<Rational, TIME, int, float>("rational_" + to_string(i), move(i), move(randomBudget)));
    }

    /******* ABP SIMULATOR COUPLED MODEL ********/
    dynamic::modeling::Ports iports_ABP = {typeid(in_initialPI_ABP)};
    dynamic::modeling::Ports oports_ABP = {typeid(out_roundResult_ABP), typeid(out_finalResult_ABP)};

    dynamic::modeling::Models submodels_ABP = {auctioneer_model};
    submodels_ABP.insert(submodels_ABP.end(), affective_clients.begin(), affective_clients.end());
    submodels_ABP.insert(submodels_ABP.end(), rational_clients.begin(), rational_clients.end());

    // EICs (External Input Couplings)
    dynamic::modeling::EICs eics_ABP = {
        cadmium::dynamic::translate::make_EIC<in_initialPI_ABP, Auctioneer_defs::in_initialPI>("auctioneer_model")};

    // EOCs (External Output Couplings)
    dynamic::modeling::EOCs eocs_ABP = {
        dynamic::translate::make_EOC<Auctioneer_defs::out_roundResult, out_roundResult_ABP>("auctioneer_model"),
        dynamic::translate::make_EOC<Auctioneer_defs::out_finalResult, out_finalResult_ABP>("auctioneer_model")};

    // ICs (Internal Couplings)
    dynamic::modeling::ICs ics_ABP;

    // Auctioneer sends products to customers
    // Auctioneer -> Clients (initialPI)
    for (const auto &affective : affective_clients)
    {
        ics_ABP.push_back(dynamic::translate::make_IC<
                          Auctioneer_defs::out_initialPI,
                          Client_defs::in_initialPI>("auctioneer_model", affective->get_id()));
    }

    for (const auto &rational : rational_clients)
    {
        ics_ABP.push_back(dynamic::translate::make_IC<
                          Auctioneer_defs::out_initialPI,
                          Client_defs::in_initialPI>("auctioneer_model", rational->get_id()));
    }

    // Clients -> Auctioneer (bids)
    for (const auto &affective : affective_clients)
    {
        ics_ABP.push_back(dynamic::translate::make_IC<
                          Client_defs::out_bid,
                          Auctioneer_defs::in_bid>(affective->get_id(), "auctioneer_model"));
    }

    for (const auto &rational : rational_clients)
    {
        ics_ABP.push_back(dynamic::translate::make_IC<
                          Client_defs::out_bid,
                          Auctioneer_defs::in_bid>(rational->get_id(), "auctioneer_model"));
    }

    // Auctioneer -> Clients (roundResult)
    for (const auto &affective : affective_clients)
    {
        ics_ABP.push_back(dynamic::translate::make_IC<
                          Auctioneer_defs::out_roundResult,
                          Client_defs::in_roundResult>("auctioneer_model", affective->get_id()));
    }

    for (const auto &rational : rational_clients)
    {
        ics_ABP.push_back(dynamic::translate::make_IC<
                          Auctioneer_defs::out_roundResult,
                          Client_defs::in_roundResult>("auctioneer_model", rational->get_id()));
    }

    // Auctioneer -> Clients (finalResult)
    for (const auto &affective : affective_clients)
    {
        ics_ABP.push_back(dynamic::translate::make_IC<
                          Auctioneer_defs::out_finalResult,
                          Client_defs::in_finalResult>("auctioneer_model", affective->get_id()));
    }

    for (const auto &rational : rational_clients)
    {
        ics_ABP.push_back(dynamic::translate::make_IC<
                          Auctioneer_defs::out_finalResult,
                          Client_defs::in_finalResult>("auctioneer_model", rational->get_id()));
    }

    shared_ptr<dynamic::modeling::coupled<TIME>> ABP_SIMULATOR;
    ABP_SIMULATOR = make_shared<dynamic::modeling::coupled<TIME>>(
        "ABP_SIMULATOR", submodels_ABP, iports_ABP, oports_ABP, eics_ABP, eocs_ABP, ics_ABP);

    /******* TOP COUPLED MODEL ********/
    dynamic::modeling::Ports iports_TOP = {};
    dynamic::modeling::Ports oports_TOP = {typeid(out_roundResult_ABP), typeid(out_finalResult_ABP)};

    dynamic::modeling::Models submodels_TOP = {ABP_SIMULATOR, input_reader};

    dynamic::modeling::EICs eics_TOP = {};
    dynamic::modeling::EOCs eocs_TOP = {
        dynamic::translate::make_EOC<out_roundResult_ABP, out_roundResult_ABP>("ABP_SIMULATOR"),
        dynamic::translate::make_EOC<out_finalResult_ABP, out_finalResult_ABP>("ABP_SIMULATOR")};

    dynamic::modeling::ICs ics_TOP = {
        dynamic::translate::make_IC<iestream_input_defs<Message_initialPI_t>::out, in_initialPI_ABP>("input_reader", "ABP_SIMULATOR")};

    shared_ptr<dynamic::modeling::coupled<TIME>> TOP;
    TOP = make_shared<dynamic::modeling::coupled<TIME>>(
        "TOP", submodels_TOP, iports_TOP, oports_TOP, eics_TOP, eocs_TOP, ics_TOP);

    /*************** Loggers *******************/
    static ofstream out_messages(messages_filename);
    struct oss_sink_messages
    {
        static ostream &sink()
        {
            return out_messages;
        }
    };
    static ofstream out_state(state_filename);
    struct oss_sink_state
    {
        static ostream &sink()
        {
            return out_state;
        }
    };

    using state = logger::logger<logger::logger_state, dynamic::logger::formatter<TIME>, oss_sink_state>;
    using log_messages = logger::logger<logger::logger_messages, dynamic::logger::formatter<TIME>, oss_sink_messages>;
    using global_time_mes = logger::logger<logger::logger_global_time, dynamic::logger::formatter<TIME>, oss_sink_messages>;
    using global_time_sta = logger::logger<logger::logger_global_time, dynamic::logger::formatter<TIME>, oss_sink_state>;
    using logger_top = logger::multilogger<state, log_messages, global_time_mes, global_time_sta>;

    /************** Runner call ************************/
    dynamic::engine::runner<NDTime, logger_top> r(TOP, {0});
    r.run_until_passivate();

    return 0;
}