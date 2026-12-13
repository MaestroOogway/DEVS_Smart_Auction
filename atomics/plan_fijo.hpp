// Fixed-schedule agent: a non-affective control.
// Only included with -DSMART_HEURISTICA=3; see top_model/main.cpp. Client, Rational, Affective and the
// heuristics are not modified.
//
// Rule: the reservation price of the affective agent, Equation (12), with a weight that depends only on the
// position k of the product in the sequence (k = order of announcement in the replication, from 1). At the
// announcement, the interest of the current product is multiplied by m_k instead of by 1 + Phi'_a + Phi'_f:
//     p = roundTo( alpha_g m_k / (alpha_g m_k + sum of the alphas of the remaining products) * Y, 3 )
// with the same arithmetic (float) and rounding as Affective::updateReservePriceAffective. It is computed
// once, at the announcement. There are no affective states: it does not react to rounds, losses or awards.
// Everything else (budget, acceptance c <= p, utility, memory, ports, times) is inherited from Rational.
//
// -DPLAN_FIJO_PESOS_UNO=1 sets every m_k to 1: only for testing, because the agent must then behave as the
// rational agent.
//
// Auxiliary output (does not change the model), one line per announcement on stdout, with the exact values:
//   HEUR;tipo=plan_fijo;agente=<id>;producto=<id>;k=..;m=..;c0=..;suma=..;Y=..;pR=..;umbral=..;decision=<0|1>

#ifndef _PLAN_FIJO_HPP__
#define _PLAN_FIJO_HPP__

#include "rational.hpp"
#include <cstdio>
#include <cstdlib>
#include <unordered_map>

#ifndef PLAN_FIJO_PESOS_UNO
#define PLAN_FIJO_PESOS_UNO 0
#endif

constexpr int PLAN_FIJO_N = 10;
// Average of 1 + Phi'_a + Phi'_f of the full affective agent in the core experiment (seeds 1-100).
constexpr float PLAN_FIJO_PESOS[PLAN_FIJO_N] = {
    1.0000f, 1.6236f, 1.7470f, 1.8577f, 1.8969f, 1.8987f, 2.0155f, 2.0522f, 2.1790f, 2.3517f};

// m_k. The schedule is defined for 10 products only: outside 1..10 the program stops instead of extrapolating.
inline float plan_fijo_peso(int k)
{
    if (k < 1 || k > PLAN_FIJO_N)
    {
        std::fprintf(stderr, "Error: fixed schedule defined for k = 1..%d; k = %d was requested.\n", PLAN_FIJO_N, k);
        std::exit(1);
    }
    return PLAN_FIJO_PESOS_UNO ? 1.0f : PLAN_FIJO_PESOS[k - 1];
}

template <typename TIME>
class PlanFijo : public Rational<TIME>
{
public:
    using input_ports = typename Rational<TIME>::input_ports;
    using output_ports = typename Rational<TIME>::output_ports;

    int posicion = 0;        // k of the current product (announcements received)
    float sumaPesos = 0.0f;  // denominator of Equation (12) at the last announcement (only for the record)

    // As Affective::updateReservePriceAffective, with m_k instead of (1 + anxiety + frustration)
    void updateReservePrice(vector<ReservePrice> &reservePrices,
                            vector<Alphas> &alphas,
                            const std::vector<int> &productIDs,
                            float totalBudget,
                            int subastadoID) override
    {
        const float peso = plan_fijo_peso(posicion);
        vector<int> remainingProductIDs;
        std::unordered_map<int, float> alphaAdjustedMap;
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
                float adjustedAlpha = (id == subastadoID) ? it->alpha * peso : it->alpha;
                alphaAdjustedMap[id] = adjustedAlpha;
                totalAlpha += adjustedAlpha;
            }
        }
        sumaPesos = totalAlpha;

        for (auto &rp : reservePrices)
        {
            if (this->memory.find(rp.id) != this->memory.end())
            {
                rp.price = 0.0f; // already auctioned
            }
            else
            {
                rp.price = roundTo((alphaAdjustedMap[rp.id] / totalAlpha) * totalBudget, 3);
            }
        }
    }

    void processIPI(const Message_initialPI_t &p) override
    {
        ++posicion;
        Rational<TIME>::processIPI(p); // reservation price (with the rule above) and decision c <= p
        float pR = 0.0f;
        for (const auto &rp : this->state.reservePrices)
        {
            if (rp.id == this->state.currentProductID)
            {
                pR = rp.price;
                break;
            }
        }
        std::printf("HEUR;tipo=plan_fijo;agente=%d;producto=%d;k=%d;m=%.9g;c0=%.9g;suma=%.9g;Y=%.9g;pR=%.9g;umbral=%.9g;decision=%d\n",
                    this->state.agentID, this->state.currentProductID, posicion, plan_fijo_peso(posicion),
                    this->state.currentBestPrice, sumaPesos, this->state.totalBudget, pR, pR, this->state.decision ? 1 : 0);
    }

    PlanFijo() = default;
    PlanFijo(int id, float budget) noexcept : Rational<TIME>(id, budget) {}

    using Client<TIME>::internal_transition;
    using Client<TIME>::external_transition;
    using Client<TIME>::confluence_transition;
    using Client<TIME>::output;
    using Client<TIME>::time_advance;
};

#endif
