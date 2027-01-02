// Passive liveness check. One lane, byte offsets 0, 1, 3 and 4 in time order.
// Mask bit i marks sample[i] present. The instrument supplies the four bytes.
// For qualified live runs lasting 19 through 29 bits and at most one flipped
// bit per lane, 2 excludes both constant levels. No timing or phase verdict.
#include <cstdint>

int field_gate(const std::uint8_t sample[4], unsigned present) {
    if (sample == nullptr || present > 15U) return -1;
    unsigned ones = 0, received = 0;
    for (unsigned i = 0; i != 4; ++i) {
        if ((present & (1U << i)) == 0U) continue;
        ++received;
        for (unsigned b = 0; b != 8; ++b) ones += (sample[i] >> b) & 1U;
    }
    if (received < 3U) return -1;
    if (ones <= 1U) return 0;
    if (8U * received - ones <= 1U) return 1;
    return 2;
}
