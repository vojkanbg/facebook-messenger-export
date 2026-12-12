"""Search one imported archive and open matching messages in context."""
import queue
import threading
import tkinter as tk
from tkinter import ttk

from languages import tr
from messenger_import import conversation_rows
from viewer import ConversationViewer


class ArchiveSearch:
    page_size = 100

    def __init__(self, parent, path, chats, aliases=None):
        self.aliases = aliases
        self.path = path
        self.chats = chats
        self.results = []
        self.offset = 0
        self.win = tk.Toplevel(parent)
        self.win.title(tr('Pretraga svih razgovora', 'Search all conversations', 'Αναζήτηση σε όλες τις συνομιλίες'))
        self.win.geometry('900x490')
        box = ttk.Frame(self.win, padding=12)
        box.pack(fill='both', expand=True)
        bar = ttk.Frame(box)
        bar.pack(fill='x')
        self.term = tk.StringVar(master=self.win)
        field = ttk.Entry(bar, textvariable=self.term)
        field.pack(side='left', fill='x', expand=True)
        self.button = ttk.Button(bar, text=tr('Traži', 'Search', 'Αναζήτηση'), command=self.search)
        self.button.pack(side='left', padx=6)
        field.bind('<Return>', lambda e: self.search())
        field.focus_set()
        self.tree = ttk.Treeview(box, columns=('chat','date','sender','text'), show='headings', selectmode='browse')
        for key, label, width in zip(self.tree['columns'], (tr('Razgovor','Conversation'),tr('Datum','Date'),tr('Pošiljalac','Sender'),tr('Poruka','Message')), (180,150,140,380)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width)
        scroll = ttk.Scrollbar(box, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        footer = ttk.Frame(box)
        footer.pack(side='bottom', fill='x')
        self.status = ttk.Label(footer)
        self.status.pack(side='left')
        self.next = ttk.Button(footer, text='▶', command=lambda: self.page(self.offset+self.page_size))
        self.prev = ttk.Button(footer, text='◀', command=lambda: self.page(self.offset-self.page_size))
        for button in (self.next, self.prev):
            button.pack(side='right')
        ttk.Button(footer, text=tr('Otvori razgovor','Open conversation'), command=self.open).pack(side='right')
        scroll.pack(side='right', fill='y')
        self.tree.pack(fill='both', expand=True)
        self.tree.bind('<Double-1>', lambda e: self.open() if self.tree.identify_row(e.y) else None)
        self.tree.bind('<Return>', lambda e: self.open())
        self.cancel = threading.Event()
        self.win.bind('<Destroy>', lambda e: self.cancel.set() if e.widget == self.win else None)
        self.page(0)

    def search(self):
        term = self.term.get().strip().casefold()
        if not term or self.button.instate(['disabled']):
            return
        self.results = []
        self.page(0)
        self.status.configure(text=tr('Pretražujem…','Searching…','Αναζήτηση…'))
        self.button.state(['disabled'])
        reply = queue.Queue()

        def worker():
            try:
                hits = []
                for chat,(title, rows) in zip(self.chats,conversation_rows(self.path,self.chats)):
                    if self.cancel.is_set():
                        return
                    for index, row in enumerate(rows):
                        if term in row[4].casefold():
                            hits.append((title, rows, index, chat[0]))
                reply.put((hits, None))
            except Exception as exc:
                reply.put(([], str(exc)))

        def poll():
            try:
                self.results, error = reply.get_nowait()
            except queue.Empty:
                self.win.after(80, poll)
                return
            self.button.state(['!disabled'])
            self.page(0)
            if error:
                self.status.configure(text=error)
        threading.Thread(target=worker, daemon=True).start()
        self.win.after(80, poll)

    def page(self, offset):
        self.offset = offset
        self.tree.delete(*self.tree.get_children())
        end = min(offset+self.page_size, len(self.results))
        for i in range(offset,end):
            title, rows, index, key = self.results[i]
            date, time, sender, _, body = rows[index][:5]
            self.tree.insert('', 'end', iid=str(i), values=(title, date+' '+time, sender, ' '.join(body[:400].splitlines())))
        self.status.configure(text=f'{offset+1 if end else 0}–{end} / {len(self.results)}')
        self.prev.state(['disabled' if offset == 0 else '!disabled'])
        self.next.state(['disabled' if end == len(self.results) else '!disabled'])

    def open(self):
        selection = self.tree.selection()
        if selection:
            title, rows, index, key = self.results[int(selection[0])]
            view = ConversationViewer(self.win, title, rows, source=self.path,key=key,aliases=self.aliases)
            if not view.tree.exists(str(index)):
                view.hide_empty.set(False)
                view.refresh()
            view.tree.selection_set(str(index))
            view.tree.focus(str(index))
            view.tree.see(str(index))
            view.show_detail()
