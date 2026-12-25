#pragma once
#include "Arduino.h"
struct SoftwareSerial : Port {
  SoftwareSerial(int, int) {}
};
