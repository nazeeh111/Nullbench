// A finite, independent implementation of the calibration feasibility check.
// Compile with the generated field_decoder.cpp, not an instrument driver.
#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <vector>

std::int32_t field_decode(std::int32_t);

namespace {
constexpr int top = 4095 * 64;
constexpr int radius = 512;
constexpr int last = 65280;

struct Band {
    int low, high, target;
};

struct Range {
    int from, to, multiplier;
};

using Bands = std::array<Band, 256>;

int floor_ratio(int n, int d) {
    const int rem = n % d;
    return n / d - (rem < 0 ? 1 : 0);
}

std::vector<Range> candidates(const Bands& data, int boundary, bool right, int scale) {
    std::vector<Range> answer;
    for (int m = 0; m <= 4095; ++m) {
        int left = 0;
        int upper = 65535;
        for (const Band& b : data) {
            int x = b.low - boundary, y = b.high - boundary;
            if (right) x = std::max(x, 0);
            else y = std::min(y, 0);
            if (x > y) continue;
            left = std::max(left, b.target - radius - floor_ratio(m * x, scale));
            upper = std::min(upper, b.target + radius - floor_ratio(m * y, scale));
            if (left > upper) break;
        }
        if (left <= upper) answer.push_back({left, upper, m});
    }
    return answer;
}

bool calibrate() {
    Bands data{};
    for (int i = 0; i < 256; ++i) {
        int thousandths;
        if (!(std::cin >> thousandths) || thousandths < 0 || thousandths > 4095000) return false;
        data[i] = {std::max(0, ((thousandths - 4000) * 64 + 500) / 1000),
                   std::min(top, ((thousandths + 4000) * 64 + 500) / 1000), i * 256};
    }
    for (int q = 0; q <= 12; ++q) {
        int feasible = 0;
        for (int k = 1; k < 32; ++k) {
            const auto left = candidates(data, k * 8192, false, 1 << q);
            if (left.empty()) continue;
            const auto right = candidates(data, k * 8192, true, 1 << q);
            for (const auto& a : left) {
                for (const auto& b : right) {
                    const int first = std::max(a.from, b.from);
                    const int high = std::min(a.to, b.to);
                    if (first <= high) {
                        ++feasible;
                        std::cout << "shape " << k << ' ' << a.multiplier << ' '
                                  << b.multiplier << ' ' << first << ' ' << high << '\n';
                    }
                }
            }
        }
        std::cout << "shift " << q << ' ' << feasible << '\n';
        if (feasible) return true;
    }
    return false;
}
}

int main() {
    if (field_decode(-1) != -1 || field_decode(top + 1) != -1) return 1;
    int previous = field_decode(0);
    if (previous < 0) return 1;
    int maximum = 0;
    for (int i = 1; i <= top; ++i) {
        const int value = field_decode(i);
        if (value < previous || value > last) return 1;
        maximum = std::max(maximum, value - previous);
        previous = value;
    }
    std::cout << "domain " << top + 1 << ' ' << field_decode(0) << ' ' << previous
              << ' ' << maximum << '\n';
    if (std::cin.peek() == std::char_traits<char>::eof()) return 0;
    if (!calibrate()) return 2;
    for (const int guard : {0, 4000, 9000, 12000}) {
        int misses = 0, worst = -1, at = -1;
        for (int index = 0; index < 256; ++index) {
            int mean;
            if (!(std::cin >> mean) || mean < 0 || mean > 4095000) return 2;
            const int lo = std::max(0, ((mean - guard) * 64 + 500) / 1000);
            const int hi = std::min(top, ((mean + guard) * 64 + 500) / 1000);
            int delta = 0;
            for (int x = lo; x <= hi; ++x) {
                delta = std::max(delta, std::abs(field_decode(x) - index * 256));
            }
            if (delta > radius) ++misses;
            if (delta > worst) {
                worst = delta;
                at = index;
            }
        }
        std::cout << "grid " << guard << ' ' << misses << ' ' << worst << ' ' << at << '\n';
    }
    std::cin >> std::ws;
    return std::cin.eof() ? 0 : 2;
}
