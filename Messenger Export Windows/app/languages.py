"""Language choice and optional PayPal link."""
from greek import GREEK
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import webbrowser

PAYPAL = 'https://www.paypal.com/paypalme/VojkanCvijanovic'
language = 'sr'

def tr(serbian, english, greek=None):
    if language=="el":return greek if greek is not None else GREEK[english]
    return english if language == 'en' else serbian

def donation(parent):
    return ttk.Button(parent,text=tr('Doniraj','Donate'),width=8,
                      command=lambda:webbrowser.open(PAYPAL))

def flag(root,code):
    width,height=36,24
    image=tk.PhotoImage(master=root,width=width,height=height)
    pixels=[]
    for y in range(height):
        line=[]
        for x in range(width):
            if code=='sr':
                color=('#c6363c','#0c4076','#ffffff')[y//8]
            elif code=='el':
                blue,white='#0d5eaf','#ffffff'
                color=blue if (y*9//height)%2==0 else white
                if x<13 and y<13:color=white if 5<=x<8 or 5<=y<8 else blue
            else:
                color='#012169'
                distance=min(abs(y-(x+.5)*height/width),abs(y-(width-x-.5)*height/width))
                if distance<2.3:color='#ffffff'
                if distance<.9:color='#c8102e'
                if abs(x-17.5)<4 or abs(y-11.5)<4:color='#ffffff'
                if abs(x-17.5)<2.5 or abs(y-11.5)<2.5:color='#c8102e'
            line.append(color)
        pixels.append('{'+ ' '.join(line)+'}')
    image.put(' '.join(pixels))
    return image


def launch(root, app):
    global language
    settings=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'MessengerExport'/'language.txt'
    try:
        saved=settings.read_text().strip()
        language=saved if saved in ('sr','en','el') else 'sr'
    except OSError:
        pass
    root.title('Messenger Export — Jezik / Language / Γλώσσα')
    root.geometry('620x160')
    root.minsize(620,160)
    frame=ttk.Frame(root,padding=12)
    frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Jezik / Language / Γλώσσα',font=('Segoe UI',14,'bold')).pack(anchor='w',pady=(0,6))
    def begin(code):
        global language
        language=code
        try:
            settings.parent.mkdir(parents=True,exist_ok=True)
            settings.write_text(language)
        except OSError:
            pass
        frame.destroy()
        root.unbind('<Return>')
        app(root)
    for code,label in [('sr','Srpski'),('en','English'),('el','Ελληνικά')]:
        icon=flag(root,code)
        button=ttk.Button(frame,text=label,image=icon,compound='left',padding=(14,12),command=lambda value=code:begin(value))
        button.flag=icon
        button.pack(side='left',fill='x',expand=True,padx=4)
        if code==language:button.focus_set()
    root.bind('<Return>',lambda event:event.widget.invoke() if isinstance(event.widget,ttk.Button) else begin(language))
