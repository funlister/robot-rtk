
#pragma once
// Интерфейс приёмника PS2: обмен данными и чтение органов управления.
constexpr int DAT_PIN=4,CMD_PIN=2,ATT_PIN=5,CLK_PIN=15;
void padInit(){
  pinMode(DAT_PIN,INPUT_PULLUP);
  for(int pin : {ATT_PIN,CLK_PIN,CMD_PIN}){
    pinMode(pin,OUTPUT);
    digitalWrite(pin,HIGH);
  }
}

bool readPad(){
  uint8_t rx[21]={};
  digitalWrite(ATT_PIN,LOW);
  delayMicroseconds(20);
  int length=9;
  for(int j=0;j<length;j++){
    uint8_t tx=j==0?1:j==1?0x42:0;
    for(int bit=0;bit<8;bit++){
      digitalWrite(CMD_PIN,(tx>>bit)&1);
      digitalWrite(CLK_PIN,LOW);
      // Sample before rising CLK: some receivers advance DAT at that edge.
      delayMicroseconds(8);
      if(digitalRead(DAT_PIN)) rx[j]|=1<<bit;
      digitalWrite(CLK_PIN,HIGH);
      delayMicroseconds(8);
    }
    if(j==1) length=rx[1]==0x41?5:rx[1]==0x79?21:9;
    delayMicroseconds(25);
  }
  digitalWrite(ATT_PIN,HIGH);
  digitalWrite(CMD_PIN,HIGH);
  padId=rx[1];
  padKeys=uint16_t(~(rx[3]|(rx[4]<<8)));
  rightStickY=length==5?128:rx[6];
  padX=length==5?128:rx[5];
  leftStickX=length==5?128:rx[7];
  padY=length==5?128:rx[8];
  return rx[0]==255 && rx[2]==0x5a && (padId==0x41||padId==0x73||padId==0x79)
         && padKeys!=0xffff;
}
constexpr int PAD_MAX_RPM=60;
int padAxis(int x){
  // 10% of half travel: offsets 0..12 are neutral, 13 starts at 20 rpm.
  constexpr int first = (127*10+99)/100;
  int magnitude=abs(x);
  if(magnitude<first)return 0;
  if(magnitude>127)magnitude=127;
  return (x>0?1:-1)*(20+(magnitude-first)*(PAD_MAX_RPM-20)/(127-first));
}
void servicePad(uint32_t now){
  if(now-padPoll<25)return;
  padPoll=now;
  uint8_t previous=padId;
  padValid=readPad();
  if(padTest || !ready || (armed&&!padOwn) || now-usbTime<1000 || !padValid ||
     previous!=padId || (padKeys&0x0009) || !calibrated()){
    padNeutral=0;
    if(padOwn)stopAll("PAD STOP");
    return;
  }
  int f=padAxis(128-padY), side=padAxis(leftStickX-128), turn=padAxis(padX-128);
  const int dir=padKeys&0xf0;
  if(dir){
    f=dir==0x10?PAD_MAX_RPM:dir==0x40?-PAD_MAX_RPM:0;
    side=dir==0x20?PAD_MAX_RPM:dir==0x80?-PAD_MAX_RPM:0;
    turn=0;
  }else if(turn){
    side=f=0;
  }
  // Latch only after 12 neutral samples and a fresh L1 press.
  // stopAll clears padOwn and padNeutral on SELECT, START or a fault.
  if(!padOwn){
    if(!padKeys && !f && !side && !turn){
      if(padNeutral<12) ++padNeutral;
      return;
    }
    const bool enable=padNeutral>=12 && padKeys==0x400 && !f && !side && !turn;
    padNeutral=0;
    if(!enable) return;
    padOwn=armed=true;
    mode='R';
    Serial.println("PAD ON");
  }
  lastRx=now;
  // X: combine longitudinal and lateral commands, preserving their ratio.
  const int wheel[4]={f+side+turn,f-side-turn,f-side+turn,f+side-turn};
  int peak=PAD_MAX_RPM;
  for(int rpm : wheel) peak=max(peak,abs(rpm));
  for(int i=0;i<4;i++) target[i]=int(roundf(float(PAD_MAX_RPM)*wheel[i]/peak));
}



