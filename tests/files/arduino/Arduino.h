// Just enough for a compiler to check a sketch. It does nothing.
#pragma once
#include <cstddef>
#include <cstdint>
typedef uint8_t byte;
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define HEX 16
#define SERIAL_8N1 0
enum { A0 = 54, A1, A2, A3, A4, A5, D0, D1, D2, D3, D4, D5, D6, D7, D8 };
class __FlashStringHelper;
#define F(text) (reinterpret_cast<const __FlashStringHelper *>(text))
struct Port {
  void begin(long, int = 0, int = 0, int = 0) {}
  int available() { return 0; }
  int read() { return 0; }
  size_t write(int) { return 1; }
  template <class T> size_t print(T, int = 10) { return 1; }
  template <class T> size_t println(T, int = 10) { return 1; }
  size_t println() { return 1; }
};
extern Port Serial, Serial1;
void pinMode(int, int);
void digitalWrite(int, int);
int digitalRead(int);
int analogRead(int);
unsigned long millis();
unsigned long pulseIn(int, int, unsigned long = 1000000UL);
void delay(unsigned long);
void delayMicroseconds(unsigned int);
void noInterrupts();
void interrupts();
