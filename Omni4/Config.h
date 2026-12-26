#pragma once
// Конфигурация выводов ESP32 и параметров четырёх приводов.
#include <stdint.h>

// Порядок всегда FL, FR, RL, RR. Используются номера GPIO, не номера ножек.
// №1 слева, №2 справа. На обеих платах A (IN1/IN2) сзади, B (IN3/IN4) спереди.
constexpr uint8_t DRIVE[4][2] = {
  {27,13}, // FL — №1 B
  {21,22}, // FR — №2 B
  {25,26}, // RL — №1 A
  {16,17}  // RR — №2 A, IN1 = GPIO16 (RX2), IN2 = GPIO17 (TX2)
};
// Энкодеры остаются привязаны к своим колёсам независимо от клемм мостов.
constexpr uint8_t ENC_A[4] = {32,33,23,14};
constexpr uint8_t ENC_B[4] = {34,35,36,39};
constexpr int MOTOR_SIGN[4] = {1,-1,-1,1}; // FL, FR, RL, RR — инверсия FR и RL
constexpr int ENC_SIGN[4]   = {-1,1,-1,1}; // FL и RL инвертированы по замерам
constexpr int LIMIT = 90;                // максимум из 255 на этапе наладки
constexpr int SLEW = 15;                 // увеличение ШИМ за 50 мс
constexpr uint32_t PERIOD = 50;
constexpr uint32_t TIMEOUT = 300;
constexpr uint32_t REVERSE_MS = 500;

// Общая оценка по меткам: 8967 нарастающих фронтов A за 13 оборотов.
constexpr float CPR[4] = {690,690,690,690};
// JGY-370 DC6V150RPM: 150 об/мин с маркировки — начальная оценка.
constexpr float FREE_RPM[4] = {150,150,150,150};
// Начальные коэффициенты, требуют настройки на роботе. D изначально выключен.
constexpr float RPM60[4]={46.46f,39.64f,39.97f,30.78f};
constexpr int R_MAX=153;
constexpr float KP = 1.15f, KI = 4.5f, KD = 0.0f;
static_assert(LIMIT > 0 && LIMIT <= 255 && SLEW > 0, "Invalid PWM settings");
