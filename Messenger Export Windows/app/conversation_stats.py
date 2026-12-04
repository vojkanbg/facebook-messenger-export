"""Offline statistics tab for the conversation window."""
import tkinter as tk
from tkinter import ttk
from datetime import date, timedelta
from languages import tr
from statistics_html import collect_stats, sender_table


class ConversationStats(ttk.Frame):
    def __init__(self, parent, rows):
        super().__init__(parent,padding=8)
        senders, days, self.bounds, missing, annual = collect_stats(rows, lambda row: True)
        self.days = {date.fromisoformat(key): value for key,value in days.items()}
        title = tr('Poruke po pošiljaocu','Messages by sender')
        ttk.Label(self,text=f'{title} ({sum(senders.values())})').pack(anchor='w')
        pane=ttk.Frame(self)
        pane.pack(fill='x')
        headers, values = sender_table(senders,annual,self.bounds,missing)
        columns = ['sender','count',*[f'year{i}' for i in range(len(headers)-2)]]
        table=ttk.Treeview(pane,columns=columns,show='headings',height=min(6,len(values)))
        for col,label in zip(columns,headers):
            table.heading(col,text=label,anchor='w')
            table.column(col,width=250 if col=='sender' else 85,stretch=False,anchor='w')
        horizontal=ttk.Scrollbar(pane,orient='horizontal',command=table.xview)
        vertical=ttk.Scrollbar(pane,command=table.yview)
        table.configure(xscrollcommand=horizontal.set,yscrollcommand=vertical.set)
        pane.columnconfigure(0,weight=1)
        table.grid(row=0,column=0,sticky='ew')
        vertical.grid(row=0,column=1,sticky='ns')
        horizontal.grid(row=1,column=0,sticky='ew')
        for row in values:table.insert('','end',values=row)
        if missing:
            ttk.Label(self,text=tr('Bez prepoznatog datuma','Unknown date')+f': {missing}').pack(anchor='w')
        if not self.bounds:
            return
        tools=ttk.Frame(self)
        tools.pack(fill='x',pady=6)
        ttk.Label(tools,text=tr('Razmenjene poruke kroz vreme','Messages over time')).pack(side='left')
        self.period=ttk.Combobox(tools,state='readonly',width=10,values=(tr('Nedeljno','Weekly'),tr('Dnevno','Daily'),tr('Mesečno','Monthly')))
        self.year=ttk.Combobox(tools,state='readonly',width=14,values=(tr('Cela istorija','Entire history'),*range(self.bounds[0].year,self.bounds[1].year+1)))
        for box in (self.period,self.year):
            box.current(0)
            box.pack(side='left',padx=4)
            box.bind('<<ComboboxSelected>>',self.draw)
        self.detail=ttk.Label(self)
        self.detail.pack(side='bottom',anchor='w')
        self.chart=tk.Canvas(self,height=140,background='white',highlightthickness=0)
        self.chart.pack(fill='both',expand=True)
        self.chart.bind('<Configure>',self.draw)
        self.chart.bind('<Motion>',self.hover)

    def draw(self,event=None):
        start,end=self.bounds
        if self.year.current()>0:
            y=int(self.year.get())
            start,end=max(start,date(y,1,1)),min(end,date(y,12,31))
        self.step=(7,1,0)[self.period.current()]
        self.start,self.end=start,end
        self.base=start-timedelta(days=start.weekday() if self.step==7 else 0)
        def index(d):
            if self.step==0:return (d.year-start.year)*12+d.month-start.month
            return (d-self.base).days//self.step
        self.bins=[0]*(index(end)+1)
        for d,n in self.days.items():
            if start<=d<=end:self.bins[index(d)]+=n
        c=self.chart
        c.delete('all')
        bottom=max(30,c.winfo_height()-24)
        self.width=max(1,c.winfo_width()-52)/len(self.bins)
        peak=max(1,max(self.bins))
        c.create_text(2,8,text=str(peak),anchor='nw')
        c.create_line(42,bottom,c.winfo_width()-8,bottom,fill='#8a959e')
        for i,n in enumerate(self.bins):
            if n:
                x=42+(i+.5)*self.width
                c.create_line(x,bottom,x,bottom-(bottom-14)*n/peak,width=max(1,self.width*.8),fill='#205e83')
        c.create_text(42,bottom+2,text=start.strftime('%d.%m.%Y'),anchor='nw')
        c.create_text(c.winfo_width()-8,bottom+2,text=end.strftime('%d.%m.%Y'),anchor='ne')
        self.detail.configure(text=tr('Ukupno u periodu','Total in range')+f': {sum(self.bins)}')

    def hover(self,event):
        if not hasattr(self,'bins'):return
        i=max(0,min(len(self.bins)-1,int((event.x-42)/self.width)))
        d=self.base+timedelta(days=i*self.step)
        label=max(self.start,d).strftime('%d.%m.%Y')
        if self.step==0:
            year,month=divmod(self.start.year*12+self.start.month-1+i,12)
            label=f'{month+1:02d}.{year}'
        if self.step==7:label+=' – '+min(self.end,d+timedelta(days=6)).strftime('%d.%m.%Y')
        self.detail.configure(text=f'{label} · {self.bins[i]}')
