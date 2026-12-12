"""Local bookmark identifiers and pseudonymized export copies."""
import hashlib
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from tkinter import ttk, BooleanVar, messagebox

from languages import tr


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


class Bookmarks:
    def __init__(self, source, key, rows):
        self.thread = digest((os.path.normcase(str(Path(source).resolve())), key))
        self.path = Path(os.environ.get('LOCALAPPDATA', Path.home()))/'MessengerExport'/'bookmarks.sqlite'
        self.ids = []
        occurrences = Counter()
        for row in rows:
            token = digest((row[0], row[1], row[2], row[5]))
            occurrences[token] += 1
            self.ids.append(f'{token}:{occurrences[token]}')

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.execute('CREATE TABLE IF NOT EXISTS stars (thread TEXT, message TEXT, PRIMARY KEY(thread,message))')
        return db

    def selected(self):
        if not self.path.exists():
            return set()
        with closing(self.connect()) as db:
            return {r[0] for r in db.execute('SELECT message FROM stars WHERE thread=?',(self.thread,))}

    def toggle(self, index):
        with closing(self.connect()) as db, db:
            pair = (self.thread, self.ids[index])
            removed = db.execute('DELETE FROM stars WHERE thread=? AND message=?',pair).rowcount
            if not removed:
                db.execute('INSERT INTO stars VALUES (?,?)',pair)


def alias_map(names):
    prefix = tr('Osoba','Person','Άτομο')
    mapping = {}
    for i,name in enumerate(sorted(set(names)-{''})):
        letters = ''
        number = i+1
        while number:
            number, digit = divmod(number-1,26)
            letters = chr(65+digit)+letters
        mapping[name] = prefix+' '+letters
    return mapping


def export_row(row, aliases):
    if aliases is None:
        return row
    return (*row[:2], aliases[row[2]] if row[2] else '', '', *row[4:])


def export_title(title, aliases):
    return title if aliases is None else tr('Razgovor','Conversation')


def alias_control(parent):
    value = BooleanVar(parent,False)
    ttk.Checkbutton(parent,text=tr('Izvoz sa pseudonimima','Export with pseudonyms','Εξαγωγή με ψευδώνυμα'),variable=value).pack(side='left')
    return value


def preview(parent,rows,aliases):
    if aliases is None:
        return True
    note = tr('Primer izvoza. Proveri imena i druge lične podatke u tekstu poruka.',
              'Export sample. Check message text for names and other personal details.',
              'Δείγμα εξαγωγής. Έλεγξε το κείμενο για ονόματα και προσωπικά δεδομένα.')
    lines = [note,'']
    for row in rows[:3]:
        masked = export_row(row,aliases)
        lines.append(f'{masked[2]} · {masked[4][:180]}')
    return messagebox.askokcancel(tr('Pregled izvoza','Export preview','Προεπισκόπηση εξαγωγής'),'\n'.join(lines), parent=parent)
