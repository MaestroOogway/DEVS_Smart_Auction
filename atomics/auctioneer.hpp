#ifndef _AUCTIONEER_HPP__
#define _AUCTIONEER_HPP__

#include <cadmium/modeling/ports.hpp>
#include <cadmium/modeling/message_bag.hpp>
#include "functions.hpp" // Include shared functions
#include <limits>
#include <string>
#include <vector>
#include <cassert>
#include <iostream>
#include "../data_structures/message.hpp"

using namespace cadmium;
using namespace std;

// Update the best price according to price range
void updateBestPrice(float& initialPrice, float& bestPrice) {
    if (bestPrice < 10.0f) {
        bestPrice = bestPrice * 1.3f;
    } else if (bestPrice <= 100.0f) {
        bestPrice = bestPrice * 1.2f;
    } else {
        bestPrice = bestPrice * 1.1f;
    }
    bestPrice = roundTo(bestPrice, 4);
}

// Port definition
struct Auctioneer_defs {
    struct out_initialPI : public out_port<Message_initialPI_t> {};   // Initial product information
    struct out_roundResult : public out_port<Message_roundResult_t> {}; // Round result
    struct out_finalResult : public out_port<Message_finalResult_t> {}; // Auction final result
    struct in_bid : public in_port<Message_bid_t> {};                   // Bids from clients
    struct in_initialPI : public in_port<Message_initialPI_t> {};       // Initial product information
};

template <typename TIME>
class Auctioneer
{
public:
    // Ports definition
    using input_ports = tuple<typename Auctioneer_defs::in_bid, typename Auctioneer_defs::in_initialPI>;
    using output_ports = tuple<typename Auctioneer_defs::out_roundResult, typename Auctioneer_defs::out_initialPI, typename Auctioneer_defs::out_finalResult>;

    // State definition
    struct state_type
    {
        bool roundState, auctionState, stageState;   // Round, auction and stage state
        bool modelActive;                           // Whether the model is active
        int numberRound;                            // Current round number
        int SP;                                     // Pointer/index to product set
        vector<Message_initialPI_t> recivedProducts, soldProducts, products; // Received, sold, and available products
        vector<Message_bid_t> offerList; // List of received offers
    };
    state_type state;

    // Constructor
    Auctioneer() { state = {false, false, false, false, 0, 1, {}, {}, {}, {}}; }

    // Internal transition
    void internal_transition()
    {
        if (state.auctionState == true && state.offerList.size() <= 1)
        {
            // Auction ends if there is only one or no bids
            state.numberRound = 0;
            state.roundState = false;
            state.auctionState = false;
            state.products.erase(state.products.begin());
            if (!state.products.empty()){ // If there are still products, reactivate model
                state.stageState = true;
            }
            else{
                state.stageState = false; // No more products left, scenario ends
            }
        }
        else if (state.auctionState == false){
            state.auctionState = true;
        }
        state.roundState = false;
        state.modelActive = false; // Deactivate model after processing round
    }

    // External transition
    void external_transition(TIME e, typename make_message_bags<input_ports>::type mbs)
    {
        // Case 1: Initial product information received
        if (!get_messages<typename Auctioneer_defs::in_initialPI>(mbs).empty())
        {
            state.modelActive = true;
            state.stageState = true;
            auto messages = get_messages<typename Auctioneer_defs::in_initialPI>(mbs);
            state.products.insert(state.products.end(), messages.begin(), messages.end());  // Add received products

            // Filter the 10 randomly selected products
            std::vector<int> selectedProductIDs = getRandomProducts();
            std::vector<Message_initialPI_t> selectedProducts;

            // Keep only products with IDs in selected list
            for (const auto& product : state.products)
            {
                if (std::find(selectedProductIDs.begin(), selectedProductIDs.end(), product.productID) != selectedProductIDs.end())
                {
                    selectedProducts.push_back(product);
                }
            }
            state.products = selectedProducts;                                           
        }
        // Case 2: Bid messages received
        else if (!get_messages<typename Auctioneer_defs::in_bid>(mbs).empty())
        {
            state.modelActive = true;
            state.offerList.clear();
            auto messages = get_messages<typename Auctioneer_defs::in_bid>(mbs);
            state.offerList.insert(state.offerList.end(), messages.begin(), messages.end());

            // Remove offers with decision = 0
            state.offerList.erase(std::remove_if(state.offerList.begin(), state.offerList.end(),
                                                [](const auto &offer){return offer.decision == 0;}),
                                  state.offerList.end());

            // If there are multiple offers for the product
            if (state.offerList.size() > 1){
                if (state.offerList[0].productID != 0) {
                    state.roundState = true;
                    updateBestPrice(state.products[0].initialPrice, state.products[0].bestPrice);
                    state.numberRound++;
                }
                else { // Invalid product case
                    state.roundState = false;
                    state.numberRound = 0;
                    if (state.SP < getRandomProducts().size()) {
                        state.SP++;
                    }
                }
            }
            // If there is only one or no valid offer
            else if (state.offerList.size() <= 1){
                state.roundState = true;
                state.numberRound++;
            }
        }
    }

    // Confluence transition (internal + external together)
    void confluence_transition(TIME e, typename make_message_bags<input_ports>::type mbs)
    {
        internal_transition();
        external_transition(e, move(mbs));
    }

    // Output function
    typename make_message_bags<output_ports>::type output() const
    {
        typename make_message_bags<output_ports>::type bags;

        // Send initial product information
        if (!state.products.empty() && !state.auctionState) {
            vector<Message_initialPI_t> bag_port_initial_out;
            bag_port_initial_out.push_back(state.products[0]);
            get_messages<typename Auctioneer_defs::out_initialPI>(bags) = bag_port_initial_out;
        }
        // Send final result when auction ends
        else if (state.auctionState && (state.offerList.size() <= 1)) { // Equivalent to size == 1 or empty
            vector<Message_finalResult_t> bag_port_out;
            Message_finalResult_t finalResultMessage;
            finalResultMessage.productID = state.products[0].productID;
            finalResultMessage.winnerID = state.offerList.empty() ? 0 : state.offerList[0].clientID;
            finalResultMessage.bestPrice = state.offerList.empty() ? state.products[0].bestPrice : state.offerList[0].priceProposal;
            finalResultMessage.initialPrice = state.products[0].initialPrice;
            finalResultMessage.numberRound = state.numberRound;
            bag_port_out.push_back(finalResultMessage);
            get_messages<typename Auctioneer_defs::out_finalResult>(bags) = bag_port_out;
        }
        // Send intermediate round result
        else {
            vector<Message_roundResult_t> bag_port_out;
            Message_roundResult_t roundResultMessage;
            roundResultMessage.productID = state.products[0].productID;
            roundResultMessage.bestPrice = state.products[0].bestPrice;
            roundResultMessage.round = state.numberRound;
            bag_port_out.push_back(roundResultMessage);
            get_messages<typename Auctioneer_defs::out_roundResult>(bags) = bag_port_out;
        }

        return bags;
    }

    // Time advance function
    TIME time_advance() const
    {
        if (!state.stageState && state.products.empty()){
            return std::numeric_limits<TIME>::infinity(); // Passive if no products left
        }
        return state.modelActive ? TIME("00:00:05:000") : std::numeric_limits<TIME>::infinity();
    }

    // Debug information
    friend ostringstream &operator<<(ostringstream &os, const typename Auctioneer<TIME>::state_type &i) {
        os << (i.products.empty() ? " | No products available." 
                                  : " | Current ProductID: " + to_string(i.products[0].productID) + 
                                    " | Current BestPrice: " + to_string(i.products[0].bestPrice))
            << " | numberRound: " << i.numberRound
            << " | roundState: " << i.roundState
            << " | auctionState: " << i.auctionState
            << " | stageState: " << i.stageState
            << " | SP: " << i.SP;
        return os;
    }
};
#endif
