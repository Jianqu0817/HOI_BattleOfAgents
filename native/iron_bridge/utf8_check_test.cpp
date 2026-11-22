// Standalone asserts for the shared UTF-8 validator; exits non-zero on failure.
#include "utf8_valid.hpp"
#include <cstdio>

using iron::text::valid_utf8;

static int failures = 0;
static void expect(bool value, const char* label) {
    if (!value) { std::printf("FAIL %s\n", label); ++failures; }
}

int main() {
    expect(valid_utf8(""), "empty");
    expect(valid_utf8("plain ascii"), "ascii");
    expect(valid_utf8("\xC3\xA9"), "two byte sequence");
    expect(valid_utf8("\xE4\xB8\xAD"), "three byte sequence");
    expect(valid_utf8("\xF0\x9F\x98\x80"), "four byte sequence");
    expect(valid_utf8("mix\xC3\xA9" "ed\xE4\xB8\xAD" "text"), "mixed ascii and multibyte");
    expect(!valid_utf8("\x80"), "stray continuation byte");
    expect(!valid_utf8("\xC0\x80"), "overlong two byte encoding");
    expect(!valid_utf8("\xC1\xBF"), "overlong two byte high");
    expect(!valid_utf8("\xE0\x80\x80"), "overlong three byte encoding");
    expect(!valid_utf8("\xED\xA0\x80"), "utf-16 surrogate encoded as utf-8");
    expect(!valid_utf8("\xF4\x90\x80\x80"), "beyond u+10ffff");
    expect(!valid_utf8("\xF5\x80\x80\x80"), "f5 lead byte");
    expect(!valid_utf8("\xC3"), "truncated two byte lead");
    expect(!valid_utf8("\xE4\xB8"), "truncated three byte sequence");
    expect(!valid_utf8("\xC3\xA9\x80"), "continuation byte after complete sequence");
    expect(!valid_utf8("\xFF"), "ff lead byte");
    if (failures) { std::printf("utf8 check FAILED: %d\n", failures); return 1; }
    std::printf("utf8 check OK\n");
    return 0;
}
