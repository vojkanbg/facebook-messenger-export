import re
from collections import Counter
from urllib.parse import urlsplit
from tkinter import ttk
from languages import tr

URL = re.compile(r"""https?://[^\s<>"'“”]+""", re.I)


def shared_links(rows):
    hits = []
    totals = Counter()
    for row in rows:
        for match in URL.finditer(row[4]):
            url = match.group().rstrip('.,;:!?…')
            for left, right in (('(', ')'), ('[', ']')):
                while url.endswith(right) and url.count(right) > url.count(left):
                    url = url[:-1]
            try:
                domain = urlsplit(url).hostname
            except ValueError:
                continue
            if domain:
                hits.append((domain, row[0]+' '+row[1], row[2], url))
                totals[url] += 1
    return [(domain, date, sender, totals[url], url) for domain,date,sender,url in hits]


class LinksTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent,padding=8)
        self.tree = ttk.Treeview(self, columns=('domain','date','sender','count','url'), show='headings')
        labels = (tr('Domen','Domain','Τομέας'), tr('Datum','Date'), tr('Pošiljalac','Sender'),
                  tr('Pojavljivanja','Occurrences','Εμφανίσεις'), 'URL')
        for col,label,width in zip(self.tree['columns'],labels,(160,155,160,100,460)):
            self.tree.heading(col,text=label)
            self.tree.column(col,width=width,stretch=col=='url')
        self.tree.grid(row=0,column=0,sticky='nsew')
        self.rowconfigure(0,weight=1)
        self.columnconfigure(0,weight=1)
        for orient in ('vertical','horizontal'):
            vertical = orient == 'vertical'
            scroll = ttk.Scrollbar(self,orient=orient,command=self.tree.yview if vertical else self.tree.xview)
            scroll.grid(row=0 if vertical else 1,column=1 if vertical else 0,sticky='ns' if vertical else 'ew')
            self.tree.configure(**{'yscrollcommand' if vertical else 'xscrollcommand':scroll.set})
        ttk.Button(self,text=tr('Kopiraj URL','Copy URL','Αντιγραφή URL'),command=self.copy).grid(row=2,column=0,sticky='w')
        self.tree.bind('<Control-c>',self.copy)

    def refresh(self,rows):
        self.tree.delete(*self.tree.get_children())
        for hit in shared_links(rows):
            self.tree.insert('','end',values=hit)

    def copy(self,event=None):
        selected = self.tree.selection()
        if selected:
            self.clipboard_clear()
            self.clipboard_append('\n'.join(self.tree.set(i,'url') for i in selected))
