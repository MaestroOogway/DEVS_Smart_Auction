// Alternative closing rule for the product auction.
// Only included and used with -DSMART_CIERRE_ALT=1 (see top_model/main.cpp). Without the macro, the
// auctioneer is the class Auctioneer of auctioneer.hpp, which is not modified.
//
// Rule: if all active agents reject at once after a price increase (no acceptances in the round that follows
// a round of the same product with two or more acceptances, the one that triggered the increase), the product
// is awarded by a uniform draw among the agents that accepted in that previous round, at the previous price
// (the one they all accepted). With no previous increase (no acceptances at the starting price), the product
// stays unsold, as in the base rule. With one acceptance, it is sold as in the base rule.
// Implementation: the external transition of Auctioneer runs unchanged; if it leaves the offer list empty in
// an auction in progress and the previous round had two or more acceptances, the offer of the drawn agent is
// put back in the list (at the previous price). Output, internal transition and times are those of Auctioneer.
// Own generator: std::mt19937 seeded with SMART_SEED + CIERRE_ALT_SEED_OFFSET (15485863 by default).
// The index is drawn with compat::uid_libstdcxx (uniform_int_distribution of libstdc++), so that the result
// does not depend on the standard library. One number per draw; a draw happens only when the rule applies.
//
// Auxiliary output (does not change the model): one line per draw on stdout, stored by run_experiments.py:
//   CIERRE_ALT;producto=<id>;ronda=<n>;precio=<previous price>;candidatos=<id,id,..>;k=<index>;ganador=<id>

#ifndef _AUCTIONEER_CIERRE_ALT_HPP__
#define _AUCTIONEER_CIERRE_ALT_HPP__

#include "auctioneer.hpp"
#include "compat/libstdcxx_shuffle.hpp"
#include <cstdio>
#include <random>
#include <string>
#include <vector>

#ifndef CIERRE_ALT_SEED_OFFSET
#define CIERRE_ALT_SEED_OFFSET 15485863u
#endif

// Seed of the draw: SMART_SEED + offset (getBaseSeed() is 123 without SMART_SEED).
inline unsigned int cierre_alt_seed() { return getBaseSeed() + CIERRE_ALT_SEED_OFFSET; }

template <typename TIME>
class AuctioneerCierreAlt : public Auctioneer<TIME>
{
public:
    using input_ports = typename Auctioneer<TIME>::input_ports;
    using output_ports = typename Auctioneer<TIME>::output_ports;

    std::vector<Message_bid_t> previousOffers; // acceptances of the last round with an increase, current product
    std::mt19937 genCierre{cierre_alt_seed()}; // own random stream of the draw
    int sorteos = 0;                           // number of draws in the run (diagnostics only)

    AuctioneerCierreAlt() : Auctioneer<TIME>() {}

    void external_transition(TIME e, typename make_message_bags<input_ports>::type mbs)
    {
        const bool hay_ipi = !get_messages<typename Auctioneer_defs::in_initialPI>(mbs).empty();
        const bool hay_pujas = !get_messages<typename Auctioneer_defs::in_bid>(mbs).empty();
        Auctioneer<TIME>::external_transition(e, mbs); // base rule, unchanged
        if (hay_ipi || !hay_pujas)
        {
            previousOffers.clear();
            return;
        }
        auto &st = this->state;
        if (!st.offerList.empty() && st.offerList[0].productID == 0)
        { // "ready for the next product" notices: not an auction round
            previousOffers.clear();
            return;
        }
        if (st.offerList.size() > 1)
        { // price increase: remember the acceptances at the previous price
            previousOffers = st.offerList;
            return;
        }
        if (st.offerList.empty() && st.auctionState && previousOffers.size() > 1)
        { // simultaneous exit after an increase: draw at the previous price
            const std::uint64_t k = compat::uid_libstdcxx(genCierre, 0, previousOffers.size() - 1);
            const Message_bid_t ganadora = previousOffers[static_cast<size_t>(k)];
            st.offerList.push_back(ganadora);
            ++sorteos;
            std::string ids;
            for (size_t j = 0; j < previousOffers.size(); ++j)
                ids += (j ? "," : "") + std::to_string(previousOffers[j].clientID);
            std::printf("CIERRE_ALT;producto=%d;ronda=%d;precio=%.9g;candidatos=%s;k=%llu;ganador=%d\n",
                        st.products.empty() ? -1 : st.products[0].productID, st.numberRound,
                        ganadora.priceProposal, ids.c_str(), static_cast<unsigned long long>(k), ganadora.clientID);
        }
        previousOffers.clear(); // sale, unsold or draw: the auction of the product ends
    }

    // Auctioneer::confluence_transition would call the external transition of the base class: redefined.
    void confluence_transition(TIME e, typename make_message_bags<input_ports>::type mbs)
    {
        this->internal_transition();
        this->external_transition(e, std::move(mbs));
    }
};

#endif
