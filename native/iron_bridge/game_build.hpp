#pragma once

#include <string_view>

namespace iron::game_build {
struct Profile {
    std::string_view id;
    std::string_view sha256;
};

inline constexpr Profile v1_19_4_2{
    "6ae9f874_35ea878", "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037"};
inline constexpr Profile v1_19_5_0{
    "6aec984b_35ea878", "709f916afbebcfe64a26678702691aeb40945d206074c2a80de8e9d601fce148"};

// Opt in only from a module whose native entry points were checked for both
// builds. Its own byte pins and in-game object guards still apply.
constexpr const Profile* identify(std::string_view sha256) {
    if (sha256 == v1_19_4_2.sha256) return &v1_19_4_2;
    if (sha256 == v1_19_5_0.sha256) return &v1_19_5_0;
    return nullptr;
}
}
