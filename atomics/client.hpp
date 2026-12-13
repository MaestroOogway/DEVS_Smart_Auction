#ifndef _CLIENT_HPP__
#define _CLIENT_HPP__

#include <cadmium/modeling/ports.hpp>
#include <cadmium/modeling/message_bag.hpp>
#include "../data_structures/message.hpp"
#include "functions.hpp"

using namespace cadmium;
using namespace std;

// ######################  STRUCTS ##########################

// Emotion structure
struct Emotion
{
    float real;   // [1..n] raw value
    float scaled; // [0..1] normalized value
};

// Alpha value per product
struct Alphas
{
    int id;       // Product ID
    float alpha;  // Alpha value
};

// Reserve price per product
struct ReservePrice
{
    int id;       // Product ID
    float price;  // Reserve price
};

// Utility structure
struct Utility
{
    float real;   // [1..n] raw utility
    float scaled; // [0..1] normalized utility
};

// Client port definition
struct Client_defs
{
    struct in_initialPI : public in_port<Message_initialPI_t> {};   // Receive initial product info
    struct in_roundResult : public in_port<Message_roundResult_t> {}; // Receive round result
    struct in_finalResult : public in_port<Message_finalResult_t> {}; // Receive final auction result
    struct out_bid : public out_port<Message_bid_t> {};             // Send bid to auctioneer
};

template <typename TIME>
class Client
{
public:
    std::set<int> memory; // Memory of products already participated

    // Pure virtual functions for child classes
    virtual void updateReservePrice(
        vector<ReservePrice> &reservePrices,
        vector<Alphas> &alphas,
        const std::vector<int> &productIDs,
        float totalBudget,
        int subastadoID) = 0;

    virtual void updateUtility(
        Utility &utility,
        int subastadoID,
        vector<Alphas> &alphas,
        const vector<int> &productIDs,
        int win) = 0;

    virtual void processIPI(const Message_initialPI_t &p) = 0;  // Process initial product info
    virtual void processRR(const Message_roundResult_t &r) = 0;  // Process round result
    virtual void processFR(const Message_finalResult_t &f) = 0;  // Process final result

    virtual void postDecisionUpdate() {} // Optional additional updates after decision

    // Study case 1: all agents share the same alphas
    vector<Alphas> generateSameAlphas()
    {
        std::seed_seq seq{getSharedSeed()};
        std::mt19937 gen(seq);
        std::uniform_real_distribution<float> dis(0.0f, 1.0f);

        vector<Alphas> alphas(100);
        for (int i = 0; i < 100; ++i)
        {
            alphas[i].id = i + 1;
            alphas[i].alpha = roundTo(dis(gen), 2);
        }
        return alphas;
    }

    // Study case 2: each agent has distinct but consistent alphas
    vector<Alphas> generateAlphasPerAgent()
    {
        std::seed_seq seq{getSharedSeed(), static_cast<unsigned int>(state.agentID)};
        std::mt19937 gen(seq);
        std::uniform_real_distribution<float> dis(0.0f, 1.0f);

        vector<Alphas> alphas(100);
        for (int i = 0; i < 100; ++i)
        {
            alphas[i].id = i + 1;
            alphas[i].alpha = roundTo(dis(gen), 2);
        }
        return alphas;
    }

    // Calculate maximum utility for a set of products
    float maxUtility(const vector<Alphas> &alphas, const vector<int> &ids)
    {
        vector<float> selectedAlphas; // Select only alphas corresponding to IDs
        float utility = 1.0f;

        for (int id : ids)
        {
            for (const auto &alpha : alphas)
            {
                if (alpha.id == id)
                {
                    selectedAlphas.push_back(alpha.alpha);
                    break;
                }
            }
        }

        for (float alpha : selectedAlphas)
        {
            utility *= pow(2.0f, alpha); // Compute utility as product of 2^alpha
        }

        return roundTo(utility, 2);
    }

    // Calculate initial reserve prices for products based on alphas and total budget
    vector<ReservePrice> initialReservePrices(const vector<Alphas> &alphas, const vector<int> &ids, float totalBudget)
    {
        vector<ReservePrice> reservePrices;
        vector<float> selectedAlphas;
        for (int id : ids)
        {
            for (const auto &alpha : alphas)
            {
                if (alpha.id == id)
                {
                    selectedAlphas.push_back(alpha.alpha);
                    break;
                }
            }
        }

        float sumAlphas = accumulate(selectedAlphas.begin(), selectedAlphas.end(), 0.0f);

        for (size_t i = 0; i < ids.size(); ++i)
        {
            ReservePrice rp;
            rp.id = ids[i];
            rp.price = (selectedAlphas[i] / sumAlphas) * totalBudget; // Allocate budget proportionally
            reservePrices.push_back(rp);
        }
        return reservePrices;
    }

    // Agent is waiting for next product
    bool waitingNextProduct() { return true; }

    // Update total budget after purchase
    float updateTotalBudget(float salePrice, float totalBudget)
    {
        return totalBudget - salePrice;
    }

    // Update money spent
    float updateMoneySpent(float buyPrice, float moneySpent)
    {
        return moneySpent + buyPrice;
    }

    // Initial utility is 1
    float initialUtility()
    {
        return 1.0f;
    }

    // Determine if agent will make a bid based on best price and reserve prices
    bool getDecision(float bestPrice, const vector<ReservePrice> &reservePrices, int productID)
    {
        for (const auto &entry : reservePrices)
        {
            if (entry.id == productID)
            {
                return entry.price >= bestPrice;
            }
        }
        return false;
    }

    // Ports
    using input_ports = tuple<typename Client_defs::in_initialPI, typename Client_defs::in_roundResult, typename Client_defs::in_finalResult>;
    using output_ports = tuple<typename Client_defs::out_bid>;

    // Agent state variables
    struct state_type
    {
        int agentID, currentProductID;
        float totalBudget, moneySpent, currentBestPrice;
        bool activeModel, decision, waitingNextProduct;
        Emotion anxiety, frustration;
        Utility utility;
        vector<Alphas> alphas;
        vector<ReservePrice> reservePrices;
        vector<int> purchasedProducts;
    } state;

    // Constructor
    Client() = default;
    Client(int id, float budget) noexcept
    {
        state.agentID = id;
        state.totalBudget = budget;
        state.moneySpent = 0;
        state.anxiety.real = state.anxiety.scaled = 0;
        state.frustration.real = state.frustration.scaled = 0;
        state.activeModel = false;
        state.decision = false;
        state.waitingNextProduct = false;
        state.purchasedProducts.clear();
        //Case 1 : Base case when agents have the same interest for products 
        //state.alphas = generateSameAlphas();
        //Case 2 : Diferent alphas for all agents 
        state.alphas = generateAlphasPerAgent();
        state.utility.real = initialUtility();
        state.utility.scaled = normalize(state.utility.real, initialUtility(), maxUtility(state.alphas, getRandomProducts()));
        state.reservePrices = initialReservePrices(state.alphas, getRandomProducts(), state.totalBudget);
    }

    // Internal transition: updates memory and deactivates model
    void internal_transition()
    {
        if (state.waitingNextProduct)
        {
            memory.insert(state.currentProductID);
            state.waitingNextProduct = false;
        }
        state.activeModel = false;
    }

    // External transition: handles incoming messages
    void external_transition(TIME e, typename make_message_bags<input_ports>::type mbs)
    {
        state.activeModel = true;
        if (!get_messages<typename Client_defs::in_initialPI>(mbs).empty())
        {
            auto productInfo = get_messages<typename Client_defs::in_initialPI>(mbs)[0];
            state.currentProductID = productInfo.productID;
            state.currentBestPrice = productInfo.initialPrice;
            processIPI(productInfo); // Implemented by child classes
        }
        else if (!get_messages<typename Client_defs::in_roundResult>(mbs).empty())
        {
            auto roundResult = get_messages<typename Client_defs::in_roundResult>(mbs)[0];
            state.currentBestPrice = roundResult.bestPrice;
            processRR(roundResult); // Implemented by child classes
        }
        else if (!get_messages<typename Client_defs::in_finalResult>(mbs).empty())
        {
            auto finalResult = get_messages<typename Client_defs::in_finalResult>(mbs)[0];
            processFR(finalResult); // Implemented by child classes
        }
        postDecisionUpdate(); // Optional updates after decision
    }

    // Confluence transition: internal followed by external
    void confluence_transition(TIME e, typename make_message_bags<input_ports>::type mbs)
    {
        internal_transition();
        external_transition(TIME(), move(mbs));
    }

    // Output function: generates bid message
    typename make_message_bags<output_ports>::type output() const
    {
        typename make_message_bags<output_ports>::type bags;
        vector<Message_bid_t> bag_port_out;
        Message_bid_t msg;
        msg.clientID = state.agentID;
        msg.productID = state.waitingNextProduct ? 0 : state.currentProductID;
        msg.priceProposal = state.decision ? state.currentBestPrice : 0;
        msg.decision = state.waitingNextProduct ? 1 : state.decision;
        bag_port_out.push_back(msg);
        get_messages<typename Client_defs::out_bid>(bags) = bag_port_out;
        return bags;
    }

    // Time advance function
    TIME time_advance() const
    {
        return state.activeModel ? TIME("00:00:05:000") : numeric_limits<TIME>::infinity();
    }

    friend ostringstream &operator<<(ostringstream &os, const typename Client<TIME>::state_type &i)
    {
        os << " IdAgent: " << i.agentID
           << " | Wait Next Product: " << (i.waitingNextProduct ? "true" : "false")
           << " | TotalBudget: " << i.totalBudget
           << " | Utility: " << i.utility.scaled
           << " | N: " << i.purchasedProducts.size()
           << " | Anxiety: " << i.anxiety.scaled
           << " | Frustration: " << i.frustration.scaled
           << " | Purchased: [";
        for (size_t idx = 0; idx < i.purchasedProducts.size(); ++idx)
        {
            os << i.purchasedProducts[idx];
            if (idx != i.purchasedProducts.size() - 1)
                os << ", ";
        }
        os << "]";
        os << " | ReservePrice for Current Product: ";
        for (const auto &reserve : i.reservePrices)
        { // Find actual reserve price
            if (reserve.id == i.currentProductID)
            {
                os << "[ ID Product N°" << reserve.id << " : " << reserve.price << " ] ";
                break; // Break the for just because we need to show the one
            }
        }
        for (const auto &alpha : i.alphas)
        {
            if (alpha.id == i.currentProductID)
            {
                os << "[ Alpha N°" << alpha.id << " : " << alpha.alpha << " ] ";
                break;
            }
        }
        os << "| UtilityReal: " << i.utility.real; // log output only; last field of the line
        return os;
    }
};

#endif