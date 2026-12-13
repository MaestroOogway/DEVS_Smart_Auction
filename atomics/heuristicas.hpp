// Heuristic bidding strategies as DEVS agents in the ascending clock.
// Only included with -DSMART_HEURISTICA=1 (shading) or 2 (random); see top_model/main.cpp. Client, Rational
// and Affective are not modified.
//
// Each strategy is the threshold up to which it accepts the clock price c, with H = min{p^R, Y}:
//   p^R = rational reservation price of the current product, as left by Rational::processIPI
//         (rational rule unchanged); Y = available budget (state.totalBudget).
//   p^R is updated only when a product is announced and Y changes only when one is awarded, so H is
//   constant during the auction of each product: the threshold is set at the announcement and reused.
//
// Shading: threshold = HEUR_SHADING_THETA * H (0.85 by default). Accepts while c <= threshold.
// Random:  at each product announcement it draws u in [0, 1) from its own generator and sets
//          threshold = u * (H - c0) + c0, with c0 the starting clock price (U(c0, H)); accepts while
//          c <= threshold. If H < c0, it rejects. The number u is drawn at every announcement, also when
//          H < c0, so that the k-th product always uses the k-th number of the stream.
//          Generator: std::mt19937 seeded with SMART_SEED + HEUR_RANDOM_SEED_OFFSET (1299709 by default),
//          one per agent. u = g() / 2^32 as a float (if it rounds to 1, the largest float < 1): the formula of
//          std::uniform_real_distribution<float> in libstdc++ and libc++, written here so as not to depend on
//          the library. The threshold is clamped to [c0, H] (this only affects the last bit of the float).
// The comparison c <= threshold is inclusive, as in Client::getDecision (p >= c).
// Everything else (budget, utility, memory, ports, times, outputs) is inherited from Rational.
//
// Auxiliary output (does not change the model): one line per announcement on stdout, stored by
// run_experiments.py next to the traces, with the exact threshold values:
//   HEUR;tipo=<shading|random>;agente=<id>;producto=<id>;c0=..;pR=..;Y=..;H=..;u=..;umbral=..;decision=<0|1>

#ifndef _HEURISTICAS_HPP__
#define _HEURISTICAS_HPP__

#include "rational.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <random>

#ifndef HEUR_SHADING_THETA
#define HEUR_SHADING_THETA 0.85f
#endif
#ifndef HEUR_RANDOM_SEED_OFFSET
#define HEUR_RANDOM_SEED_OFFSET 1299709u
#endif

// Seed of the random threshold: SMART_SEED + offset (getBaseSeed() is 123 without SMART_SEED).
inline unsigned int heur_random_seed() { return getBaseSeed() + HEUR_RANDOM_SEED_OFFSET; }

// p^R of the current product; returns false if the agent has no reservation price for it.
template <typename STATE>
inline bool heur_current_reserve(const STATE &s, float &pR)
{
    for (const auto &rp : s.reservePrices)
    {
        if (rp.id == s.currentProductID)
        {
            pR = rp.price;
            return true;
        }
    }
    return false;
}

inline void heur_log(const char *tipo, int agente, int producto, float c0, float pR, float Y, float H,
                     float u, bool hay_u, float umbral, bool decision)
{
    if (hay_u)
        std::printf("HEUR;tipo=%s;agente=%d;producto=%d;c0=%.9g;pR=%.9g;Y=%.9g;H=%.9g;u=%.9g;umbral=%.9g;decision=%d\n",
                    tipo, agente, producto, c0, pR, Y, H, u, umbral, decision ? 1 : 0);
    else
        std::printf("HEUR;tipo=%s;agente=%d;producto=%d;c0=%.9g;pR=%.9g;Y=%.9g;H=%.9g;u=;umbral=%.9g;decision=%d\n",
                    tipo, agente, producto, c0, pR, Y, H, umbral, decision ? 1 : 0);
}

// ---------------------------------------------------------------- Shading
template <typename TIME>
class Shading : public Rational<TIME>
{
public:
    using input_ports = typename Rational<TIME>::input_ports;
    using output_ports = typename Rational<TIME>::output_ports;

    float umbral = -1.0f; // threshold of the current product (set at the announcement)

    void processIPI(const Message_initialPI_t &p) override
    {
        Rational<TIME>::processIPI(p); // updates p^R with the rational rule; its decision is replaced below
        const float c0 = this->state.currentBestPrice;
        const float Y = this->state.totalBudget;
        float pR = 0.0f, H = -1.0f;
        if (heur_current_reserve(this->state, pR))
        {
            H = std::min(pR, Y);
            umbral = HEUR_SHADING_THETA * H;
        }
        else
        {
            umbral = -1.0f; // no reservation price: rejects, as Client::getDecision
        }
        this->state.decision = (this->state.currentBestPrice <= umbral);
        heur_log("shading", this->state.agentID, this->state.currentProductID, c0, pR, Y, H, 0.0f, false, umbral,
                 this->state.decision);
    }

    void processRR(const Message_roundResult_t &) override
    {
        this->state.decision = (this->state.currentBestPrice <= umbral);
    }

    Shading() = default;
    Shading(int id, float budget) noexcept : Rational<TIME>(id, budget) {}

    using Client<TIME>::internal_transition;
    using Client<TIME>::external_transition;
    using Client<TIME>::confluence_transition;
    using Client<TIME>::output;
    using Client<TIME>::time_advance;
};

// ---------------------------------------------------------------- Random
template <typename TIME>
class RandomHeur : public Rational<TIME>
{
public:
    using input_ports = typename Rational<TIME>::input_ports;
    using output_ports = typename Rational<TIME>::output_ports;

    std::mt19937 genUmbral{heur_random_seed()}; // own random stream of the threshold
    float umbral = -1.0f;                        // threshold of the current product (set at the announcement)

    float drawUnit()
    {
        float u = static_cast<float>(static_cast<std::uint32_t>(genUmbral())) / 4294967296.0f;
        if (u >= 1.0f)
            u = std::nextafter(1.0f, 0.0f);
        return u;
    }

    void processIPI(const Message_initialPI_t &p) override
    {
        Rational<TIME>::processIPI(p); // updates p^R with the rational rule; its decision is replaced below
        const float c0 = this->state.currentBestPrice; // starting clock price of this product
        const float Y = this->state.totalBudget;
        const float u = drawUnit(); // always: one number per announcement
        float pR = 0.0f, H = -1.0f;
        if (heur_current_reserve(this->state, pR) && (H = std::min(pR, Y)) >= c0)
        {
            umbral = u * (H - c0) + c0;
            umbral = std::min(std::max(umbral, c0), H);
        }
        else
        {
            umbral = -1.0f; // H < c0 (or no reservation price): rejects
        }
        this->state.decision = (this->state.currentBestPrice <= umbral);
        heur_log("random", this->state.agentID, this->state.currentProductID, c0, pR, Y, H, u, true, umbral,
                 this->state.decision);
    }

    void processRR(const Message_roundResult_t &) override
    {
        this->state.decision = (this->state.currentBestPrice <= umbral);
    }

    RandomHeur() = default;
    RandomHeur(int id, float budget) noexcept : Rational<TIME>(id, budget) {}

    using Client<TIME>::internal_transition;
    using Client<TIME>::external_transition;
    using Client<TIME>::confluence_transition;
    using Client<TIME>::output;
    using Client<TIME>::time_advance;
};

#endif
