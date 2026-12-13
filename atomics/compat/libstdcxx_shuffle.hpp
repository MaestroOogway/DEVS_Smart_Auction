// Portable product draw: reproduces on every platform the algorithm that libstdc++ (GCC >= 11) uses for
// std::shuffle with a 32-bit generator (mt19937). std::shuffle is implementation-defined, so without this
// file the same seed would select different products with libc++ (macOS) and with libstdc++ (Linux).
// It does not change the model.
// Algorithm: libstdc++ bits/stl_algo.h (shuffle, __gen_two_uniform_ints) and
// bits/uniform_int_dist.h (uniform_int_distribution::operator(), downscaling branch with _S_nd, Lemire).
#pragma once
#include <cstdint>
#include <iterator>
#include <utility>
#include <algorithm>

namespace compat {

// uniform_int_distribution<unsigned long>{a, b}(g) of libstdc++ when g yields exactly 32 bits
// and b - a < 2^32 - 1: "downscaling" branch with _S_nd<uint64_t>(g, uint32_t(b - a + 1)).
template <class G>
inline std::uint64_t uid_libstdcxx(G &g, std::uint64_t a, std::uint64_t b) {
    const std::uint32_t range = static_cast<std::uint32_t>(b - a + 1);
    std::uint64_t product = std::uint64_t(static_cast<std::uint32_t>(g())) * std::uint64_t(range);
    std::uint32_t low = static_cast<std::uint32_t>(product);
    if (low < range) {
        const std::uint32_t threshold = static_cast<std::uint32_t>(-range) % range;
        while (low < threshold) {
            product = std::uint64_t(static_cast<std::uint32_t>(g())) * std::uint64_t(range);
            low = static_cast<std::uint32_t>(product);
        }
    }
    return (product >> 32) + a;
}

// std::shuffle of libstdc++ (two positions per call when range^2 <= 2^32 - 1).
template <class It, class G>
inline void shuffle_libstdcxx(It first, It last, G &g) {
    if (first == last) return;
    const std::uint64_t urngrange = 0xFFFFFFFFull;   // mt19937::max() - mt19937::min()
    const std::uint64_t urange = static_cast<std::uint64_t>(last - first);
    if (urngrange / urange >= urange) {
        It i = first + 1;
        if ((urange % 2) == 0) {
            std::iter_swap(i++, first + uid_libstdcxx(g, 0, 1));
        }
        while (i != last) {
            const std::uint64_t swap_range = static_cast<std::uint64_t>(i - first) + 1;
            const std::uint64_t x = uid_libstdcxx(g, 0, swap_range * (swap_range + 1) - 1);
            std::iter_swap(i++, first + x / (swap_range + 1));
            std::iter_swap(i++, first + x % (swap_range + 1));
        }
        return;
    }
    for (It i = first + 1; i != last; ++i)
        std::iter_swap(i, first + uid_libstdcxx(g, 0, static_cast<std::uint64_t>(i - first)));
}

}  // namespace compat
