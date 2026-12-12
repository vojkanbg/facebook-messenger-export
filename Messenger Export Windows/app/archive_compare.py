"""Compare message inventories without modifying either archive."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog

from languages import tr
from messenger_import import documents, message_document, thread_key, readable, local_time


@dataclass(frozen=True)
class Record:
    identity: str
    stamp: str
    sender: str
    text: str
    extra: str

    @property
    def signature(self):
        if self.identity:
            return ('id', self.identity)
        return ('content', self.stamp, self.sender, self.text, self.extra)


def inventory(path):
    threads = {}
    with documents(path) as entries:
        for name, _, read in entries:
            doc, reason = message_document(read)
            if reason == 'invalid_json':
                raise ValueError(tr('Nečitljiv JSON','Unreadable JSON','Μη αναγνώσιμο JSON')+' — '+name)
            if reason:
                continue
            location = PurePosixPath(thread_key(name))
            native_id = doc.get('thread_id') or doc.get('threadId')
            key = ('id',str(native_id)) if native_id else ('path',str(location))
            title = doc.get('title') or doc.get('threadName') or doc.get('conversationName') or location.stem
            title = readable(title, any(isinstance(m,dict) and 'sender_name' in m for m in doc['messages']))
            _, records = threads.setdefault(key,(title,[]))
            for m in doc['messages']:
                if not isinstance(m,dict):
                    raise ValueError(tr('Neispravan zapis','Invalid message record','Μη έγκυρη εγγραφή')+' — '+name)
                legacy = 'sender_name' in m
                when = local_time(m)
                extra = {k:m[k] for k in ('type','media','attachments','photos','files','share','sticker','videos','audio_files','gifs') if m.get(k)}
                records.append(Record(str(m.get('message_id') or m.get('messageId') or ''),
                    when.isoformat() if when else '', readable(m.get('sender_name') or m.get('senderName'),legacy),
                    readable(m.get('content',m.get('text')),legacy), json.dumps(extra,sort_keys=True)))
    if not threads:
        raise ValueError(tr('Nema Messenger razgovora u JSON formatu.', 'No Messenger JSON conversations found.', 'Δεν βρέθηκαν συνομιλίες Messenger JSON.'))
    return threads


def differences(old, new):
    remaining = Counter(row.signature for row in old)
    unmatched = []
    for row in new:
        if remaining[row.signature]:
            remaining[row.signature] -= 1
        else:
            unmatched.append(row)
    # Residual messages at the same time may be edits or changes in metadata.
    collisions = {(r.stamp,r.sender) for r in old if remaining[r.signature]}
    before = {r.signature for r in old}
    for row in unmatched:
        weak = not row.identity and (not row.stamp or not row.sender or
               (row.signature not in before and (row.stamp,row.sender) in collisions))
        yield ('review' if weak else 'message'),row


def compare(old_path,new_path):
    old, new = inventory(old_path), inventory(new_path)
    events = []
    unmatched_titles = defaultdict(list)
    unmatched_records = defaultdict(set)
    for key,(title,records) in old.items():
        if key not in new:
            unmatched_titles[title.casefold()].append(key)
            for row in records:
                if row.identity or (row.stamp and row.sender and row.text):
                    unmatched_records[row.signature].add(key[0])
    for key,(title,rows) in new.items():
        if key in old:
            events.extend((kind,title,row) for kind,row in differences(old[key][1],rows))
        elif (any(key[0]!='id' or candidate[0]!='id' for candidate in unmatched_titles[title.casefold()])
              or any(any(key[0]!='id' or kind!='id' for kind in unmatched_records.get(r.signature,())) for r in rows)):
            events.append(('thread_review',title,None))
            events.extend(('review',title,row) for row in rows)
        else:
            events.append(('thread',title,None))
            events.extend(('message',title,row) for row in rows)
    return events


class Comparison:
    def __init__(self,parent,old,new):
        self.win=tk.Toplevel(parent)
        self.win.title(tr('Poređenje arhiva','Archive comparison','Σύγκριση αρχείων'))
        self.win.geometry('950x560')
        self.events=[]
        self.offset=0
        box=ttk.Frame(self.win,padding=10)
        box.pack(fill='both',expand=True)
        for label,path in ((tr('Starija','Older','Παλαιότερο'),old),(tr('Novija','Newer','Νεότερο'),new)):
            ttk.Label(box,text=f'{label}: {path}',wraplength=850).pack(anchor='w')
        self.labels={'thread':tr('Nov razgovor','New conversation','Νέα συνομιλία'),
                     'message':tr('Nova poruka','New message','Νέο μήνυμα'),
                     'review':tr('Poruka za proveru','Message to review','Μήνυμα για έλεγχο'),
                     'thread_review':tr('Razgovor za proveru','Conversation to review','Συνομιλία για έλεγχο')}
        self.status=ttk.Label(box,text=tr('Upoređujem…','Comparing…','Σύγκριση…'))
        self.status.pack(anchor='w',pady=6)
        footer=ttk.Frame(box)
        footer.pack(side='bottom',fill='x')
        self.page_label=ttk.Label(footer)
        self.page_label.pack(side='left')
        self.detail=tk.Text(box,height=4,wrap='word',state='disabled')
        self.detail.pack(side='bottom',fill='x')
        self.buttons=[]
        for label,direction in [('◀',-1),('▶',1)]:
            b=ttk.Button(footer,text=label,command=lambda d=direction:self.page(self.offset+100*d),state='disabled')
            b.pack(side='left')
            self.buttons.append(b)
        self.tree=ttk.Treeview(box,columns=('status','thread','time','sender','body'),show='headings',selectmode='browse')
        for col,label,width in zip(self.tree['columns'],(tr('Status','Status','Κατάσταση'),tr('Razgovor','Conversation'),tr('Vreme','Time'),tr('Pošiljalac','Sender'),tr('Poruka','Message')),(145,170,170,120,270)):
            self.tree.heading(col,text=label)
            self.tree.column(col,width=width)
        bar=ttk.Scrollbar(box,command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side='right',fill='y')
        self.tree.pack(fill='both',expand=True)
        self.tree.bind('<<TreeviewSelect>>',self.show_detail)
        reply=queue.Queue()
        def worker():
            try: reply.put((compare(old,new),None))
            except Exception as exc: reply.put(([],str(exc)))
        def poll():
            try: self.events,error=reply.get_nowait()
            except queue.Empty:
                self.win.after(80,poll)
                return
            if error:
                self.status.configure(text=error)
                return
            counts=Counter(kind for kind,_,_ in self.events)
            self.status.configure(text='   •   '.join(f'{label}: {counts[key]}' for key,label in self.labels.items()))
            self.page(0)
        threading.Thread(target=worker,daemon=True).start()
        self.win.after(50,poll)

    def page(self,offset):
        self.offset=offset
        self.tree.delete(*self.tree.get_children())
        end=min(offset+100,len(self.events))
        for i in range(offset,end):
            kind,title,row=self.events[i]
            self.tree.insert('','end',iid=str(i),values=(self.labels[kind],title,row.stamp if row else '',row.sender if row else '',row.text[:240] if row else ''))
        self.page_label.configure(text=f'{offset+1 if end else 0}–{end} / {len(self.events)}')
        self.buttons[0].state(['disabled' if offset==0 else '!disabled'])
        self.buttons[1].state(['disabled' if end==len(self.events) else '!disabled'])
        self.show_detail()

    def show_detail(self,event=None):
        selection=self.tree.selection()
        row=self.events[int(selection[0])][2] if selection else None
        self.detail.configure(state='normal')
        self.detail.delete('1.0','end')
        if row:
            self.detail.insert('1.0',row.text)
        self.detail.configure(state='disabled')


def choose_archives(parent):
    paths=[]
    for title in (tr('Izaberi stariji izvoz','Choose older export','Επιλογή παλαιότερης εξαγωγής'),
                  tr('Izaberi noviji izvoz','Choose newer export','Επιλογή νεότερης εξαγωγής')):
        path=filedialog.askopenfilename(parent=parent,title=title,filetypes=[('Messenger','*.zip *.json')],
                                        initialdir=str(Path(paths[0]).parent if paths else Path.home()/'Downloads'))
        if not path:
            return
        paths.append(path)
    Comparison(parent,*paths)
