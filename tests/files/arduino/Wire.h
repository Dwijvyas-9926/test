#pragma once
#include "Arduino.h"
struct TwoWire {
  void begin(int = 0, int = 0) {}
  void beginTransmission(int) {}
  size_t write(uint8_t) { return 1; }
  uint8_t endTransmission(bool = true) { return 0; }
  uint8_t requestFrom(int, int) { return 0; }
  int read() { return 0; }
};
extern TwoWire Wire;
