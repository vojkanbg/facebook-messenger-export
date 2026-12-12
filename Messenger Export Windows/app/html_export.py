"""Self-contained, offline HTML conversation export."""
from languages import tr, donation, PAYPAL
import tkinter as tk
import os
import re
import tempfile
from html import escape
from pathlib import Path
from tkinter import BooleanVar, Toplevel, ttk

from normalize import message_kind
from statistics_html import summary, message_timestamp


def export_button(parent, command):
    return tk.Button(parent,text=tr('Izvezi u HTML (preporučeno)','Export to HTML (recommended)'),
                     command=command,bg='#20394a',fg='white',activebackground='#304e63',
                     activeforeground='white',padx=8,pady=4,relief='flat')


def options(parent, counts=None):
    dialog = Toplevel(parent)
    dialog.title(tr('HTML izvoz','HTML export'))
    dialog.transient(parent)
    frame = ttk.Frame(dialog, padding=14)
    frame.pack()
    ttk.Label(frame,text=tr('Izvoz sadrži tekst poruka. Slike i fajlovi nisu uključeni.','Exports contain message text only. Images and files are not included.')).pack(anchor="w",pady=4)
    photo = BooleanVar(dialog, value=True)
    empty = BooleanVar(dialog, value=False)
    photo_box = ttk.Checkbutton(frame, text=tr('Uključi oznake Photo message','Include Photo message placeholders'), variable=photo)
    empty_box = ttk.Checkbutton(frame, text=tr('Uključi prazne poruke','Include empty messages'), variable=empty)
    shown = BooleanVar(dialog, value=counts is not None)
    def update_scope():
        for box in (photo_box, empty_box):
            box.state(['disabled' if shown.get() else '!disabled'])
    if counts is not None:
        for label, size, value in ((tr('Trenutno prikazane poruke','Currently shown messages','Ορατά μηνύματα'),counts[0],True),
                                   (tr('Ceo razgovor','Entire conversation','Ολόκληρη συνομιλία'),counts[1],False)):
            ttk.Radiobutton(frame,text=f'{label} ({size})',variable=shown,value=value,command=update_scope).pack(anchor='w')
    photo_box.pack(anchor='w')
    empty_box.pack(anchor='w')
    update_scope()
    result = []
    def accept():
        if counts is None:
            result.append((photo.get(), empty.get()))
        elif shown.get():
            result.append((True, True, True))
        else:
            result.append((False, photo.get(), empty.get()))
        dialog.destroy()
    buttons = ttk.Frame(frame)
    buttons.pack(anchor="e")
    ttk.Button(buttons, text=tr('Odustani','Cancel'), command=dialog.destroy).pack(side="left")
    ttk.Button(buttons, text=tr('Nastavi','Continue'), command=accept).pack(side="left")
    dialog.grab_set()
    parent.wait_window(dialog)
    return result[0] if result else None


def file_title(title):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(title)).strip(' .')[:90] or tr('Razgovor','Conversation')


def write_html(path, title, rows, photo, empty):
    path = Path(path)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            out.write(f'<!doctype html><html lang="{tr("sr-Latn","en")}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>')
            out.write(escape(title) + """</title><style>
body{margin:12px;color:#202732;font:13px/1.35 "Segoe UI",sans-serif}
h1{margin:0 0 8px;font-size:18px}
table{width:100%;border-spacing:0}
th,td{padding:3px 7px;text-align:left;vertical-align:top;border-bottom:1px solid #dde2e8}
th{position:sticky;top:0;background:#edf1f5;color:#293545}
td:nth-child(1),td:nth-child(2),td:nth-child(4){white-space:nowrap;font-variant-numeric:tabular-nums}
#messages td:last-child{width:65%;min-width:15em}
tr:nth-child(even){background:#f8fafb}
p{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}
.year-scroll{overflow-x:auto}.annual{width:auto}.annual td,.annual th{white-space:nowrap}.annual tbody tr:last-child{font-weight:bold}.annual tbody th{position:static;background:inherit}
section{margin:10px 0;max-width:1050px}h2{font-size:15px;margin:10px 0 4px}ul{padding-left:20px;margin:4px 0}label{margin-right:12px}svg text{font:12px system-ui;fill:#455568}
.donate{float:right;text-decoration:none;font-size:12px;border:1px solid #c9cdd2;color:#455568;padding:3px 9px;border-radius:4px}
</style><body>""" + f'<a class="donate" href="{PAYPAL}" target="_blank" rel="noopener noreferrer">{tr("Doniraj","Donate")}</a><h1>'  + escape(title) + '</h1>')
            def included(row):
                body=str(row[4]).strip().casefold()
                blank=message_kind(body)=='empty' or body=='empty message'
                return (empty or not blank) and (photo or body.rstrip('.!')!='photo message')
            out.write(summary(rows,included))
            out.write(f'<h2>{tr("Poruke","Messages")}</h2><p>{tr("Izvoz sadrži tekst poruka. Slike i fajlovi nisu uključeni.","Exports contain message text only. Images and files are not included.")}</p><label>{tr("Redosled","Order")} <select id="order"><option>{tr("Najstarije prvo","Oldest first")}</option><option>{tr("Najnovije prvo","Newest first")}</option></select></label><table id="messages"><thead><tr>')
            for label in (tr('Datum','Date'),tr('Vreme','Time'),tr('Pošiljalac','Sender'),tr('Telefon','Phone'),tr('Poruka','Message')):
                out.write('<th scope="col">'+label+'</th>')
            out.write('</tr></thead><tbody>')
            for row in sorted(rows,key=message_timestamp):
                body = str(row[4])
                blank = message_kind(body)=='empty' or body.strip().casefold()=='empty message'
                placeholder = body.strip().rstrip('.!').casefold()=='photo message'
                if not included(row):
                    continue
                out.write('<tr data-time="'+message_timestamp(row)+'">'+''.join('<td>'+escape(str(v or ''))+'</td>' for v in row[:4])+'<td>')
                if blank and empty:
                    out.write('<p><i>'+tr('Prazna poruka','Empty message')+'</i></p>')
                elif not blank and (not placeholder or photo):
                    out.write('<p>'+escape(body)+'</p>')
                out.write('</td></tr>')
            out.write("""</tbody></table><script>
const order=document.querySelector('#order'), body=document.querySelector('#messages tbody');
const original=Array.from(body.rows);
order.onchange=()=>{
 const rows=original.slice();
 if(order.selectedIndex===1)rows.sort((a,b)=>b.dataset.time.localeCompare(a.dataset.time));
 const fragment=document.createDocumentFragment();
 for(const row of rows)fragment.appendChild(row);
 body.appendChild(fragment);
};
</script></body></html>""")
        os.replace(temp,path)
    finally:
        if temp:temp.unlink(missing_ok=True)
