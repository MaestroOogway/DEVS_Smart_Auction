#ifndef COMMON_HPP
#define COMMON_HPP

#include <iostream>
#include <random>
#include <cadmium/modeling/ports.hpp>
#include <cadmium/modeling/message_bag.hpp>
#include <vector>
#include <algorithm>
#include <numeric>
#include <math.h>
#include <cmath>
#include <cstdlib>
#include <string>
#include "compat/libstdcxx_shuffle.hpp" // same product draw on every platform

using namespace std;

// Function to round a number to n significant figures
float roundTo(float num, int n) { 
    if (num == 0.0f) return 0.0f;
    float d = ceil(log10(fabs(num)));     // Order of magnitude of the number
    int power = n - static_cast<int>(d);  // Difference to reach n significant figures
    float magnitude = pow(10.0f, power);  // Scaling factor
    float shifted = round(num * magnitude); // Shift, round, then unshift
    float result = shifted/magnitude;

    // Avoid very small numbers close to zero
    if (fabs(result) < 1e-4f) return 0.0f;

    return result;
}

// Normalize a value in the range [minVal, maxVal] to [0, 1]
float normalize(float value, float minVal, float maxVal)
{
    return (value - minVal) / (maxVal - minVal);
}

// Shared seed and product count are externally controlled for reproducible experiments.
unsigned int getBaseSeed() {
    const char* env = std::getenv("SMART_SEED");
    if (env == nullptr) return 123u;
    try { return static_cast<unsigned int>(std::stoul(std::string(env))); }
    catch (...) { return 123u; }
}

unsigned int getSharedSeed() {
    return getBaseSeed();
}

int getConfiguredProductCount() {
    const char* env = std::getenv("SMART_PRODUCT_COUNT");
    int n = 10;
    if (env != nullptr) {
        try { n = std::stoi(std::string(env)); } catch (...) { n = 10; }
    }
    if (n < 1) n = 1;
    if (n > 100) n = 100;
    return n;
}

vector<int> getRandomProducts()
{
    static vector<int> sharedNumbers;
    if (sharedNumbers.empty())
    {
        vector<int> numbers(100);
        iota(numbers.begin(), numbers.end(), 1);
        mt19937 gen(getBaseSeed() + 7919u);
        compat::shuffle_libstdcxx(numbers.begin(), numbers.end(), gen);
        int n_products = getConfiguredProductCount();
        sharedNumbers.assign(numbers.begin(), numbers.begin() + n_products);
    }
    return sharedNumbers;
}

#endif // COMMON_HPP
