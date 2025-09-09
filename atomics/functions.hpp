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

// Shared seed for reproducibility between rational and affective agents
unsigned int getSharedSeed() {  
    static unsigned int seed = 123; // Evaluated only once
    return seed;
}

// Function to select 10 random numbers out of 100
vector<int> getRandomProducts()
{
    static vector<int> sharedNumbers; // Initialized only once and reused
    if (sharedNumbers.empty())
    {
        vector<int> numbers(100);                // Generate 100 numbers
        iota(numbers.begin(), numbers.end(), 1); // Fill with {1, 2, ..., 100}
        random_device rd;                        // Random device as entropy source
        mt19937 gen(rd());                       // Mersenne Twister RNG
        shuffle(numbers.begin(), numbers.end(), gen); // Shuffle the numbers
        sharedNumbers.assign(numbers.begin(), numbers.begin() + 10); // Take the first 10
    }
    return sharedNumbers;
}

#endif // COMMON_HPP
