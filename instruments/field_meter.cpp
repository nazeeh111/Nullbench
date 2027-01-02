// Nullbench field meter. One frame in, two guarded clearances out.
// Reads integer ADC ticks from standard input. No hardware or file access.
// A host with a 128-bit integer type is required. See docs/FIELD-BENCH.md.

#include <array>
#include <cstdint>
#include <iostream>

#ifndef __SIZEOF_INT128__
#error "Use a compiler with support for unsigned 128-bit integers."
#endif

namespace {
using Wide = __uint128_t;
using Tick = std::int64_t;
constexpr Tick full = 20480;
constexpr Tick maximum = 32000;
constexpr Tick upper = full * full * maximum * maximum;
constexpr Tick unit = 1000000;

struct Channel {
    Tick reference = 0;
    Tick total = 0;
    Tick squares = 0;

    void add(Tick v) {
        total += v;
        squares += v * v;
    }

    // The scale is at most 64. After scaling the energy is at most
    // 20480^2 * 32000^2. Even multiplying by (103 * 10^6)^2 fits.
    Tick bound(Tick n, bool control) const {
        const Wide q = Wide(n * squares - total * total);
        const Tick factor = (full / n) * unit * (control ? 103 : 97);
        const Tick adverse = control ? 97 : 103;
        const Wide top = q * factor * factor;
        const Wide bottom = Wide(reference) * adverse * adverse;
        const Wide floor_square = top / bottom;
        Tick left = 0;
        Tick right = Tick(1) << 51;
        while (left + 1 < right) {
            const Tick mid = left + (right - left) / 2;
            if (Wide(mid) * mid <= floor_square) left = mid;
            else right = mid;
        }
        const bool rounded_down = Wide(left) * left * bottom != top;
        return left + (control && rounded_down ? 1 : 0);
    }
};

struct Frame {
    std::array<Channel, 6> sensors{};
    Tick n = 0;

    bool read(std::istream& in) {
        if (!(in >> n) || n < 320 || n > full || full % n) return false;
        const Tick factor = full / n;
        if (factor & (factor - 1)) return false;
        for (auto& channel : sensors) {
            if (!(in >> channel.reference) || channel.reference < 1 ||
                channel.reference > upper) return false;
        }
        for (Tick i = 0; i < n; ++i) {
            for (auto& channel : sensors) {
                Tick tick;
                if (!(in >> tick) || tick < -maximum || tick > maximum) return false;
                channel.add(tick);
            }
        }
        in >> std::ws;
        return in.eof() && !in.bad();
    }

    Tick clearance(std::size_t j) const {
        const Tick a = sensors[j].bound(n, false);
        const Tick b = sensors[j + 1].bound(n, true);
        const Tick c = sensors[j + 2].bound(n, true);
        const Tick relative = 5 * (b > c ? b : c);
        return 4 * a - (relative > 6000000 ? relative : 6000000);
    }
};
}

int main() {
    Frame frame;
    if (!frame.read(std::cin)) {
        std::cerr << "Invalid acquisition. Hold for review.\n";
        return 2;
    }
    const Tick x = frame.clearance(0);
    const Tick y = frame.clearance(3);
    std::cout << x << " " << y << " " << (x > 0 && y > 0 ? 1 : 0) << "\n";
    return 0;
}
