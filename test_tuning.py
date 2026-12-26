# Проверки алгоритма настройки ПИ-регулятора на имитации.
import control as c
from threading import Event

from types import SimpleNamespace
class Sim:
    link=SimpleNamespace(in_waiting=0)
    t=0
    g=(360,600)
    active=False
    def __init__(self,port):pass
    def __enter__(self):return self
    def __exit__(self,*args):self.stop()
    def stop(self):self.active=False;self.ack="OK STOP"
    def wait(self,s):assert self.ack==s or s=='OK STOP'
    ack=''
    def arm(self):pass
    def wheels(self,v,mode):
        assert v==[0,0,25,0] and mode=='R'
        self.active=True
    def send(self,s):
        if s.startswith('PI '):
            assert not self.active
            self.g=tuple(map(int,s.split()[2:]))
            self.ack='OK PI'
        else:
            assert s=='READ2'
            self.ack='read'
    def read(self):
        self.t+=.1
        if self.ack=='OK STOP':
            self.ack=''
            return 'OK STOP'
        if self.ack=='read':
            self.ack=''
            return 'GAINS 2 %d %d'%self.g
        if self.active:
            v=25+abs(self.g[0]-486)//60
            return f'T R 0 0 100 0 0 0 110 0 0 0 {v} 0'
        return 'T S '+'0 '*12

if __name__=='__main__':
    sim=Sim('')
    c.Robot=lambda port:sim
    c.now=lambda:sim.t
    c.check_port=lambda p:None
    class Fast(Event):
        def wait(self,delay):return self.is_set()
    stop=Fast()
    events=[]
    real=c.trial
    def trial(r,i,target,cancel,emit):
        result=real(r,i,target,cancel,emit)
        n=sum(k=='begin' for k,v in events)
        assert n<=12
        return (1.25 if n<12 else 1.24,)+result[1:]
    c.trial=trial
    msg=c.run('',2,25,'auto',None,stop,lambda k,v:events.append((k,v)))
    assert '4.960%' in msg and len([1 for k,v in events if k=='row'])==12
    assert events[-1][0]=='best' and sim.g==(360,600) and not sim.active
    c.trial=real
    def partial(k,v):
        if k=='point':stop.set()
    c.run('',2,25,'auto',None,stop,partial)
    assert not sim.active and sim.g==(360,600)
    stop.clear()
    events=[]
    def after(k,v):
        events.append((k,v))
        if k=='row' and v[0]==2:stop.set()
    msg=c.run('',2,25,'auto',None,stop,after)
    assert events[-1]==('best',((360,600),(460,600))) and not sim.active
    assert sim.g==(360,600)
    print('OK')

    class FaultSim(Sim):
        starts=0
        pending=False
        def arm(self): self.starts+=1
        def wheels(self,v,mode):
            assert v==[0,0,0,80]
            self.active=True
        def send(self,s):
            super().send(s.replace('READ7','READ2'))
        def read(self):
            if self.pending:
                self.pending=False
                raise RuntimeError('ERR DISARMED')
            if self.active:
                self.pending=True
                raise RuntimeError('ERR STALL')
            return super().read().replace('GAINS 2','GAINS 7')
    stop.clear()
    sim=FaultSim('')
    try:
        c.run('',3,80,'auto',None,stop,lambda *args:None)
    except RuntimeError as err:
        assert str(err)=='ERR STALL',err
    else: raise AssertionError
    assert sim.starts==1 and not sim.active and not sim.pending
    print('RR 80 fault OK')
