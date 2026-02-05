#ifndef _AFFECTIVE_HPP__
#define _AFFECTIVE_HPP__

#include <cadmium/modeling/ports.hpp>
#include <cadmium/modeling/message_bag.hpp>
#include "functions.hpp" // Shared utility functions
#include "../data_structures/message.hpp"
#include "client.hpp"
#include <limits>
#include <assert.h>
#include <string>
#include <random>
#include <unordered_map>

using namespace cadmium;
using namespace std;

// Random generators for affective updates
inline static std::random_device rd;
inline static std::mt19937 gen(rd());
inline static std::uniform_real_distribution<float> randInc(1.0f, 1.2f);
inline static std::uniform_real_distribution<float> randDec(0.3f, 0.5f);

// Affective agent class inheriting from Client
template <typename TIME>
class Affective : public Client<TIME>
{
public:
    using input_ports = typename Client<TIME>::input_ports;
    using output_ports = typename Client<TIME>::output_ports;

    // Update utility based on affective state (anxiety and frustration)
    void updateUtilityAffective(Utility &utility, int subastadoID, vector<Alphas> &alphas, const vector<int> &productIDs, int win, Emotion &anxiety, Emotion &frustration)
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

        // Get original alphas for remaining products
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
        auto it = find_if(alphas.begin(), alphas.end(), [subastadoID](const Alphas &a) { return a.id == subastadoID; });

        if (it != alphas.end())
        {
            float alphaOriginal = it->alpha;
            float alphaAdjusted = alphaOriginal * (1.0f + anxiety.scaled + frustration.scaled);
            float resultado;
            float weightA = 0.4f;
            float weightF = 0.4f;
            float penalty = weightA * anxiety.scaled + weightF * frustration.scaled;

            if (win == 1)
            {
                resultado = log(pow(2.0f, alphaAdjusted)); // log((1 + 1)^alphaAdjusted)
            }
            else
            {
                resultado = log(1.0f) - penalty; // No win minus penalty
            }

            utility.real = max(0.0f, utility.real + resultado);
        }
    }

    // Update reserve prices considering affective states
    void updateReservePriceAffective(vector<ReservePrice> &reservePrices, const vector<Alphas> &alphas, const vector<int> &productIDs, float totalBudget, int subastadoID, Emotion &anxiety, Emotion &frustration)
    {
        vector<int> remainingProductIDs;
        unordered_map<int, float> alphaAdjustedMap;
        float totalAlpha = 0.0f;

        for (int id : productIDs)
        {
            if (this->memory.find(id) == this->memory.end())
            {
                remainingProductIDs.push_back(id);
            }
        }

        for (int id : remainingProductIDs)
        {
            auto it = find_if(alphas.begin(), alphas.end(), [id](const Alphas &a) { return a.id == id; });
            if (it != alphas.end())
            {
                float adjustedAlpha = (id == subastadoID) ? it->alpha * (1.0 + anxiety.scaled + frustration.scaled) : it->alpha;
                alphaAdjustedMap[id] = adjustedAlpha;
                totalAlpha += adjustedAlpha;
            }
        }

        // Update reserve prices for remaining products
        for (auto &rp : reservePrices)
        {
            if (this->memory.find(rp.id) != this->memory.end())
            {
                rp.price = 0.0f; // Already auctioned
            }
            else
            {
                rp.price = roundTo((alphaAdjustedMap[rp.id] / totalAlpha) * totalBudget, 3);
            }
        }
    }

    // Update frustration based on auction result
    void updateFrustration(float winner, int clientID, Emotion &frustration)
    {
        const float MAX_F = 10.0f;
        const float wd = 1.5f;
        const float wi = 1.5f;

        if (winner == clientID)
        {
            float dec = randDec(gen);
            frustration.real = max(0.0f, (frustration.real - dec * wd));
        }
        else
        {
            float inc = randInc(gen);
            frustration.real = min(MAX_F, (frustration.real + inc * wi));
        }

        frustration.scaled = roundTo(normalize(frustration.real, 0, MAX_F), 3);
    }

    void resetAnxiety(Emotion &anxiety)
    {
        anxiety.real = 0;
        anxiety.scaled = 0;
    }

    void updateAnxiety(Emotion &anxiety)
    {
        const float MAX_A = 10.0f;
        uniform_real_distribution<float> dis(1.0f, 1.2f);
        float factor = dis(gen);
        anxiety.real = min(MAX_A, anxiety.real + factor);
        anxiety.scaled = normalize(anxiety.real, 0, MAX_A);
    }

    // Override reserve price update
    void updateReservePrice(vector<ReservePrice> &reservePrices,
                            vector<Alphas> &alphas,
                            const std::vector<int> &productIDs,
                            float totalBudget,
                            int subastadoID) override
    {
        updateReservePriceAffective(reservePrices, alphas, productIDs, totalBudget, subastadoID,
                                    this->state.anxiety, this->state.frustration);
    }

    // Override utility update
    void updateUtility(Utility &utility,
                       int subastadoID,
                       vector<Alphas> &alphas,
                       const vector<int> &productIDs,
                       int win) override
    {
        updateUtilityAffective(utility, subastadoID, alphas, productIDs, win,
                               this->state.anxiety, this->state.frustration);
    }

    // Post-decision update: increase anxiety if a decision was made
    void postDecisionUpdate() override
    {
        if (this->state.decision)
        {
            updateAnxiety(this->state.anxiety);
        }
    }

    void processIPI(const Message_initialPI_t &p) override
    {
        updateReservePrice(
            this->state.reservePrices,
            this->state.alphas,
            getRandomProducts(),
            this->state.totalBudget,
            this->state.currentProductID);
        this->state.decision = this->getDecision(this->state.currentBestPrice, this->state.reservePrices, this->state.currentProductID);
        resetAnxiety(this->state.anxiety);
    }

    void processRR(const Message_roundResult_t &r) override
    {
        this->state.decision = this->getDecision(this->state.currentBestPrice,
                                                 this->state.reservePrices, this->state.currentProductID);
    }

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

        this->state.utility.scaled = max(
            0.0f,
            roundTo(
                normalize(
                    this->state.utility.real,
                    this->initialUtility(),
                    this->maxUtility(this->state.alphas, getRandomProducts())),
                2));

        // Update frustration based on outcome
        updateFrustration(f.winnerID, this->state.agentID, this->state.frustration);

        this->state.waitingNextProduct = this->waitingNextProduct();
        this->state.decision = false;
    }

public:
    Affective() = default;

    Affective(int id, float budget) noexcept
        : Client<TIME>(id, budget) // Initialize parent state
    {
    }

    // Inherit parent transition functions
    using Client<TIME>::internal_transition;
    using Client<TIME>::external_transition;
    using Client<TIME>::confluence_transition;
    using Client<TIME>::output;
    using Client<TIME>::time_advance;
};

#endif