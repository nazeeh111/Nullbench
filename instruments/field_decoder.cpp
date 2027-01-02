// Generated from the calibration sweep by tools.field_fixed.
// Signed floor division is explicit for portability across C++17 targets.
// Returns the estimated command times 256, or -1 for an invalid input.
#include <cstdint>

std::int32_t field_decode(std::int32_t sum64) {
    if (sum64 < 0 || sum64 > 262080) return -1;
    const std::int32_t delta = sum64 - 196608;
    const std::int32_t term = delta * (delta < 0 ? 35 : 22);
    constexpr std::int32_t scale = 128;
    const std::int32_t correction = term >= 0 ? term / scale : -((-term + scale - 1) / scale);
    const std::int32_t value = 54107 + correction;
    return value < 0 ? 0 : (value > 65280 ? 65280 : value);
}
