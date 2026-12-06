// Host test for the parent-PIN recovery code (esphome/pw_recovery.h).
#include <cstdio>
#include <string>
#include "../esphome/pw_recovery.h"

int main() {
  int failures = 0;
  auto expect = [&](const std::string &got, const std::string &want, const char *what) {
    if (got != want) { std::printf("FAIL %s: got '%s' want '%s'\n", what, got.c_str(), want.c_str()); failures++; }
  };
  using namespace pw_recovery;
  const uint8_t zeros[RANDOM_BYTES] = {};
  const uint8_t ones[RANDOM_BYTES] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
  const uint8_t mixed[RANDOM_BYTES] = {0x00, 0x44, 0x32, 0x14, 0xc7, 0x42, 0x54, 0xb6, 0x35, 0xcf};
  expect(format(zeros, RANDOM_BYTES), "0000-0000-0000-0000", "zeros");
  expect(format(ones, RANDOM_BYTES), "ZZZZ-ZZZZ-ZZZZ-ZZZZ", "ones");
  expect(format(mixed, RANDOM_BYTES), "0123-4567-89AB-CDEF", "bit order");

  expect(normalize("0123-4567-89AB-CDEF"), "0123456789ABCDEF", "dashes");
  expect(normalize("o123 4567 89ab cdef"), "0123456789ABCDEF", "lower case, spaces, O as 0");
  expect(normalize("ZZZZ-ZZZZ-ZZZZ-ZZIL"), "ZZZZZZZZZZZZZZ11", "I and L as 1");
  expect(normalize("0123-4567-89AB-CDE"), "", "too short");
  expect(normalize("0123-4567-89AB-CDEFG"), "", "too long");
  expect(normalize("0123-4567-89AB-CDEU"), "", "U is not in the alphabet");
  expect(normalize("1234"), "", "a PIN is not a code");

  expect(valid_pin("1234") ? "y" : "n", "y", "4 digits");
  expect(valid_pin("12345678") ? "y" : "n", "y", "8 digits");
  expect(valid_pin("123") ? "y" : "n", "n", "3 digits");
  expect(valid_pin("123456789") ? "y" : "n", "n", "9 digits");
  expect(valid_pin("12a4") ? "y" : "n", "n", "letter");
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
