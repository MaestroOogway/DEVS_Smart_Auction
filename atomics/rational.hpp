#ifndef _RATIONAL_HPP__
#define _RATIONAL_HPP__

#include <cadmium/modeling/ports.hpp>
#include <cadmium/modeling/message_bag.hpp>
#include "functions.hpp"
#include "../data_structures/message.hpp"
#include "client.hpp"
#include <limits>
#include <assert.h>
#include <string>
#include <random>

using namespace cadmium;
using namespace std;

// Rational agent class inheriting from Client
template <typename TIME>
class Rational : public Client<TIME>
{
public:
    using input_ports = typename Client<TIME>::input_ports;
    using output_ports = typename Client<TIME>::output_ports;

    // Update utility based on rational strategy
    void updateUtilityRational(Utility &utility, int subastadoID, vector<Alphas> &alphas, const vector<int> &productIDs, int win)
    {
        vector<int> remainingProductIDs;
        vector<float> remainingAlphas;

        // Filter products that have not yet been auctioned
        for (int id : productIDs)
        {
            if (this->memory.find(id) == this->memory.end())
            {
                remainingProductIDs.push_back(id);
            }
        }

        // Get alphas of remaining products
        for (int id : remainingProductIDs)
        {
            for (const auto &alpha : alphas)
            {
                if (alpha.id == id)
                {
                    remainingAlphas.push_back(alpha.alpha);
                    break;
                }
            }
        }

        // Find alpha of the currently auctioned product
        auto it = std::find_if(alphas.begin(), alphas.end(), [subastadoID](const Alphas &a)
                               { return a.id == subastadoID; });
        if (it != alphas.end())
        {
            float alphaActual = it->alpha;
            float resultado = pow(1 + win, alphaActual); // Utility increment based on win
            utility.real *= resultado;
        }
    }

    // Update reserve prices using rational strategy
    void updateReservePriceRational(vector<ReservePrice> &reservePrices, vector<Alphas> &alphas, const vector<int> &productIDs, float totalBudget, int subastadoID)
    {
        vector<int> remainingProductIDs;
        float totalAlpha = 0.0f;

        // Filter products not yet auctioned
        for (int id : productIDs)
        {
            if (this->memory.find(id) == this->memory.end())
            {
                remainingProductIDs.push_back(id);
            }
        }

        // Calculate total alpha of remaining products
        for (int id : remainingProductIDs)
        {
            auto it = find_if(alphas.begin(), alphas.end(), [id](const Alphas &a) { return a.id == id; });
            if (it != alphas.end())
            {
                totalAlpha += it->alpha;
            }
        }

        // Update reserve prices only for remaining products
        for (auto &rp : reservePrices)
        {
            if (this->memory.find(rp.id) != this->memory.end())
            {
                rp.price = 0.0f; // Already auctioned product has no reserve price
            }
            else
            {
                auto it = find_if(alphas.begin(), alphas.end(), [rp](const Alphas &a) { return a.id == rp.id; });
                if (it != alphas.end())
                {
                    rp.price = roundTo((it->alpha / totalAlpha) * totalBudget, 3);
                }
            }
        }
    }

    // Override virtual methods from Client
    void updateReservePrice(vector<ReservePrice> &reservePrices,
                            vector<Alphas> &alphas,
                            const std::vector<int> &productIDs,
                            float totalBudget,
                            int subastadoID) override
    {
        updateReservePriceRational(reservePrices, alphas, productIDs, totalBudget, subastadoID);
    }

    void updateUtility(Utility &utility,
                       int subastadoID,
                       vector<Alphas> &alphas,
                       const vector<int> &productIDs,
                       int win) override
    {
        updateUtilityRational(utility, subastadoID, alphas, productIDs, win);
    }

    // Process initial product info
    void processIPI(const Message_initialPI_t &p) override
    {
        updateReservePrice(
            this->state.reservePrices,
            this->state.alphas,
            getRandomProducts(),
            this->state.totalBudget,
            this->state.currentProductID);
        this->state.decision = this->getDecision(this->state.currentBestPrice, this->state.reservePrices, this->state.currentProductID);
    }

    // Process round result
    void processRR(const Message_roundResult_t &r) override
    {
        this->state.decision = this->getDecision(this->state.currentBestPrice,
                                                 this->state.reservePrices,
                                                 this->state.currentProductID);
    }

    // Process final auction result
    void processFR(const Message_finalResult_t &f) override
    {
        if (f.winnerID == this->state.agentID)
        {
            this->state.totalBudget = this->updateTotalBudget(f.bestPrice, this->state.totalBudget);
            this->state.moneySpent = this->updateMoneySpent(f.bestPrice, this->state.moneySpent);
            this->state.purchasedProducts.push_back(1);
        }
        else
        {
            this->state.purchasedProducts.push_back(0);
        }

        // Update utility
        updateUtility(
            this->state.utility,
            this->state.currentProductID,
            this->state.alphas,
            getRandomProducts(),
            (f.winnerID == this->state.agentID));

        this->state.utility.scaled = roundTo(
            normalize(
                this->state.utility.real,
                this->initialUtility(),
                this->maxUtility(this->state.alphas, getRandomProducts())),
            2);

        this->state.waitingNextProduct = this->waitingNextProduct();
        this->state.decision = false;
    }

public:
    Rational() = default;

    Rational(int id, float budget) noexcept
        : Client<TIME>(id, budget) // Call parent constructor
    {
        // No additional initialization needed
    }

    // Inherit parent transition functions
    using Client<TIME>::internal_transition;
    using Client<TIME>::external_transition;
    using Client<TIME>::confluence_transition;
    using Client<TIME>::output;
    using Client<TIME>::time_advance;
};

#endif
