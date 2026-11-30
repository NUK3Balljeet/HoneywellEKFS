"""Honeywell V5 dashboard — requires Arduino Honeywell_Collector_V5.ino.
Install: py -m pip install pyserial matplotlib
Run: py honeywell_dashboard_v5.py
"""
import csv
import math
import os
import queue
import threading
import time
from collections import deque
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox
import serial
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

PORT_DEFAULT = 'COM8'
BAUD = 115200
COLUMNS = [
    'seq','t_us',
    'ax','ay','az','gx','gy','gz','mx','my','mz',
    'linx','liny','linz','gravx','gravy','gravz',
    'qw','qx','qy','qz',
    'heading_deg','roll_deg','pitch_deg',
    'pressure_hpa','temperature_c','relative_alt_m','baro_new',
    'cal_sys','cal_gyro','cal_accel','cal_mag',
    'sys_status','self_test','sys_error','reference_hpa'
]
INTEGERS = {'seq','t_us','baro_new','cal_sys','cal_gyro','cal_accel','cal_mag','sys_status','self_test','sys_error'}

class Dashboard:
    def __init__(self, root):
        self.root = root
        root.title('Honeywell | Sensor Telemetry V5')
        root.geometry('1440x910')
        root.minsize(1050,680)
        self.ser = None
        self.stop_event = threading.Event()
        self.thread = None
        self.q = queue.Queue(maxsize=1200)
        self.record_lock = threading.Lock()
        self.file = None
        self.writer = None
        self.file_path = None
        self.sample_count = 0
        self.rejected = 0
        self.last_t = None
        self.last_seq = None
        self.drop_seq = 0
        self.latest = None
        self.last_wall = None
        self.plot_t = deque(maxlen=400)
        self.plot_heading = deque(maxlen=400)
        self.plot_gyro = deque(maxlen=400)
        self.plot_mag = deque(maxlen=400)
        self.plot_alt = deque(maxlen=400)
        self.plot_acc = deque(maxlen=400)
        self.dirty = False
        self.build_ui()
        root.after(70,self.pump)
        root.after(300,self.draw_plots)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def build_ui(self):
        self.root.configure(bg='#111c2a')
        style=ttk.Style()
        style.theme_use('clam')
        style.configure('TFrame', background='#111c2a')
        style.configure('TLabel', background='#111c2a', foreground='#e8eef5', font=('Segoe UI',10))
        style.configure('TButton', font=('Segoe UI',10), padding=(10,7))
        style.configure('TEntry', padding=6)
        top=ttk.Frame(self.root,padding=12)
        top.pack(fill='x')
        ttk.Label(top,text='HONEYWELL  /  DATA ACQUISITION V5',font=('Segoe UI',15,'bold')).pack(side='left',padx=(0,20))
        ttk.Label(top,text='PORT').pack(side='left')
        self.port=tk.StringVar(value=PORT_DEFAULT)
        ttk.Entry(top,textvariable=self.port,width=9).pack(side='left',padx=(5,10))
        ttk.Button(top,text='Connect',command=self.connect).pack(side='left',padx=3)
        ttk.Button(top,text='Disconnect',command=self.disconnect).pack(side='left',padx=3)
        ttk.Button(top,text='● Record',command=self.start_record).pack(side='left',padx=(15,3))
        ttk.Button(top,text='■ Stop',command=self.stop_record).pack(side='left',padx=3)
        self.status=tk.StringVar(value='Disconnected')
        ttk.Label(top,textvariable=self.status).pack(side='right')
        self.info=tk.StringVar(value='No samples received | 115200 baud | Ready')
        ttk.Label(self.root,textvariable=self.info,padding=(16,0,0,5)).pack(fill='x')
        self.quality=tk.StringVar(value='Quality: waiting for data')
        ttk.Label(self.root,textvariable=self.quality,foreground='#ffd18a',padding=(16,0,0,9)).pack(fill='x')
        body=tk.Frame(self.root,bg='#111c2a')
        body.pack(fill='both',expand=True,padx=12,pady=(0,12))
        left=tk.Frame(body,bg='#1c2b3a',width=344)
        left.pack(side='left',fill='y',padx=(0,12))
        left.pack_propagate(False)
        right=tk.Frame(body,bg='#1c2b3a')
        right.pack(side='left',fill='both',expand=True)
        self.heading=tk.Label(left,text='---.-°',font=('Segoe UI',32,'bold'),bg='#1c2b3a',fg='#64c8ff')
        self.heading.pack(pady=(12,0))
        tk.Label(left,text='BNO055 FUSED HEADING (NOT YET VALIDATED)',font=('Segoe UI',8),bg='#1c2b3a',fg='#b7c7d7').pack()
        self.compass=tk.Canvas(left,width=160,height=155,bg='#1c2b3a',highlightthickness=0)
        self.compass.pack(pady=(0,4))
        self.fields={}
        groups=[
          ('ORIENTATION',[('Roll','roll_deg','°'),('Pitch','pitch_deg','°')]),
          ('ACCELERATION m/s²',[('X','ax',''),('Y','ay',''),('Z','az','')]),
          ('GYROSCOPE °/s',[('X','gx',''),('Y','gy',''),('Z','gz','')]),
          ('MAGNETOMETER µT',[('X','mx',''),('Y','my',''),('Z','mz','')]),
          ('QUATERNION w,x,y,z',[('W','qw',''),('X','qx',''),('Y','qy',''),('Z','qz','')]),
          ('BAROMETER',[('Pressure','pressure_hpa',' hPa'),('Temp','temperature_c',' °C'),('Height','relative_alt_m',' m')]),
          ('CALIBRATION 0–3',[('Sys','cal_sys',''),('Gyro','cal_gyro',''),('Accel','cal_accel',''),('Mag','cal_mag','')]),
        ]
        for title,items in groups:
            tk.Label(left,text=title,bg='#1c2b3a',fg='#64c8ff',font=('Segoe UI',9,'bold'),anchor='w').pack(fill='x',padx=15,pady=(8,2))
            line=tk.Frame(left,bg='#1c2b3a')
            line.pack(fill='x',padx=15)
            for label,key,unit in items:
                var=tk.StringVar(value=f'{label}: --')
                self.fields[key]=(var,label,unit)
                width=17 if len(items)<=2 else (13 if len(items)==3 else 10)
                tk.Label(line,textvariable=var,width=width,anchor='w',bg='#1c2b3a',fg='#e1ebf4',font=('Consolas',9)).pack(side='left')
        self.note=tk.StringVar(value='CSV includes raw vectors, quaternion, calibration and diagnostics')
        tk.Label(left,textvariable=self.note,bg='#1c2b3a',fg='#c8d2dc',wraplength=315,justify='left',font=('Segoe UI',9)).pack(anchor='w',padx=15,pady=(10,0))

        fig=Figure(figsize=(9,7),dpi=95,facecolor='#1c2b3a')
        self.axes=[fig.add_subplot(221),fig.add_subplot(222),fig.add_subplot(223),fig.add_subplot(224)]
        titles=['Heading (°)','Gyroscope magnitude (°/s)','Magnetic field magnitude (µT)','Relative barometric height (m)']
        self.lines=[]
        for ax,title in zip(self.axes,titles):
            ax.set_facecolor('#12202e')
            ax.tick_params(colors='#b8c8d8',labelsize=8)
            ax.spines[:].set_color('#586c7f')
            ax.set_title(title,color='#e9f3ff',fontsize=11)
            ax.grid(True,color='#415569',alpha=.45)
            ax.set_xlabel('Time (s)',color='#b8c8d8',fontsize=9)
            line,=ax.plot([],[],color='#65cbfa',lw=1.6)
            self.lines.append(line)
        fig.tight_layout(pad=2.6)
        self.fig=fig
        self.chart=FigureCanvasTkAgg(fig,master=right)
        self.chart.get_tk_widget().pack(fill='both',expand=True)
        self.draw_compass(0)

    def draw_compass(self,heading):
        c=self.compass;c.delete('all');cx=80;cy=78;r=56
        c.create_oval(cx-r,cy-r,cx+r,cy+r,outline='#8296aa',width=2)
        for txt,dx,dy in [('N',0,-r-12),('E',r+12,0),('S',0,r+12),('W',-r-12,0)]:
            c.create_text(cx+dx,cy+dy,text=txt,fill='#e1eaf4',font=('Segoe UI',9,'bold'))
        if not math.isfinite(heading):return
        a=math.radians(heading)
        c.create_line(cx,cy,cx+48*math.sin(a),cy-48*math.cos(a),fill='#ff8d77',width=4,arrow=tk.LAST)

    def connect(self):
        if self.ser is not None:return
        try:
            ser=serial.Serial(self.port.get().strip(),BAUD,timeout=.25)
            self.ser=ser
            self.stop_event.clear()
            self.thread=threading.Thread(target=self.worker,args=(ser,),daemon=True)
            self.thread.start()
            self.status.set(f'Connected {ser.port} | {BAUD} baud')
        except Exception as exc:
            messagebox.showerror('Connection error',str(exc))

    def disconnect(self):
        self.stop_event.set()
        self.stop_record()
        if self.thread and self.thread.is_alive(): self.thread.join(timeout=.7)
        if self.ser is not None:
            try:self.ser.close()
            except Exception:pass
        self.ser=None
        self.status.set('Disconnected')

    def start_record(self):
        if self.ser is None:
            messagebox.showinfo('Connect first','Connect the Arduino before recording.')
            return
        with self.record_lock:
            if self.file:return
            folder=os.path.dirname(os.path.abspath(__file__))
            self.file_path=os.path.join(folder,'HoneywellV5_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.csv')
            self.file=open(self.file_path,'w',newline='',encoding='utf-8')
            self.writer=csv.writer(self.file)
            self.writer.writerow(['pc_received_utc']+COLUMNS)
            self.file.flush()
        self.note.set('Recording → '+os.path.basename(self.file_path))

    def stop_record(self):
        with self.record_lock:
            if self.file:
                self.file.flush();self.file.close();self.file=None;self.writer=None
                self.note.set('Saved → '+str(self.file_path))

    def enqueue(self,kind,payload):
        try:self.q.put_nowait((kind,payload))
        except queue.Full:
            try:self.q.get_nowait()
            except queue.Empty:pass
            try:self.q.put_nowait((kind,payload))
            except queue.Full:pass

    def worker(self,ser):
        wrote=0
        while not self.stop_event.is_set():
            try:
                raw=ser.readline().decode('ascii',errors='replace').strip()
                if not raw:continue
                if not raw.startswith('DATA,'):
                    self.enqueue('info',raw)
                    continue
                values=raw.split(',')[1:]
                if values and values[-1]=='END':values.pop()
                if len(values)!=len(COLUMNS):
                    self.enqueue('bad','Bad column count: '+str(len(values)))
                    continue
                sample={}
                for key,value in zip(COLUMNS,values):
                    sample[key]=int(value) if key in INTEGERS else float(value)
                # Save valid-format raw data, INCLUDING high-motion spikes and suspicious values.
                with self.record_lock:
                    if self.writer:
                        self.writer.writerow([datetime.utcnow().isoformat(timespec='milliseconds')+'Z']+values)
                        wrote+=1
                        if wrote%20==0:self.file.flush()
                self.enqueue('data',sample)
            except (ValueError,OverflowError) as exc:
                self.enqueue('bad','Parse error: '+str(exc))
            except (serial.SerialException,OSError) as exc:
                self.enqueue('bad','Serial connection lost: '+str(exc))
                break
        self.enqueue('info','Reader stopped')

    def pump(self):
        recent=None
        for _ in range(300):
            try:kind,item=self.q.get_nowait()
            except queue.Empty:break
            if kind=='data':
                self.sample_count+=1
                if self.last_seq is not None and item['seq']>self.last_seq+1:
                    self.drop_seq += item['seq']-self.last_seq-1
                self.last_seq=item['seq']
                recent=item
                self.track(item)
            elif kind=='bad':
                self.rejected+=1
                self.note.set(str(item))
            elif kind=='info' and ('ERROR' in item or 'INFO' in item):
                self.note.set(str(item))
        if recent is not None:self.update_labels(recent)
        self.root.after(70,self.pump)

    def track(self,s):
        t=s['t_us']/1e6
        if self.last_t is not None and t < self.last_t: # Arduino reset / micros rollover
            self.plot_t.clear();self.plot_heading.clear();self.plot_gyro.clear();self.plot_mag.clear();self.plot_alt.clear()
        self.last_t=t
        self.plot_t.append(t)
        self.plot_heading.append(s['heading_deg'])
        self.plot_gyro.append(math.sqrt(sum(s[k]**2 for k in ('gx','gy','gz'))))
        self.plot_mag.append(math.sqrt(sum(s[k]**2 for k in ('mx','my','mz'))))
        self.plot_alt.append(s['relative_alt_m'])
        self.latest=s
        self.last_wall=time.monotonic()
        self.dirty=True

    def update_labels(self,s):
        heading=s['heading_deg']
        self.heading.config(text=f'{heading:.2f}°' if math.isfinite(heading) else '---')
        self.draw_compass(heading)
        for key,(var,label,units) in self.fields.items():
            value=s[key]
            var.set(f'{label}: {value:.2f}{units}' if math.isfinite(value) else f'{label}: --')
        warnings=[]
        if any(s[k]<3 for k in ('cal_sys','cal_gyro','cal_accel','cal_mag')):warnings.append('CALIBRATION INCOMPLETE')
        if not math.isfinite(s['reference_hpa']):warnings.append('BARO BASELINE NOT READY')
        if s['sys_error']!=0:warnings.append('BNO055 SYSTEM ERROR '+str(s['sys_error']))
        mag=math.sqrt(sum(s[k]**2 for k in ('mx','my','mz')))
        if mag<20 or mag>80:warnings.append('MAG FIELD OUT OF CHECK RANGE')
        acc=math.sqrt(sum(s[k]**2 for k in ('ax','ay','az')))
        if acc>25:warnings.append('HIGH DYNAMIC ACCELERATION')
        self.quality.set('Quality: '+(' | '.join(warnings) if warnings else 'No basic quality warnings (not an accuracy guarantee)'))
        rate='--'
        if len(self.plot_t)>1:
            dt=self.plot_t[-1]-self.plot_t[0]
            if dt>0:rate=f'{(len(self.plot_t)-1)/dt:.1f}'
        is_rec=self.file is not None
        self.info.set(f'Samples: {self.sample_count} | Rate: {rate} Hz | Skipped seq: {self.drop_seq} | Parse rejects: {self.rejected} | '+('RECORDING' if is_rec else 'Not recording'))

    def draw_plots(self):
        if self.dirty and len(self.plot_t)>1:
            data=[self.plot_heading,self.plot_gyro,self.plot_mag,self.plot_alt]
            xs=list(self.plot_t)
            for ax,line,ys in zip(self.axes,self.lines,data):
                line.set_data(xs,list(ys))
                ax.set_xlim(xs[0],xs[-1]+.01)
                finite=[v for v in ys if math.isfinite(v)]
                if finite:
                    lo,hi=min(finite),max(finite)
                    pad=max((hi-lo)*.15,.2 if ax is self.axes[3] else 1.0)
                    ax.set_ylim(lo-pad,hi+pad)
            self.chart.draw_idle()
            self.dirty=False
        if self.ser and self.last_wall and time.monotonic()-self.last_wall>3:
            self.quality.set('Quality: NO NEW DATA FOR OVER 3 SECONDS')
        self.root.after(300,self.draw_plots)

    def close(self):
        self.disconnect()
        self.root.destroy()

if __name__=='__main__':
    root=tk.Tk()
    Dashboard(root)
    root.mainloop()
