// Offline PE witnesses only. This is not an operation or an injectable backend.
#pragma once
#include "sidecar_pins.hpp"
namespace iron::supply_motorization_evidence {
inline bool pins(std::uintptr_t image) {
 return iron::sidecar::pin(image,0x199bde2,"488d053f7e0f01") &&
        iron::sidecar::pin(image,0x19980d0,"488d8ba8160000") &&
        iron::sidecar::pin(image,0x1998139,"488d05f0170000") &&
        iron::sidecar::pin(image,0x1999b1b,"e850d091ff") &&
        iron::sidecar::pin(image,0x1999b2e,"e84db379ff") &&
        iron::sidecar::pin(image,0x1999b33,"0fb638ffc7b8abaaaaaaf7e7d1ea8d04522bf8") &&
        iron::sidecar::pin(image,0x1999b70,"400fb6cf6681c9000166894c2420440fb74d674c8d456f488bd6488bc8e83e8983ff") &&
        iron::sidecar::pin(image,0x1999b8d,"e83e8983ff") &&
        iron::sidecar::pin(image,0x1999b9e,"e8ada69200") &&
        iron::sidecar::pin(image,0x11d24d0,"c6410800488d057d158401c7410cffffffff4533d24c895110488901c74118ffff00004c89511c8b028941280fb74424286689412e664489492c498b0048894130488bc1c3") &&
        iron::sidecar::pin(image,0x11f4a21,"488b0d888c1e028b57304883c108488b01ff104885c0740d837f28000f9fc04883c4305fc34883c4305fc3") &&
        iron::sidecar::pin(image,0x199ab20,"488b4424588b108b4424303bc2741685c0742a85d27426488d4c2430e8afda26ff84c0741880bb391c000000750f488b17806775ef488bceff5278eb15") &&
        iron::sidecar::pin(image,0x11e9593,"450fb6652e413ac40f84f9000000") &&
        iron::sidecar::pin(image,0x11e9671,"44886304c645e000eb1f") &&
        iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430e8dd") &&
        iron::sidecar::pin(image,0xc07690,"48895c2410574883ec30803d707fa802") &&
        iron::sidecar::pin(image,0xc08790,"40534883ec3048833d124f7d0200488b") &&
        iron::sidecar::pin(image,0x12b6b70,"40534883ec20488d9988010000488bcbe8ab59fe") &&
        iron::sidecar::pin(image,0x1134e80,"48895c241048896c24204c89442418565741544155415648") &&
        iron::sidecar::pin(image,0xb8e400,"488b8930050000488b0148ffa0880000") &&
        iron::sidecar::pin(image,0x25a01dc,"40534883ec20488bd9eb0f488bcbe89d") &&
        iron::sidecar::pin(image,0xe220f0,"40534883ec20488d05a3d39701488bd9488901f6c201740a") &&
        iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ffffff4881ec9001000048") &&
        iron::sidecar::pin(image,0x157d780,"496391cc0200004d8b81c0020000") &&
        iron::sidecar::pin(image,0x199a6a4,"8b4c24388b4424303bc8745f85c9741885c07414488d4c2430e8cee026ff3944243c74478b442430c68339") &&
        iron::sidecar::pin(image,0x199a8d5,"498bcce833d511ff4084ff75204038bb3a1c000074174038bb381c0000750e8b4c2450394840750541b401eb034532e4");
}
}
