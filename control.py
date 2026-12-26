# Анализ телеметрии и подбор коэффициентов регулятора скорости.
from robot import Robot, State
from time import monotonic as now
from statistics import mean
from serial.tools.list_ports import comports

def check_port(port):
    if not any(d.device==port and (d.vid,d.pid,d.serial_number)==(0x10c4,0xea60,'0001') for d in comports()):
        raise RuntimeError('Не найден USB адаптер робота CP210x 0001')

def read_pi(r,i):
    r.send(f'READ{i}')
    end=now()+1
    while now()<end:
        s=r.read()
        if s.startswith(f'GAINS {i} '):
            p,k=map(int,s.split()[2:])
            return p,k
    raise TimeoutError('Нет ответа о коэффициентах')

def apply(r,i,g):
    r.send(f'PI {i} {g[0]} {g[1]}')
    r.wait('OK PI')
    if read_pi(r,i)!=g:
        raise RuntimeError('Ошибка проверки PI')

def idle(r):
    r.stop()
    # Firmware can report a fault followed by DISARMED for an in-flight command.
    deadline=now()+1
    fault=None
    while now()<deadline:
        try:
            if r.read()=='OK STOP':
                break
        except RuntimeError as err:
            if not str(err).startswith('ERR '):
                raise
            if fault is None:
                fault=err
    else:
        raise TimeoutError(f"{fault or ''} Нет подтверждения STOP")
    samples=[]
    end=now()+1.5
    while now()<end:
        s=r.read()
        if s.startswith('T '):
            a=State.parse(s)
            if a.mode!='S' or any(a.pwm):
                raise RuntimeError('ШИМ не отключён')
            samples.append(a.ticks)
            if len(samples)>=6 and len(set(samples[-4:]))==1:
                if fault: raise fault
                return
    raise RuntimeError('Нет подтверждения покоя')

def neighbors(g,level):
    p,k=g
    dp,dk=[(100,200),(50,100),(25,50),(10,20),(5,10)][level%5]
    for a,b in [(dp,0),(-dp,0),(0,dk),(0,-dk),(dp,dk),(-dp,-dk),(dp,-dk),(-dp,dk)]:
        pair=(min(500,max(50,p+a)),min(900,max(100,k+b)))
        if pair!=g: yield pair

def score(data,target):
    y=[v for t,v in data if t>=2]
    if len(y)<65:
        raise RuntimeError('Недостаточно данных')
    return mean(abs(v-target) for v in y),mean(y),min(y),max(y)

def trial(r,i,target,cancel,emit):
    values=[0]*4
    values[i]=target
    data=[]
    try:
        if cancel.is_set(): raise InterruptedError('Отменено')
        idle(r)
        if cancel.is_set(): raise InterruptedError('Отменено')
        r.arm()
        start=last=send=now()
        while now()-start<10:
            if cancel.is_set(): raise InterruptedError('Отменено')
            t=now()
            if t-last>.32: raise TimeoutError('Пропала телеметрия')
            # Handle queued fault frames before issuing another setpoint.
            if t>=send and not r.link.in_waiting:
                if t-send>.19: raise TimeoutError('Пауза USB перед командой скорости')
                r.wheels(values,'R')
                send=t+.05
            s=r.read()
            if not s.startswith('T '): continue
            a=State.parse(s)
            if a.mode=='A' and not data: continue
            v=a.rpm[i]
            if a.mode!='R' or any(x for j,x in enumerate(a.pwm) if j!=i) or v< -2 or v>target+15:
                raise RuntimeError('Нештатная скорость или режим')
            last=now()
            data.append((last-start,v))
            emit('point',data[-1])
    except Exception as first:
        try:
            idle(r)
        except Exception as secondary:
            if str(secondary) != 'ERR DISARMED':
                raise RuntimeError(f'{first} / {secondary}') from first
        raise
    else:
        idle(r)
    return score(data,target)

def run(port,i,target,action,selected,cancel,emit):
    check_port(port)
    with Robot(port) as r:
        idle(r)
        if not 0 <= i < 4 or not 20 <= target <= 80:
            raise ValueError('Проверьте колесо и задание')
        slot=i+4 if target>50 else i
        base=read_pi(r,slot)
        emit('base',base)
        if action=='read': return 'Настройки прочитаны'
        if action=='save':
            if selected[0]!=base: raise RuntimeError('PI изменились. Повторите подбор')
            apply(r,slot,selected[1])
            r.send(f'SAVE{slot}')
            r.wait('OK SAVE')
            if read_pi(r,slot)!=selected[1]: raise RuntimeError('Проверка записи не пройдена')
            return 'Записано в память ESP32'
        best=None
        level=0
        batch=[base]
        count=0
        try:
            while not cancel.is_set():
                if not batch:
                    batch=list(dict.fromkeys(neighbors(best[1],level+2 if target>50 else level)))
                    level+=1
                g=batch.pop(0)
                apply(r,slot,g)
                count+=1
                emit('begin',(count,g))
                try:
                    result=trial(r,i,target,cancel,emit)
                except InterruptedError:
                    if not cancel.is_set(): raise
                    break
                error=result[0]*100/target
                improved=best is None or error<best[0]
                if improved: best=(error,g)
                emit('row',(count,g,result,error,improved))
                if action!='auto' or error<5: break
                if cancel.wait(2): break
        except Exception as first:
            try:
                apply(r,slot,base)
            except Exception as restore:
                raise RuntimeError(f'{first} / Ошибка возврата PI: {restore}') from first
            raise
        else:
            apply(r,slot,base)
        if best is None: return 'Остановлено до завершения первого замера'
        if best[1]!=base: emit('best',(base,best[1]))
        reason='Тест завершён' if action!='auto' else ('Цель достигнута' if best[0]<5 else 'Остановлено')
        return f'{reason} • Лучшая ошибка {best[0]:.3f}% • '+('Можно сохранить в ESP32' if best[1]!=base else 'Исходные настройки')
