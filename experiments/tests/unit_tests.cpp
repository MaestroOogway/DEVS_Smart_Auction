// Unit tests of the optional model variants.
// Hand-built cases for Shading and RandomHeur (atomics/heuristicas.hpp) and for AuctioneerCierreAlt
// (atomics/auctioneer_cierre_alt.hpp). They exercise the actual transitions of the models
// (external_transition, output, internal_transition) with message bags built here.
// Built and run by `run_experiments.py test`.
// Result: "TESTS: n/n checks pass". Exits with code 1 if any check fails.

#include <cadmium/modeling/ports.hpp>
#include <cadmium/modeling/message_bag.hpp>
#include <NDTime.hpp>
#include <cstdlib>
#include <cstdio>
#include <cmath>
#include <random>
#include <string>
#include <vector>
#include <set>

#include "atomics/client.hpp"
#include "atomics/affective.hpp"
#include "atomics/rational.hpp"
#include "atomics/auctioneer.hpp"
#include "atomics/heuristicas.hpp"
#include "atomics/auctioneer_cierre_alt.hpp"

using TIME = NDTime;
static int g_ok = 0, g_total = 0;

static void check(bool cond, const std::string &name)
{
    ++g_total;
    if (cond) ++g_ok;
    std::printf("%s %s\n", cond ? "[OK]  " : "[FAIL]", name.c_str());
}

// ---------------------------------------------------------------- helpers for clients
template <class A>
void announce(A &a, int pid, float c0)
{
    typename make_message_bags<typename A::input_ports>::type mbs;
    Message_initialPI_t m(pid, "p", "c", "s", c0, c0, 4.0f, true);
    get_messages<typename Client_defs::in_initialPI>(mbs).push_back(m);
    a.external_transition(TIME(), mbs);
    a.internal_transition();
}

template <class A>
void round_price(A &a, int pid, float c)
{
    typename make_message_bags<typename A::input_ports>::type mbs;
    Message_roundResult_t r;
    r.productID = pid; r.bestPrice = c; r.round = 1;
    get_messages<typename Client_defs::in_roundResult>(mbs).push_back(r);
    a.external_transition(TIME(), mbs);
    a.internal_transition();
}

template <class A>
void final_result(A &a, int pid, int winner, float price, float c0)
{
    typename make_message_bags<typename A::input_ports>::type mbs;
    Message_finalResult_t f;
    f.productID = pid; f.winnerID = winner; f.bestPrice = price; f.initialPrice = c0; f.numberRound = 3;
    get_messages<typename Client_defs::in_finalResult>(mbs).push_back(f);
    a.external_transition(TIME(), mbs);
    a.internal_transition();
}

template <class A>
bool bid_decision(const A &a, float &proposal)
{
    auto bags = a.output();
    auto v = get_messages<typename Client_defs::out_bid>(bags);
    proposal = v.at(0).priceProposal;
    return v.at(0).decision;
}

template <class A>
float reserve_of(const A &a, int pid)
{
    for (const auto &rp : a.state.reservePrices)
        if (rp.id == pid) return rp.price;
    return -1.0f;
}

static float ref_unit(std::mt19937 &g)
{
    float u = static_cast<float>(static_cast<std::uint32_t>(g())) / 4294967296.0f;
    if (u >= 1.0f) u = std::nextafter(1.0f, 0.0f);
    return u;
}

// ---------------------------------------------------------------- helpers for the auctioneer
template <class AU>
typename make_message_bags<typename AU::input_ports>::type bids_bag(int pid, const std::vector<std::pair<int, int>> &dec, float price)
{
    typename make_message_bags<typename AU::input_ports>::type mbs;
    for (auto &d : dec)
    {
        Message_bid_t b;
        b.clientID = d.first; b.productID = pid; b.decision = d.second; b.priceProposal = d.second ? price : 0.0f;
        get_messages<typename Auctioneer_defs::in_bid>(mbs).push_back(b);
    }
    return mbs;
}

struct Salida { int kind = -1; int pid = 0; int winner = -1; float price = -1.0f; int round = -1; };

template <class AU>
Salida out_of(const AU &a)
{
    Salida s;
    auto bags = a.output();
    auto ipi = get_messages<typename Auctioneer_defs::out_initialPI>(bags);
    auto rr = get_messages<typename Auctioneer_defs::out_roundResult>(bags);
    auto fr = get_messages<typename Auctioneer_defs::out_finalResult>(bags);
    if (!ipi.empty()) { s.kind = 0; s.pid = ipi[0].productID; s.price = ipi[0].bestPrice; }
    else if (!fr.empty()) { s.kind = 2; s.pid = fr[0].productID; s.winner = fr[0].winnerID; s.price = fr[0].bestPrice; s.round = fr[0].numberRound; }
    else if (!rr.empty()) { s.kind = 1; s.pid = rr[0].productID; s.price = rr[0].bestPrice; s.round = rr[0].round; }
    return s;
}

// Takes an auctioneer to the announcement of the first selected product (starting price c0).
template <class AU>
int start_auction(AU &a, float c0)
{
    std::vector<int> ids = getRandomProducts();
    typename make_message_bags<typename AU::input_ports>::type mbs;
    for (int id : ids)
    {
        Message_initialPI_t m(id, "p", "c", "s", c0, c0, 4.0f, true);
        get_messages<typename Auctioneer_defs::in_initialPI>(mbs).push_back(m);
    }
    a.external_transition(TIME(), mbs);
    Salida s = out_of(a); // announcement
    a.internal_transition();
    return s.pid;
}

// Scenario: rounds of decisions; returns the final output and leaves the auctioneer after its internal transition.
template <class AU>
Salida play(AU &a, int pid, const std::vector<std::vector<std::pair<int, int>>> &rounds, float c0, std::vector<float> &prices)
{
    float c = c0;
    prices.assign(1, c0);
    Salida s;
    for (const auto &r : rounds)
    {
        a.external_transition(TIME(), bids_bag<AU>(pid, r, c));
        s = out_of(a);
        a.internal_transition();
        if (s.kind == 1) { c = s.price; prices.push_back(c); }
        if (s.kind == 2) break;
    }
    return s;
}

int main()
{
    setenv("SMART_SEED", "9001", 1);
    setenv("SMART_PRODUCT_COUNT", "10", 1);
    const std::vector<int> ids = getRandomProducts();
    const int P = ids.at(0);

    // ============================================================ Shading
    {
        Rational<TIME> r(1, 650.0f);
        Shading<TIME> s(1, 650.0f);
        const float c0 = 1.0f;
        announce(r, P, c0);
        announce(s, P, c0);
        const float pR = reserve_of(r, P);
        check(reserve_of(s, P) == pR && s.state.reservePrices.size() == r.state.reservePrices.size(),
              "shading 1: reservation price identical to the rational agent");
        const float H = std::min(pR, s.state.totalBudget);
        const float umb = 0.85f * H;
        check(s.umbral == umb, "shading 2: threshold = 0.85 * min{p^R, Y} (" + std::to_string(umb) + ")");
        float prop = 0.0f;
        check(bid_decision(s, prop) && prop == c0, "shading 3: accepts the starting price c0 <= threshold and bids c0");
        round_price(s, P, umb);
        check(bid_decision(s, prop) && prop == umb, "shading 4: accepts c = threshold (inclusive comparison)");
        const float above = std::nextafter(umb, 1e9f);
        round_price(s, P, above);
        check(!bid_decision(s, prop) && prop == 0.0f, "shading 5: rejects c = threshold + 1 ulp");
        round_price(r, P, above);
        check(bid_decision(r, prop), "shading 6: at the same price (> 0.85 H, <= p^R) the rational agent still accepts");
        round_price(s, P, 0.5f * umb);
        check(bid_decision(s, prop), "shading 7: the threshold does not change within a product auction");
        // Inheritance: the final result is processed as in Rational
        final_result(r, P, 1, 10.0f, c0);
        final_result(s, P, 1, 10.0f, c0);
        check(r.state.totalBudget == s.state.totalBudget && r.state.purchasedProducts == s.state.purchasedProducts &&
                  r.state.utility.real == s.state.utility.real && r.state.utility.scaled == s.state.utility.scaled &&
                  r.memory == s.memory,
              "shading 8: budget, purchases, utility and memory after the award equal to Rational");
    }
    {   // Rounding case: a single product left, p^R = roundTo(Y, 3) > Y
        Rational<TIME> r(1, 123.6f);
        Shading<TIME> s(1, 123.6f);
        for (size_t j = 1; j < ids.size(); ++j) { r.memory.insert(ids[j]); s.memory.insert(ids[j]); }
        announce(r, P, 1.0f);
        announce(s, P, 1.0f);
        const float pR = reserve_of(s, P);
        check(pR == 124.0f && s.state.totalBudget == 123.6f, "shading 9: rounding case, p^R = 124 > Y = 123.6");
        check(s.umbral == 0.85f * 123.6f, "shading 10: with p^R > Y it uses H = Y (threshold = 0.85 * 123.6)");
        float prop = 0.0f;
        round_price(r, P, 123.8f);
        check(bid_decision(r, prop), "shading 11: the rational agent accepts 123.8 > Y because it compares with the rounded p^R");
    }

    // ============================================================ Random
    {
        const unsigned seed = 9001u + 1299709u;
        check(heur_random_seed() == seed, "random 1: seed = SMART_SEED + 1299709");
        std::mt19937 ref(seed);
        RandomHeur<TIME> q(1, 650.0f);
        Rational<TIME> r(1, 650.0f);
        const float c0 = 1.0f;
        announce(q, P, c0);
        announce(r, P, c0);
        const float pR = reserve_of(q, P);
        check(pR == reserve_of(r, P), "random 2: reservation price identical to the rational agent");
        const float H = std::min(pR, q.state.totalBudget);
        const float u1 = ref_unit(ref);
        const float exp1 = std::min(std::max(u1 * (H - c0) + c0, c0), H);
        check(q.umbral == exp1, "random 3: threshold = u * (H - c0) + c0 with u from its own stream (" + std::to_string(exp1) + ")");
        std::mt19937 ref2(seed);
        std::uniform_real_distribution<float> U(c0, H);
        check(U(ref2) == exp1, "random 4: equal to std::uniform_real_distribution<float>(c0, H) of this library");
        float prop = 0.0f;
        round_price(q, P, q.umbral);
        check(bid_decision(q, prop), "random 5: accepts c = threshold");
        round_price(q, P, std::nextafter(q.umbral, 1e9f));
        check(!bid_decision(q, prop), "random 6: rejects c = threshold + 1 ulp");
        final_result(q, P, 0, 5.0f, c0);
        final_result(r, P, 0, 5.0f, c0);
        check(q.state.totalBudget == r.state.totalBudget && q.state.utility.real == r.state.utility.real &&
                  q.state.purchasedProducts == r.state.purchasedProducts,
              "random 7: final result processed as in Rational");
        // Second product with H < c0: rejects and consumes one number of the stream
        const int P2 = ids.at(1);
        announce(q, P2, 1.0e6f);
        const float u2 = ref_unit(ref);
        check(!bid_decision(q, prop) && q.umbral < 0.0f, "random 8: if H < c0 it rejects at the announcement");
        // Third product: must use the third number of the stream
        const int P3 = ids.at(2);
        announce(q, P3, c0);
        const float pR3 = reserve_of(q, P3);
        const float H3 = std::min(pR3, q.state.totalBudget);
        const float u3 = ref_unit(ref);
        const float exp3 = std::min(std::max(u3 * (H3 - c0) + c0, c0), H3);
        check(q.umbral == exp3 && u2 != u3, "random 9: the k-th announcement uses the k-th number (also if H < c0)");
    }
    {   // Support, and equality with the distribution of the library in 20,000 draws
        std::mt19937 g(12345u), gl(12345u), gp(777u);
        std::uniform_real_distribution<float> pc(0.5f, 300.0f);
        int in_support = 0, equal_lib = 0;
        const int N = 20000;
        for (int k = 0; k < N; ++k)
        {
            float a = pc(gp), b = pc(gp);
            if (b < a) std::swap(a, b);
            const float u = ref_unit(g);
            const float t = std::min(std::max(u * (b - a) + a, a), b);
            std::uniform_real_distribution<float> L(a, b);
            const float tl = L(gl);
            in_support += (t >= a && t <= b);
            equal_lib += (t == tl);
        }
        check(in_support == N, "random 10: threshold within [c0, H] in " + std::to_string(N) + " draws");
        check(equal_lib == N, "random 11: equal to uniform_real_distribution<float> in " + std::to_string(equal_lib) + "/" + std::to_string(N));
    }

    // ============================================================ Alternative closing rule
    const unsigned cseed = 9001u + 15485863u;
    check(cierre_alt_seed() == cseed, "closing 1: seed = SMART_SEED + 15485863");
    {   // Two agents: one price increase and both exit at once
        Auctioneer<TIME> base;
        AuctioneerCierreAlt<TIME> alt;
        const float c0 = 10.0f;
        const int pb = start_auction(base, c0), pa = start_auction(alt, c0);
        std::vector<float> prb, pra;
        std::vector<std::vector<std::pair<int, int>>> rounds = {{{1, 1}, {2, 1}}, {{1, 0}, {2, 0}}};
        Salida sb = play(base, pb, rounds, c0, prb);
        Salida sa = play(alt, pa, rounds, c0, pra);
        std::mt19937 ref(cseed);
        const int kexp = static_cast<int>(compat::uid_libstdcxx(ref, 0, 1));
        check(pb == pa && sb.kind == 2 && sb.winner == 0 && sb.price == prb.back(),
              "closing 2: base rule, simultaneous exit after an increase = unsold, at the increased price");
        check(sa.kind == 2 && sa.winner == kexp + 1 && sa.price == c0 && sa.round == sb.round,
              "closing 3: alternative rule, awarded by draw (winner " + std::to_string(sa.winner) + ") at the previous price c0");
        check(alt.sorteos == 1 && alt.previousOffers.empty(), "closing 4: one draw and clean memory at the close");
        check(alt.state.products.size() == base.state.products.size() && !alt.state.auctionState && alt.state.numberRound == 0,
              "closing 5: after the internal transition, the auction ends as in the base rule");
        // "Ready" notices and next announcement: equal in both
        auto acks_b = bids_bag<Auctioneer<TIME>>(0, {{1, 1}, {2, 1}}, 0.0f);
        auto acks_a = bids_bag<AuctioneerCierreAlt<TIME>>(0, {{1, 1}, {2, 1}}, 0.0f);
        base.external_transition(TIME(), acks_b);
        alt.external_transition(TIME(), acks_a);
        Salida nb = out_of(base), na = out_of(alt);
        check(nb.kind == 0 && na.kind == 0 && nb.pid == na.pid, "closing 6: the next product is announced as in the base rule");
    }
    {   // No previous increase: no acceptances at the starting price = unsold, no draw
        Auctioneer<TIME> base;
        AuctioneerCierreAlt<TIME> alt;
        const int pb = start_auction(base, 10.0f), pa = start_auction(alt, 10.0f);
        std::vector<float> pr;
        std::vector<std::vector<std::pair<int, int>>> rounds = {{{1, 0}, {2, 0}}};
        Salida sb = play(base, pb, rounds, 10.0f, pr), sa = play(alt, pa, rounds, 10.0f, pr);
        check(sb.winner == 0 && sa.winner == 0 && sa.price == sb.price && sa.round == sb.round && alt.sorteos == 0,
              "closing 7: no previous increase, unsold in both, no draw");
    }
    {   // Ordinary sale after an increase: identical
        Auctioneer<TIME> base;
        AuctioneerCierreAlt<TIME> alt;
        const int pb = start_auction(base, 10.0f), pa = start_auction(alt, 10.0f);
        std::vector<float> prb, pra;
        std::vector<std::vector<std::pair<int, int>>> rounds = {{{1, 1}, {2, 1}}, {{1, 1}, {2, 1}}, {{1, 0}, {2, 1}}};
        Salida sb = play(base, pb, rounds, 10.0f, prb), sa = play(alt, pa, rounds, 10.0f, pra);
        check(sb.winner == 2 && sa.winner == 2 && sa.price == sb.price && sa.round == sb.round && prb == pra && alt.sorteos == 0,
              "closing 8: sale after two increases with one acceptance, identical in both (winner 2, price " + std::to_string(sb.price) + ")");
        // Sale with no increase (a single acceptance at the start)
        Auctioneer<TIME> b2;
        AuctioneerCierreAlt<TIME> a2;
        const int q1 = start_auction(b2, 10.0f), q2 = start_auction(a2, 10.0f);
        std::vector<std::vector<std::pair<int, int>>> r2 = {{{1, 1}, {2, 0}}};
        Salida s1 = play(b2, q1, r2, 10.0f, prb), s2 = play(a2, q2, r2, 10.0f, pra);
        check(s1.winner == 1 && s2.winner == 1 && s1.price == 10.0f && s2.price == 10.0f && a2.sorteos == 0,
              "closing 9: sale with no increase, identical in both");
    }
    {   // Three agents: all accept, then 1 and 3, then none -> draw between {1, 3} at the price of the second round
        Auctioneer<TIME> base;
        AuctioneerCierreAlt<TIME> alt;
        const float c0 = 10.0f;
        const int pb = start_auction(base, c0), pa = start_auction(alt, c0);
        std::vector<float> prb, pra;
        std::vector<std::vector<std::pair<int, int>>> rounds = {{{1, 1}, {2, 1}, {3, 1}}, {{1, 1}, {2, 0}, {3, 1}}, {{1, 0}, {2, 0}, {3, 0}}};
        Salida sb = play(base, pb, rounds, c0, prb), sa = play(alt, pa, rounds, c0, pra);
        std::mt19937 ref(cseed);
        const int k = static_cast<int>(compat::uid_libstdcxx(ref, 0, 1));
        const int exp_w = (k == 0) ? 1 : 3;
        check(sb.winner == 0 && sa.winner == exp_w && sa.price == pra.at(1) && pra.size() == 3,
              "closing 10: three agents, draw only between the active ones {1, 3} at the previous price (" + std::to_string(pra.at(1)) + "), winner " + std::to_string(sa.winner));
    }
    {   // Uniformity of the draw with two agents in 2,000 seeds
        int gana1 = 0;
        const int N = 2000;
        for (int sd = 1; sd <= N; ++sd)
        {
            setenv("SMART_SEED", std::to_string(sd).c_str(), 1);
            AuctioneerCierreAlt<TIME> alt;
            const int pa = start_auction(alt, 10.0f);
            std::vector<float> pr;
            std::vector<std::vector<std::pair<int, int>>> rounds = {{{1, 1}, {2, 1}}, {{1, 0}, {2, 0}}};
            Salida s = play(alt, pa, rounds, 10.0f, pr);
            gana1 += (s.winner == 1);
        }
        setenv("SMART_SEED", "9001", 1);
        check(std::abs(gana1 - N / 2) <= 3.0 * std::sqrt(N * 0.25),
              "closing 11: uniform draw, agent 1 wins " + std::to_string(gana1) + "/" + std::to_string(N) + " (within 3 sigma of 1000)");
    }

    std::printf("TESTS: %d/%d checks pass\n", g_ok, g_total);
    return g_ok == g_total ? 0 : 1;
}
