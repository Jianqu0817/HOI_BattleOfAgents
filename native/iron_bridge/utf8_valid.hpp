// Strict UTF-8 validation shared by reply text escapers (review P2-15).
// A raw invalid byte (e.g. cp1252 mod text) inside a JSON reply makes the
// receipt unreadable on the Python side and, being cached under the request
// id, permanently so. Escapers consult this before passing high bytes through.
#pragma once
#include <cstddef>
#include <string_view>

namespace iron::text {
inline bool valid_utf8(std::string_view s) {
    std::size_t i = 0;
    while (i < s.size()) {
        const unsigned char lead = static_cast<unsigned char>(s[i]);
        std::size_t need = 0;
        unsigned char low = 0x80, high = 0xBF;
        if (lead < 0x80) { ++i; continue; }
        if (lead >= 0xC2 && lead <= 0xDF) need = 1;
        else if (lead >= 0xE0 && lead <= 0xEF) {
            need = 2;
            if (lead == 0xE0) low = 0xA0; else if (lead == 0xED) high = 0x9F;
        } else if (lead >= 0xF0 && lead <= 0xF4) {
            need = 3;
            if (lead == 0xF0) low = 0x90; else if (lead == 0xF4) high = 0x8F;
        } else return false;
        if (i + need >= s.size()) return false;
        for (std::size_t k = 1; k <= need; ++k) {
            const unsigned char next = static_cast<unsigned char>(s[i + k]);
            if (k == 1 ? (next < low || next > high) : (next & 0xC0) != 0x80) return false;
        }
        i += need + 1;
    }
    return true;
}
}
