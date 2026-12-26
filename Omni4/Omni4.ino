// Основная прошивка: обработка USB-команд, геймпада и обратной связи приводов.
// ESP32-WROOM, два двухканальных ZK-BM1, USB-UART 115200.
#include <Arduino.h>
#include <esp_arduino_version.h>
#include "Config.h"

#if !defined(CONFIG_IDF_TARGET_ESP32)
#error Select a classic ESP32 board and check its GPIO pinout
#endif

#include <Preferences.h>
Preferences prefs;
struct Gains { int p, k; };
// Slots 0..3 normal, 4..7 USB above 50 rpm. Units: hundredths.
Gains gains[8]={{115,450},{115,450},{360,600},{115,450},{85,320},{80,320},{120,300},{155,250}};
bool validPI(Gains g){ return g.p>=50 && g.p<=500 && g.k>=100 && g.k<=900; }
bool storage=false;
volatile uint32_t ticks[4] = {};
portMUX_TYPE lockTicks = portMUX_INITIALIZER_UNLOCKED;
struct EncoderInput { int i, b, sign; } enc[4];

void IRAM_ATTR pulse(void *arg) {
  const EncoderInput &input = *(EncoderInput*)arg;
  const int i = input.i;
  const int delta = digitalRead(input.b) ? input.sign : -input.sign;
  portENTER_CRITICAL_ISR(&lockTicks);
  ticks[i] += delta;
  portEXIT_CRITICAL_ISR(&lockTicks);
}

struct Axis {
  bool running, starting;
  uint32_t startMs;
  int duty, lastSign;
  uint32_t offSince, lastPulse, previous;
  float rpm, integral, oldSpeed, padRamp;
  int wrong;
} motor[4];

bool padTest=false, padOwn=false, padValid=false;
uint8_t padNeutral=0, padId=0;
uint32_t padPoll=0, usbTime=0;
uint16_t padKeys=0;
int rightStickY=128, leftStickX=128, padY=128, padX=128;
bool ready = false, armed = false;
char mode = '-';
int target[4] = {};
uint32_t lastRx, lastStep, lastTx;
// Один стендовый импульс после ARM. Обычные режимы P и R не меняются.
uint32_t kickStart = 0;
int kickAxis = -1;
bool bench = false;
bool allForward = false;
bool measureWheel = false;
constexpr uint32_t FOUR_MS = 6000;
constexpr uint32_t BENCH_MS=500;
constexpr uint32_t KICK_MS=150, TEST_MS=260;
static_assert(TEST_MS < TIMEOUT, "Test must finish before watchdog");
char inputLine[64];
size_t used = 0;
bool discard = false;

void writePin(int i, int side, int value) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(DRIVE[i][side], value);
#else
  ledcWrite(2*i+side, value);
#endif
}

void output(int i, int value, uint32_t now) {
  Axis &a = motor[i];
  if (!value && a.duty) a.offSince = now;
  if (value) a.lastSign = value > 0 ? 1 : -1;
  a.duty = value;
  const int signedPwm = value * MOTOR_SIGN[i];
  // Сначала обнуляем неактивный вход H-моста.
  writePin(i, signedPwm > 0 ? 1 : 0, 0);
  writePin(i, signedPwm > 0 ? 0 : 1, abs(signedPwm));
}

void stopAll(const char *reason) {
  padOwn=false; padNeutral=0;
  armed = false;
  kickAxis = -1;
  bench = false;
  allForward = false;
  measureWheel = false;
  mode = '-';
  for (int i=0; i<4; ++i) {
    target[i] = 0;
    if (ready) output(i, 0, millis());
    motor[i].integral = 0; motor[i].padRamp = 0;
    motor[i].running=false;
    motor[i].starting=false;
    motor[i].wrong = 0;
  }
  if (Serial.availableForWrite() >= 32) Serial.println(reason);
}

bool calibrated() {
  for (int i=0; i<4; ++i)
    if (!(CPR[i] > 0 && FREE_RPM[i] > 0)) return false;
  return true;
}

void parseLine(char *s) {
  usbTime=millis();
  padNeutral=0;
  if (!strcmp(s,"PADTEST")) { padTest=true; stopAll("OK PADTEST"); return; }
  if (!strcmp(s,"PAD?") && !armed) {
    Serial.printf("PAD %s %02X %04X %d %d %d %d\n",padValid?"OK":"OFF",unsigned(padId),unsigned(padKeys),leftStickX,padY,padX,rightStickY);
    return;
  }
  if (padOwn && strcmp(s,"STOP")) { stopAll("ERR PAD BUSY"); return; }
  if (!strcmp(s,"STOP")) { stopAll("OK STOP"); return; }
  if (!ready) { stopAll("ERR PWM"); return; }
  if (!armed && !strncmp(s,"PI ",3)) {
    int i; char extra;
    Gains g;
    if(sscanf(s,"PI %d %d %d %c",&i,&g.p,&g.k,&extra)==3 &&
       i>=0 && i<8 && validPI(g)){
      gains[i]=g; Serial.println("OK PI");
    } else Serial.println("ERR PI");
    return;
  }
  if (!armed && strlen(s)==5 && (!strncmp(s,"READ",4)||!strncmp(s,"SAVE",4))
      && s[4]>='0' && s[4]<='7'){
    int i=s[4]-'0';
    if(s[0]=='R') Serial.printf("GAINS %d %d %d\n",i,gains[i].p,gains[i].k);
    else Serial.println(storage && prefs.putBytes(s+4,&gains[i],sizeof(Gains))==sizeof(Gains)?"OK SAVE":"ERR STORAGE");
    return;
  }
  if (!strcmp(s,"ARM") && !armed) {
    if(padTest){stopAll("ERR TEST");return;}
    lastRx = millis();
    armed = true;
    Serial.println("OK ARM");
    return;
  }
  if (!armed) { stopAll("ERR DISARMED"); return; }
  if (mode=='K') {
    // Подтверждение связи не продлевает стендовый тест.
    if (bench && !strcmp(s,"KEEP")) { lastRx=millis(); return; }
    stopAll("ERR BUSY"); return;
  }
  if (mode=='-' && (!strcmp(s,"K FL") || !strncmp(s,"J ",2) || !strncmp(s,"C ",2) || !strcmp(s,"FWD6"))) {
    allForward = !strcmp(s,"FWD6");
    measureWheel = s[0]=='C';
    bench = allForward || measureWheel || s[0]=='J';
    if (!allForward) {
      const char* wheels[]={"FL","FR","RL","RR"};
      kickAxis=-1;
      for (int j=0;j<4;j++) if (!strcmp(s+2,wheels[j])) kickAxis=j;
      if (kickAxis<0) { stopAll("ERR FORMAT"); return; }
    }
    uint32_t now=millis();
    for (int j=0;j<4;j++) {
      if (motor[j].duty || now-motor[j].offSince<REVERSE_MS) {
        stopAll("ERR BUSY"); return;
      }
    }
    mode='K';
    lastRx=kickStart=now;
    if (measureWheel) motor[kickAxis].lastPulse=now;
    if (allForward) {
      for (int j=0;j<4;j++) output(j,153,now);
    } else output(kickAxis,153,now);
    return;
  }
  char cmd = *s++;
  if ((cmd!='P' && cmd!='R') || (mode!='-' && mode!=cmd)) {
    stopAll("ERR MODE"); return;
  }
  if (cmd=='R' && !calibrated()) { stopAll("ERR CAL"); return; }
  int v[4];
  for (int i=0; i<4; ++i) {
    if (*s!=' ') { stopAll("ERR FORMAT"); return; }
    ++s;
    char *end = nullptr;
    long n = strtol(s,&end,10);
    int cap = cmd=='P' ? LIMIT : min(80, int(FREE_RPM[i]*R_MAX/255.0f));
    if (end==s || n < -cap || n > cap) { stopAll("ERR RANGE"); return; }
    v[i] = int(n);
    s = end;
  }
  if (*s) { stopAll("ERR FORMAT"); return; }
  memcpy(target,v,sizeof(v));
  mode = cmd;
  lastRx = millis();
}

void receiveData() {
  for (int n=0; n<96 && Serial.available(); ++n) {
    int c=Serial.read();
    if (c=='\n') {
      if (!discard && used) {
        inputLine[used]=0;
        parseLine(inputLine);
      }
      used=0; discard=false;
    } else if (c!='\r' && !discard) {
      if (c<32 || c>126 || used>=sizeof(inputLine)-1) {
        discard=true; stopAll("ERR FRAME");
      } else inputLine[used++]=char(c);
    }
  }
}

void control(uint32_t now) {
  uint32_t t[4];
  portENTER_CRITICAL(&lockTicks);
  for (int i=0; i<4; ++i) t[i]=ticks[i];
  portEXIT_CRITICAL(&lockTicks);
  float dt=(now-lastStep)*0.001f;
  lastStep=now;
  for (int i=0; i<4; ++i) {
    Axis &a=motor[i];
    int32_t d=int32_t(t[i]-a.previous);
    a.previous=t[i];
    if (armed && measureWheel && i==kickAxis) {
      if (d>0) a.lastPulse=now;
      if (d < -2 || now-a.lastPulse>=400) {stopAll("ERR FEEDBACK"); return;}
    }
    if (CPR[i]>0) a.rpm += 0.45f*(60.0f*d/(CPR[i]*dt)-a.rpm);
    if (!armed || mode=='K') continue;
    int sign=(target[i]>0)-(target[i]<0);
    if (!sign || (a.lastSign && sign!=a.lastSign &&
                  (a.duty || now-a.offSince < REVERSE_MS))) {
      output(i,0,now);
      a.integral=0; a.padRamp=0; a.wrong=0;
      a.oldSpeed=0; a.lastPulse=now;
      a.running=false; a.starting=false;
      continue;
    }
    const bool highSpeed=!padOwn && mode=='R' && abs(target[i])>50;
    const int slew=highSpeed ? (fabsf(a.rpm)<5 ? 10 : 5) : padOwn ? (fabsf(a.rpm)<5.0f ? 8 : 4) : SLEW;
    int wanted=abs(target[i]);
    if (padOwn || highSpeed) {
      a.padRamp=fminf(float(wanted),a.padRamp+(highSpeed ? 45.0f : 35.0f)*dt);
      wanted=int(roundf(a.padRamp));
    }
    if (mode=='R') {
      if (!a.running) {
        a.running=true; a.lastPulse=a.startMs=now;
        a.starting=(!padOwn && !highSpeed && wanted>=20 || padOwn && i==3 && abs(target[i])>=20) && fabsf(a.rpm)<3 && now-a.offSince>=REVERSE_MS;
      }
      // The rear-right gearbox needs a brief breakaway pulse in pad mode.
      if (padOwn && i==3 && a.starting) {
        if (sign*d>0 || now-a.startMs>=150) {
          a.starting=false;
        } else if (sign*d>=0) {
          output(i,sign*R_MAX,now);
          continue;
        }
      }
      if (sign*d>0) a.lastPulse=now;
      if (sign*d<0) a.wrong+=abs(d);
      if (sign*d>0) a.wrong=0;
      if (a.wrong>=3) { stopAll("ERR SIGN"); return; }
      if (now-a.lastPulse>=800) { stopAll("ERR STALL"); return; }
      float speed=sign*a.rpm, e=wanted-speed;
      if (a.starting && now-a.startMs<200 && speed<0.8f*wanted && wanted>=20) {
        output(i,sign*R_MAX,now);
        continue;
      }
      a.starting=false;
      const bool tunedRR=padOwn && i==3;
      // USB high speed profile, FL FR RL RR. Scale feed by ramped rpm.
      constexpr float duty80[]={80,77,90,130};
      const float feed=highSpeed ? duty80[i]*wanted/80.0f : tunedRR ? 1.8f*wanted : 40.0f+(R_MAX-40.0f)*wanted/RPM60[i];
      const float kp=highSpeed ? gains[i+4].p*0.01f : tunedRR ? 1.8f : gains[i].p*0.01f;
      const float ki=highSpeed ? (wanted<abs(target[i]) ? 0.35f : gains[i+4].k*0.01f) : tunedRR ? 2.5f : gains[i].k*0.01f;
      float u=feed+kp*e+a.integral
              -KD*(speed-a.oldSpeed)/dt;
      a.oldSpeed=speed;
      const int rampCap=(highSpeed || padOwn) ? min(R_MAX,abs(a.duty)+slew) : R_MAX;
        if ((u<rampCap && e>0) || (u>0 && e<0))
        a.integral=constrain(a.integral+ki*e*dt,-float(R_MAX),float(R_MAX));
      wanted=int(roundf(constrain(u,0.0f,float(R_MAX))));
    }
    int ramp=abs(a.duty)+slew;
    // RR USB breakaway: ramp by 13/255 per tick until encoder motion.
    if(highSpeed && i==3 && a.lastPulse==a.startMs && d==0 && fabsf(a.rpm)<3){
      ramp=min(R_MAX,abs(a.duty)+13);
      wanted=max(wanted,min(130,ramp));
    }
    output(i,sign*(wanted<ramp ? wanted : ramp),now);
  }
  if (now-lastTx>=100) {
    lastTx=now;
    char msg[150];
    int n=snprintf(msg,sizeof(msg),"T %c %ld %ld %ld %ld %d %d %d %d %d %d %d %d\n",
      armed ? (mode=='-' ? 'A':mode) : 'S',
      (long)(int32_t)t[0],(long)(int32_t)t[1],(long)(int32_t)t[2],(long)(int32_t)t[3],
      motor[0].duty,motor[1].duty,motor[2].duty,motor[3].duty,
      int(roundf(motor[0].rpm)),int(roundf(motor[1].rpm)),
      int(roundf(motor[2].rpm)),int(roundf(motor[3].rpm)));
    if (n>0 && n<int(sizeof(msg)) && Serial.availableForWrite()>=n)
      Serial.write((const uint8_t*)msg,n);
  }
}

#include "Pad.h"
void setup() {
  padInit();
  Serial.begin(115200);
  bool ok=true;
  for (int i=0;i<4;i++) {
    for (int side=0;side<2;side++) {
      uint8_t pin=DRIVE[i][side];
      pinMode(pin,OUTPUT); digitalWrite(pin,LOW);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
      if (!ledcAttach(pin,1000,8)) ok=false;
#else
      if (!ledcSetup(2*i+side,1000,8)) ok=false;
      ledcAttachPin(pin,2*i+side);
#endif
      writePin(i,side,0);
    }
    pinMode(ENC_A[i],INPUT);
    pinMode(ENC_B[i],INPUT);
    enc[i]={i,ENC_B[i],ENC_SIGN[i]};
    attachInterruptArg(ENC_A[i],pulse,&enc[i],RISING);
  }
  storage=prefs.begin("omniPI",false);
  if(storage) for(int i=0;i<8;i++){
    char key[]={char('0'+i),0};
    Gains g;
    if(prefs.getBytesLength(key)==sizeof(Gains) &&
       prefs.getBytes(key,&g,sizeof(g))==sizeof(g) && validPI(g)) gains[i]=g;
  }
  ready=ok;
  lastStep=millis();
  stopAll(ok ? "READY" : "ERR PWM");
}

void loop() {
  if (armed && millis()-lastRx>=TIMEOUT) stopAll("ERR TIMEOUT");
  receiveData();
  servicePad(millis());
  uint32_t now=millis();
  if (armed && mode=='K') {
    const uint32_t elapsed=now-kickStart;
    if (elapsed>=(measureWheel ? 5000u : (allForward ? FOUR_MS : (bench ? BENCH_MS : TEST_MS)))) stopAll("OK END");
    else if (!bench && elapsed>=KICK_MS && motor[kickAxis].duty>LIMIT)
      output(kickAxis,LIMIT,now);
  }
  if (now-lastStep>=PERIOD) control(now);
  delay(1);
}












