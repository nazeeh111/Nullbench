// Independent exhaustive check. Build with instruments/field_gate.cpp.
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <string>

int field_gate(const std::uint8_t sample[4], unsigned present);

namespace {
void check(bool ok) {
    if (!ok) { std::cerr << "inconsistent gate screen\n"; std::exit(2); }
}

constexpr unsigned offset[] = {0, 1, 3, 4};
constexpr unsigned mask[] = {15, 14, 13, 11, 7};
unsigned prefixes = 0, errors = 0;

void certify(std::uint64_t prefix, int verdict) {
    std::uint8_t sample[4];
    for (unsigned j = 0; j < 4; ++j) sample[j] = (prefix >> (8 * offset[j])) & 255U;
    for (unsigned m : mask) {
        check(field_gate(sample, m) == verdict);
        for (unsigned j = 0; j != 32; ++j) {
            if ((m & (1U << (j / 8))) == 0) continue;
            sample[j / 8] ^= 1U << (j % 8);
            check(field_gate(sample, m) == verdict);
            ++errors;
            sample[j / 8] ^= 1U << (j % 8);
        }
    }
}

// Generate the language one bit at a time. The first and last runs can be cut.
void generate(unsigned used, bool last, unsigned run, std::uint64_t value) {
    if (used == 40) {
        certify(value, 2);
        ++prefixes;
        return;
    }
    if (run < 29) generate(used + 1, last, run + 1, value * 2 + last);
    if (used == run || run >= 19) generate(used + 1, !last, 1, value * 2 + !last);
}

void self_test() {
    const std::uint8_t zero[4] = {};
    check(field_gate(nullptr, 15) == -1);
    for (unsigned i = 0; i != 32; ++i) {
        const bool valid = std::find(std::begin(mask), std::end(mask), i) != std::end(mask);
        check(field_gate(zero, i) == (valid ? 0 : -1));
    }
    certify(0, 0);
    certify((std::uint64_t{1} << 40) - 1, 1);
    generate(1, false, 1, 0);
    generate(1, true, 1, 1);
    check(prefixes == 370 && errors == 372 * 128);
    // A direct counterexample for every ordered triple of byte residues.
    unsigned rejected = 0;
    for (unsigned a = 0; a != 6; ++a)
        for (unsigned b = 0; b != 6; ++b)
            for (unsigned c = 0; c != 6; ++c) {
                bool conflict = false;
                for (unsigned phase = 0; phase != 6; ++phase) {
                    int high = 0;
                    for (unsigned point : {a, b, c}) high += (point + phase) % 6 < 3;
                    if (high >= 2) conflict = true;
                }
                if (conflict) ++rejected;
            }
    check(rejected == 216);
    std::cout << prefixes << " live strings, " << errors
              << " single flips, " << rejected << " ordered triples\n";
}

void captures() {
    std::array<unsigned char, 4095> data{};
    std::array<int, 4095> population{};
    while (std::cin.read(reinterpret_cast<char*>(data.data()), data.size())) {
        int total = 0;
        for (std::size_t i = 0; i != data.size(); ++i) {
            int bits = 0;
            for (int b = 0; b != 8; ++b) bits += (data[i] >> b) & 1U;
            population[i] = bits;
            total += bits;
        }
        int expected = total == 0 ? 0 : (total == 32760 ? 1 : 2);
        int shortest = 32, undecided = 0, fragile = 0;
        for (std::size_t i = 0; i + 4 < data.size(); ++i) {
            std::uint8_t packet[4];
            for (int k = 0; k != 4; ++k) packet[k] = data[i + offset[k]];
            bool agree = true;
            int distance = 32;
            for (unsigned m : mask) {
                if (field_gate(packet, m) != expected) agree = false;
                int zeros = 0, ones = 0;
                for (int k = 0; k != 4; ++k) {
                    if ((m & (1U << k)) == 0) continue;
                    ones += population[i + offset[k]];
                    zeros += 8 - population[i + offset[k]];
                }
                distance = std::min(distance, std::min(zeros, ones));
            }
            shortest = std::min(shortest, distance);
            if (!agree) ++undecided;
            if (expected == 2 && distance < 3) ++fragile;
        }
        std::cout << expected << ' ' << shortest << ' ' << undecided << ' ' << fragile << '\n';
    }
    check(std::cin.eof() && std::cin.gcount() == 0);
}
}  // namespace

int main(int argc, char* argv[]) {
    if (argc == 1) self_test();
    else if (argc == 2 && std::string(argv[1]) == "captures") captures();
    else return 2;
    return 0;
}
