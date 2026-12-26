# Графический интерфейс настройки ПИ-регуляторов отдельных колёс.
import tkinter as tk
from tkinter import ttk,messagebox,font
from threading import Event,Thread
from queue import Queue,Empty
from control import run,comports
from omnitune_ui import port_choices,ui_font
import sys

root=tk.Tk()
root.title('OmniTune   •   ESP32')
check_mode='--check' in sys.argv
linux=sys.platform.startswith('linux')
if linux:
    width=min(1060,root.winfo_screenwidth()-32)
    height=min(760,root.winfo_screenheight()-70)
    root.geometry(f'{width}x{height}')
    root.minsize(min(900,width),min(660,height))
else:
    root.geometry('880x710')
    root.minsize(800,660)
bg='#eff4f8'
ink='#112d45'
green='#00776a'
root.configure(bg=bg)
family=ui_font(sys.platform,font.families(root),font.nametofont('TkDefaultFont').actual('family'))
root.option_add('*Font',f'{{{family}}} 10')
if linux:
    style=ttk.Style(root)
    style.configure('Treeview',font=(family,10),rowheight=25)
    style.configure('Treeview.Heading',font=(family,10,'bold'))
def bar(color=bg):
    f=tk.Frame(root,bg=color)
    f.pack(fill='x',padx=20,pady=5)
    return f
def label(f,s,size=10,color=ink):
    w=tk.Label(f,text=s,bg=f['bg'],fg=color,font=(family,size,'bold'))
    w.pack(side='left',padx=5)
    return w
def button(f,s,cmd,color=ink):
    w=tk.Button(f,text=s,command=cmd,bg=color,fg='white',relief='flat',padx=12,pady=7,cursor='hand2')
    w.pack(side='left',padx=4)
    return w
f=bar()
label(f,'OmniTune',20)
label(f,'Настройка ПИ-регулятора   /   ESP32',12,green)
f=bar()
def combo(name,items,width,i):
    label(f,name)
    w=ttk.Combobox(f,values=items,width=width,state='readonly')
    if items:w.current(i)
    w.pack(side='left',padx=4)
    w.bind('<<ComboboxSelected>>',lambda e:clear())
    return w
def available_ports():
    try:
        return port_choices([] if check_mode else comports(),sys.platform)
    except OSError:
        return port_choices([],sys.platform)
port=combo('USB',available_ports(),17 if linux else 8,0)
def refresh_ports():
    previous=port.get()
    choices=available_ports()
    port.configure(values=choices)
    if previous in choices:port.set(previous)
    else:
        port.set(choices[0] if choices else '')
        if previous!=port.get():clear()
port.configure(postcommand=refresh_ports)
wheel=combo('Колесо',['Переднее левое','Переднее правое','Заднее левое','Заднее правое'],19,3)
rpm=combo('об/мин',list(range(20,81,5)),5,12)
f=bar()
read=button(f,'Прочитать',lambda:start('read'))
test=button(f,'Тест · 10 с',lambda:start('test'))
auto=button(f,'Автоподбор',lambda:start('auto'),green)
save=button(f,'Сохранить в ESP32',lambda:start('save'),green)
cancel=Event()
stop=button(f,'СТОП  Esc',cancel.set,'#bc3043')
root.bind('<Escape>',lambda e:cancel.set())
f=bar()
profile=label(f,'',10,green)
info=label(f,'',10)
live=label(f,'',11,green)
plot=tk.Canvas(root,bg='white',highlightthickness=0,height=210)
plot.pack(fill='both',expand=True,padx=24,pady=4)
f=bar()
label(f,'Скорость по энкодеру',10,green)
label(f,'  – –  Задание',10,'#b46718')
label(f,'     Оценка с 2-й по 10-ю секунду',10)
table=ttk.Treeview(root,columns=list('abcdefgh'),show='headings',height=5)
for key,title in zip('abcdefgh',['Пуск','Kp','Ki','Средняя','Мин.','Макс.','|Δ| об/мин','Ошибка %']):
    table.heading(key,text=title)
    table.column(key,width=86,anchor='center')
table.pack(fill='x',padx=24,pady=6)
table.tag_configure('best',background='#bdeee2')
status=label(bar(),'',10)
warning=label(bar(),'Только на подставках. Пуски по 10 с до ошибки < 5% или СТОП. Держите выключатель питания под рукой.',9)
if linux:
    warning.configure(wraplength=max(600,width-50),justify='left')
    status.configure(wraplength=max(600,width-50),justify='left')
q=Queue()
busy=closing=False
choice=None
points=[]
def draw(event=None):
    plot.delete('all')
    w,h=plot.winfo_width()-22,plot.winfo_height()-27
    if w<100:return
    ceiling=max(50,((int(rpm.get())+29)//10)*10)
    def y(v):return h-(h-16)*v/ceiling
    def x(t):return 42+(w-42)*t/10
    for v in range(0,ceiling+1,10):
        plot.create_line(42,y(v),w,y(v),fill='#e2eaf1')
        plot.create_text(21,y(v),text=str(v),fill=ink)
    for t in range(11):plot.create_text(x(t),h+13,text=str(t)+' с',fill=ink)
    a=y(int(rpm.get()))
    plot.create_line(42,a,w,a,fill='#c87922',dash=(6,4),width=2)
    if len(points)>1:plot.create_line(*[(x(t),y(v)) for t,v in points],width=2,fill=green)
plot.bind('<Configure>',draw)
def clear():
    global choice
    choice=None
    save.config(state='disabled')
    table.delete(*table.get_children())
    points.clear()
    draw()
    live.config(text='')
    profile.config(text='USB 51–80' if int(rpm.get())>50 else 'USB 20–50')
    info.config(text='Скорость, об/мин')
    status.config(text='Подключите ESP32 по USB и нажмите «Прочитать»')
def fmt(g):return f'Kp {g[0]/100:.2f}    Ki {g[1]/100:.2f}'
def lock(b):
    for w in [read,test,auto]:w.config(state='disabled' if b else 'normal')
    for w in [port,wheel,rpm]:w.config(state='disabled' if b else 'readonly')
    save.config(state='normal' if choice and not b else 'disabled')
    stop.config(state='normal' if b else 'disabled')
def start(action):
    global busy
    if busy:return
    if not port.get():
        status.config(text='USB-порт не найден. Подключите ESP32 и откройте список портов.',fg='#ba2839')
        return
    if action in ('test','auto'):
        n='До ошибки < 5% или СТОП — повторные пуски' if action=='auto' else 'Один пуск'
        if not messagebox.askyesno('Проверка стенда',f'{wheel.get()} • {rpm.get()} об/мин. {n} по 10 с.\nРобот устойчив на подставках, колёса свободны, руки и провода убраны, питание можно быстро отключить?',default='no'):return
    if action=='save':
        if not choice or not messagebox.askyesno('Запись',wheel.get()+'\n'+fmt(choice[1])+'\nСохранить после перезагрузки?',default='no'):return
    else:clear()
    args=(port.get(),wheel.current(),int(rpm.get()),action,choice)
    busy=True
    cancel.clear()
    lock(True)
    status.config(text='Подключение к ESP32…')
    def worker():
        try:msg=run(*args,cancel,lambda k,v:q.put((k,v)))
        except Exception as e:msg='Ошибка • '+str(e) if not isinstance(e,InterruptedError) else str(e)
        q.put(('done',msg))
    Thread(target=worker).start()
def pump():
    global busy,choice
    try:
        while True:
            k,v=q.get_nowait()
            if k=='base':info.config(text='Исходные   '+fmt(v))
            elif k=='begin':
                points.clear()
                count,g=v
                status.config(text=f'Пуск {count}     '+fmt(g)+'     •     Лучшая попытка выделена зелёным')
            elif k=='point':
                points.append(v)
                live.config(text=f'   {v[1]} об/мин    {v[0]:.1f} с')
                draw()
            elif k=='row':
                count,g,(err,avg,lo,hi),pct,improved=v
                if improved:
                    for item in table.get_children(): table.item(item,tags=())
                table.insert('','end',iid=str(count),tags=('best',) if improved else (),
                             values=(count,f'{g[0]/100:.2f}',f'{g[1]/100:.2f}',f'{avg:.2f}',lo,hi,f'{err:.2f}',f'{pct:.3f}'))
                if len(table.get_children())>5:
                    table.delete(next(item for item in table.get_children() if not table.tag_has('best',item)))
                status.config(text=f'Пуск {count} завершён  •  Ошибка {pct:.3f}%  •  ШИМ отключён')
            elif k=='best':
                choice=v
            elif k=='done':
                busy=False
                if v.startswith('Записано'):
                    info.config(text='Сохранено   '+fmt(choice[1]))
                    choice=None
                live.config(text='')
                lock(False)
                status.config(text=v[:96],fg='#ba2839' if v.startswith('Ошибка') else ink)
                if closing:root.destroy();return
    except Empty:pass
    root.after(40,pump)
def close():
    global closing
    closing=True
    cancel.set()
    if not busy:root.destroy()
root.protocol('WM_DELETE_WINDOW',close)
clear()
lock(False)
pump()
if check_mode:
    assert (not port.get() if linux else port.get()=='COM3')
    assert family
    assert rpm.get()=='80' and wheel.current()==3
    assert table.heading('h')['text']=='Ошибка %'
    rpm.set('50')
    clear()
    assert profile['text']=='USB 20–50'
    rpm.set('80')
    clear()
    assert profile['text']=='USB 51–80'
    points.extend([(0,0),(1,25),(2,23)])
    root.update()
    draw()
    root.after(400,close)
root.mainloop()
