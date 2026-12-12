from languages import tr, donation
import os
import queue, csv, json, re, threading, zipfile
from pathlib import Path, PurePosixPath
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from messenger_import import list_zip, load_conversation
from viewer import ConversationViewer, column_headers
from messenger_import import conversation_rows
from normalize import csv_bytes
from xlsx_export import write_xlsx
from tempfile import TemporaryDirectory
from uuid import uuid4
from personalization import alias_control, alias_map, export_row, export_title, preview
import html_export
from archive_search import ArchiveSearch
from archive_compare import choose_archives

def write_batch(source,chats,folder,fmt,headers,aliases=None):
    destination = Path(folder)
    with TemporaryDirectory(dir=destination.parent) as staging:
        files = Path(staging)/'files'
        files.mkdir()
        for number,(title,rows) in enumerate(conversation_rows(source,chats),1):
            path = files/f'{number:04d} - {html_export.file_title(export_title(title,aliases))}.{fmt}'
            values = (export_row(row,aliases)[:5] for row in rows)
            if fmt == 'xlsx':
                write_xlsx(path,headers,values)
            else:
                path.write_bytes(csv_bytes(headers,values,phone_cols=(3,),multiline=True))
        files.rename(destination)


class App:
    def __init__(self,root):
        self.root=root; self.source=None; self.chats=[]; self.shown=[]; self.selected=set(); self.busy=False; self.sort_column='name'; self.sort_reverse=False
        root.title('Messenger Export'); root.geometry('920x810'); root.minsize(760,520)
        style=ttk.Style(root); style.configure('Title.TLabel',font=('Segoe UI',19,'bold')); style.configure('Note.TLabel',foreground='#555555'); style.configure('TButton',padding=7)
        frame=ttk.Frame(root,padding=18); frame.pack(fill='both',expand=True); self.frame=frame
        top=ttk.Frame(frame); top.pack(fill='x'); donation(top).pack(side='right')
        ttk.Button(top,text=tr('Moji podaci','My data','Τα δεδομένα μου'),command=self.my_data).pack(side='right',padx=5)
        ttk.Label(top,text='Messenger Export',style='Title.TLabel').pack(anchor='w'); ttk.Label(frame,text=tr('Izvoz sadrži tekst poruka. Slike i fajlovi nisu uključeni.','Exports contain message text only. Images and files are not included.'),style='Note.TLabel').pack(anchor='w',pady=(2,12))
        guide=ttk.LabelFrame(frame,text=tr('Kako do ZIP arhive','How to get your ZIP archive'),padding=8)
        guide.pack(fill='x',pady=(0,6))
        steps = (
            tr('Otvori Facebook aplikaciju za Windows ili facebook.com i klikni na ikonu Messenger.', 'Open Facebook for Windows or facebook.com and click the Messenger icon.', 'Άνοιξε το Facebook για Windows ή το facebook.com και πάτησε το εικονίδιο Messenger.'),
            tr('Klikni na ⋯ pored naslova Chats, iznad spiska razgovora.', 'Click ⋯ next to the Chats heading above the conversation list.', 'Πάτησε ⋯ δίπλα στον τίτλο Chats, πάνω από τη λίστα συνομιλιών.'),
            tr('Izaberi Privacy & safety → End-to-end encrypted chats → Message storage.', 'Choose Privacy & safety → End-to-end encrypted chats → Message storage.', 'Επίλεξε Privacy & safety → End-to-end encrypted chats → Message storage.'),
            tr('Klikni na Download secure storage data ili Download message storage data.', 'Click Download secure storage data or Download message storage data.', 'Πάτησε Download secure storage data ή Download message storage data.'),
            tr('Ako Facebook zatraži PIN, unesi ga tamo. Sačekaj da se ZIP preuzme.', 'If Facebook asks for your PIN, enter it there. Wait for the ZIP download to finish.', 'Αν το Facebook ζητήσει PIN, πληκτρολόγησέ το εκεί. Περίμενε να ολοκληρωθεί η λήψη του ZIP.'),
            tr('Klikni na dugme ispod i izaberi preuzeti ZIP. Možeš ga otvoriti bez raspakivanja.', 'Click the button below and select the downloaded ZIP. You can open it directly.', 'Πάτησε το κουμπί παρακάτω και επίλεξε το ZIP που κατέβασες. Ανοίγει χωρίς αποσυμπίεση.'),
        )
        for number, step in enumerate(steps, 1):
            ttk.Label(guide, text=f"{number}. {step}", wraplength=680, justify="left").pack(anchor="w", pady=1)
        imports = ttk.Frame(guide)
        imports.pack(anchor='w',pady=(5,0))
        ttk.Button(imports,text=tr('Otvori svoj ZIP ili JSON…','Open your ZIP or JSON…','Άνοιξε το ZIP ή JSON σου…'),command=self.pick_zip).pack(side='left')
        ttk.Button(imports,text=tr('Isprobaj aplikaciju sa demo podacima','Try the app with demo data','Δοκίμασε την εφαρμογή με δοκιμαστικά δεδομένα'),command=self.open_demo).pack(side='left',padx=6)
        ttk.Label(guide,text=tr('Poruke se obrađuju na ovom računaru.','Messages are processed on this computer.','Η επεξεργασία γίνεται σε αυτόν τον υπολογιστή.'),style='Note.TLabel').pack(anchor='w')
        self.status=tk.StringVar(); ttk.Label(frame,textvariable=self.status,wraplength=730,justify='left').pack(fill='x',pady=(0,10))
        ttk.Label(frame,text=tr('Razgovori — dvoklik za pregled, Ctrl/Shift za izbor više razgovora','Conversations — double-click to open, Ctrl/Shift to select multiple')).pack(anchor='w')
        actions = ttk.Frame(frame)
        actions.pack(fill="x")
        self.aliases = {}
        share = ttk.Frame(frame)
        share.pack(fill="x")
        self.pseudonyms = alias_control(share)
        ttk.Button(share,text=tr("Uporedi dve arhive…","Compare two archives…","Σύγκριση δύο αρχείων…"),command=lambda:choose_archives(root)).pack(side="right")
        self.global_search = ttk.Button(actions, text=tr('Pretraži poruke u svim razgovorima…','Search messages in all conversations…','Αναζήτηση μηνυμάτων σε όλες τις συνομιλίες…'), command=lambda: ArchiveSearch(self.root,self.source,self.chats,self.aliases))
        self.global_search.pack(side='left')
        self.report_text = ''
        self.report_button = ttk.Button(actions,text=tr('Izveštaj o uvozu','Import report','Αναφορά εισαγωγής'),command=self.show_report)
        self.report_button.pack(side='left',padx=4)
        self.batch_buttons = []
        for fmt in ('csv','xlsx'):
            button = ttk.Button(actions,text=tr('Izvezi','Export','Εξαγωγή')+' '+fmt.upper()+'…',command=lambda fmt=fmt:self.save_batch(fmt))
            button.pack(side='right',padx=2)
            self.batch_buttons.append(button)
        self.filter=tk.StringVar(); self.filter.trace_add('write',lambda *_:self.redraw()); ttk.Entry(frame,textvariable=self.filter).pack(fill='x',pady=4)
        pane=ttk.Frame(frame); pane.pack(fill='both',expand=True)
        style.configure('Treeview',font=('Segoe UI',10),rowheight=25)
        self.list=ttk.Treeview(pane,columns=('name','phone','size'),show='headings',selectmode='extended')
        self.list.column('name',width=300,minwidth=150,stretch=True)
        self.list.column('phone',width=285,minwidth=130,stretch=True)
        self.list.column('size',width=115,minwidth=95,stretch=False,anchor='e')
        self.list.grid(row=0,column=0,sticky='nsew')
        scroll=ttk.Scrollbar(pane,orient='vertical',command=self.list.yview); scroll.grid(row=0,column=1,sticky='ns')
        hscroll=ttk.Scrollbar(pane,orient='horizontal',command=self.list.xview); hscroll.grid(row=1,column=0,sticky='ew')
        self.list.configure(yscrollcommand=scroll.set,xscrollcommand=hscroll.set)
        pane.grid_rowconfigure(0,weight=1); pane.grid_columnconfigure(0,weight=1)
        self.list.bind('<<TreeviewSelect>>',self.on_select)
        self.list.bind('<Double-1>',self.open_double)
        self.list.bind('<Return>',self.open_focused)
        self.list.bind('<Control-a>',lambda e:(self.all(),'break')[1])
        self.list.bind('<Control-A>',lambda e:(self.all(),'break')[1])
        self.refresh_headings()
        row=ttk.Frame(frame); row.pack(fill='x',pady=6); self.open_button=ttk.Button(row,text=tr('Otvori razgovor','Open conversation'),command=self.open_focused); self.open_button.pack(side='left',padx=(0,6)); ttk.Button(row,text=tr('Izaberi sve','Select all'),command=self.all).pack(side='left'); ttk.Button(row,text=tr('Poništi izbor','Clear selection'),command=self.none).pack(side='left',padx=5); self.html=html_export.export_button(row,self.save_html); self.html.pack(side='left'); self.count=tk.StringVar(); ttk.Label(row,textvariable=self.count).pack(side='right')
        self.status.set(tr('Otvorite ZIP sa razgovorima.','Open a conversation ZIP.')); self.update_buttons()
    def open_demo(self):
        path = Path(__file__).with_name('demo.json')
        rows, _ = load_conversation(path,path.name)
        ConversationViewer(self.root,'Izlet na Frušku goru',rows,
            tr('Demo razgovor · Izmišljene poruke','Demo conversation · Fictional messages','Δοκιμαστική συνομιλία · Φανταστικά μηνύματα'),
            source=path,key=path.name)

    def my_data(self):
        dialog = tk.Toplevel(self.root)
        dialog.title(tr('Moji podaci','My data','Τα δεδομένα μου'))
        dialog.transient(self.root)
        box = ttk.Frame(dialog,padding=16)
        box.pack(fill='both',expand=True)
        sections = (
            (tr('Šta aplikacija čita','What the app reads','Τι διαβάζει η εφαρμογή'),
             tr('Razgovore, pošiljaoce i poruke iz ZIP ili JSON fajla koji izabereš. Uvoz i pretraga rade lokalno.','Conversations, senders and messages from the ZIP or JSON you choose. Import and search run locally.','Συνομιλίες, αποστολείς και μηνύματα από το ZIP ή JSON που επιλέγεις. Η εισαγωγή και η αναζήτηση γίνονται τοπικά.')),
            (tr('Šta se pamti','What is saved','Τι αποθηκεύεται'),
             tr('U folderu ispod čuvaju se izbor jezika (language.txt) i oznake poruka (bookmarks.sqlite). Baza zvezdica čuva identifikatore. Za uklanjanje oznake izaberi poruku i klikni na ★ Dodaj/ukloni zvezdicu.','The folder below stores your language (language.txt) and bookmark identifiers (bookmarks.sqlite). To remove a bookmark, select the message and click ★ Toggle bookmark.','Ο παρακάτω φάκελος περιέχει τη γλώσσα (language.txt) και τα αναγνωριστικά σελιδοδεικτών (bookmarks.sqlite). Για αφαίρεση επίλεξε το μήνυμα και πάτησε ★ Εναλλαγή σελιδοδείκτη.')+'\n'+str(Path(os.environ.get('LOCALAPPDATA',Path.home()))/'MessengerExport')),
            (tr('Gde su izvezeni razgovori','Where exports go','Πού βρίσκονται οι εξαγωγές'),
             tr('HTML, CSV i XLSX se upisuju na lokaciju koju izabereš pri izvozu. Fajl sadrži tekst poruka koji može da pročita svako kome ga pošalješ.','HTML, CSV and XLSX files are saved where you choose. Anyone you share a file with can read its exported messages.','Τα αρχεία HTML, CSV και XLSX αποθηκεύονται εκεί που επιλέγεις. Όποιος λάβει το αρχείο μπορεί να διαβάσει τα μηνύματά του.')))
        for heading,body in sections:
            ttk.Label(box,text=heading,font=('Segoe UI',11,'bold')).pack(anchor='w')
            ttk.Label(box,text=body,wraplength=480,justify='left').pack(anchor='w',pady=(2,12))
        ttk.Button(box,text=tr('Zatvori','Close','Κλείσιμο'),command=dialog.destroy).pack(anchor='e')

    def pick_zip(self):
        if self.busy:return
        p=filedialog.askopenfilename(parent=self.root,initialdir=str(Path.home()/'Downloads'),filetypes=[('Messenger','*.zip *.json'),(tr('Svi fajlovi','All files'),'*')]);
        if p:
            old=self.status.get(); self.busy=True; self.status.set(tr('Učitavanje razgovora…','Loading conversation…')); self.update_buttons(); self.root.configure(cursor='watch')
            report = {}
            senders = set()
            def finish(chats,error):
                self.busy=False; self.root.configure(cursor='')
                if error:
                    self.status.set(old); self.update_buttons(); messagebox.showerror(tr('Ne mogu da otvorim ZIP','Cannot open ZIP'),error)
                else:
                    self.aliases = alias_map(senders)
                    self.report_text = self.format_report(chats,report)
                    self.set_source(Path(p),chats,tr(f'Razgovori: {len(chats)}',f'Conversations: {len(chats)}',f'Συνομιλίες: {len(chats)}'))
            def worker():
                try: chats=list_zip(p,report,senders); error=None
                except Exception as e: chats=[]; error=str(e)
                self.root.after(0,lambda:finish(chats,error))
            threading.Thread(target=worker,daemon=True).start()
    def set_source(self,p,chats,status):
        self.source=p; self.chats=chats; self.selected=set(); self.filter.set(''); self.status.set(status); self.redraw()
    def format_report(self,chats,report):
        lines = [
            (tr('Razgovori','Conversations','Συνομιλίες'), len(chats)),
            (tr('Uvezene poruke','Imported messages','Εισηγμένα μηνύματα'), report['messages']),
            (tr('Od toga bez teksta','Of these, without text','Από αυτά, χωρίς κείμενο'), report['empty']),
            (tr('Preskočeni zapisi (neispravan zapis poruke)','Skipped records (invalid message record)','Παραλείψεις (μη έγκυρη εγγραφή μηνύματος)'), report['skipped']),
            (tr('Nečitljivi JSON fajlovi','Unreadable JSON files','Μη αναγνώσιμα αρχεία JSON'), report['invalid_json']),
            (tr('JSON fajlovi bez liste poruka','JSON files without a message list','Αρχεία JSON χωρίς λίστα μηνυμάτων'), report['other_json']),
        ]
        return '\n'.join(f'{label}: {value}' for label,value in lines)

    def show_report(self):
        messagebox.showinfo(self.report_button.cget('text'),self.report_text,parent=self.root)

    def confirm_export(self,chats,aliases):
        if aliases is None:
            return True
        rows,_ = load_conversation(self.source,chats[0][0])
        return preview(self.root,rows,aliases)

    def save_batch(self,fmt):
        chats = [chat for chat in self.chats if chat[0] in self.selected]
        if self.busy or not chats:
            return
        aliases = self.aliases if self.pseudonyms.get() else None
        if not self.confirm_export(chats,aliases):
            return
        folder = filedialog.askdirectory(parent=self.root,title=tr('Izaberi folder za izvoz','Choose export folder','Επιλογή φακέλου εξαγωγής'))
        if folder:
            target = Path(folder)/f'Messenger {fmt.upper()} - {uuid4().hex[:8]}'
            source = self.source
            headers = column_headers()
            self.run(lambda:write_batch(source,chats,target,fmt,headers,aliases),str(target),fmt.upper())

    def refresh_headings(self):
        headings={'name':tr('Ime','Name'),'phone':tr('Učesnici','Participants','Συμμετέχοντες'),'size':tr('Veličina fajla','File size')}
        for key,label in headings.items():
            arrow=(' ▼' if self.sort_reverse else ' ▲') if self.sort_column==key else ''
            self.list.heading(key,text=label+arrow,command=lambda k=key:self.sort_by(k))
    def sort_by(self,key):
        self.sort_reverse=not self.sort_reverse if self.sort_column==key else False
        self.sort_column=key; self.redraw()
    def redraw(self):
        term=self.filter.get().casefold().strip()
        self.shown=[r for r in self.chats if any(term in str(r[i]).casefold() for i in (1,3,4))]
        index={'name':3,'phone':4,'size':2}[self.sort_column]
        self.shown.sort(key=lambda r:r[index] if index==2 else r[index].casefold(),reverse=self.sort_reverse)
        self.refresh_headings()
        children=self.list.get_children()
        if children:self.list.delete(*children)
        selected=[]
        for id,name,size,display,phones in self.shown:
            suffix=(f'{size/1048576:.2f} MB' if size>=1048576 else f'{size/1024:.1f} KB')
            iid=str(id); self.list.insert('','end',iid=iid,values=(display,phones or '—',suffix))
            if id in self.selected:selected.append(iid)
        self.list.selection_set(selected)
        self.update_buttons()
    def on_select(self,e=None):
        ids=set(self.list.selection())
        self.selected.difference_update(r[0] for r in self.shown)
        self.selected.update(r[0] for r in self.shown if str(r[0]) in ids); self.update_buttons()
    def all(self): self.selected.update(r[0] for r in self.shown); self.redraw()
    def none(self): self.selected.clear(); self.redraw()
    def update_buttons(self):
        self.report_button.state(['!disabled' if self.report_text and not self.busy else 'disabled'])
        for button in self.batch_buttons:
            button.state(['!disabled' if self.selected and not self.busy else 'disabled'])
        self.global_search.state(["!disabled" if self.source and not self.busy else "disabled"])
        self.html.configure(state='normal' if self.selected and not self.busy else 'disabled')
        self.open_button.configure(state='normal' if self.list.selection() and not self.busy else 'disabled'); self.count.set(tr(f'Izabrano: {len(self.selected)} / {len(self.chats)}',f'Selected: {len(self.selected)} / {len(self.chats)}',f'Επιλεγμένες: {len(self.selected)} / {len(self.chats)}'))
    def open_double(self,e):
        if self.list.identify_region(e.x,e.y) not in ('cell','tree'):return
        iid=self.list.identify_row(e.y)
        if iid:self.open_chat(iid)
    def open_focused(self,e=None):
        iid=self.list.focus(); selection=self.list.selection()
        if iid not in selection and selection:iid=selection[0]
        if iid:self.open_chat(iid)
        return 'break'
    def open_chat(self,iid):
        if self.busy:return
        chat=next((r for r in self.chats if str(r[0])==iid),None)
        if chat is None:return
        source=self.source
        self.busy=True; self.update_buttons(); self.root.configure(cursor='watch'); old=self.status.get(); self.status.set(tr('Učitavanje razgovora…','Loading conversation…'))
        def finish(result,error):
            self.busy=False; self.root.configure(cursor=''); self.status.set(old); self.update_buttons()
            if error:messagebox.showerror(tr('Pregled nije uspeo','Could not open conversation'),error,parent=self.root)
            else:ConversationViewer(self.root,chat[3],*result,source=source,key=chat[0],aliases=self.aliases)
        results=queue.Queue()
        def worker():
            try:result=load_conversation(source,chat[0]); error=None
            except Exception as e:result=None; error=str(e)
            results.put((result,error))
        def poll():
            try:result,error=results.get_nowait()
            except queue.Empty:self.root.after(30,poll); return
            finish(result,error)
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(30,poll)
    def save_html(self):
        chats=[r for r in self.chats if r[0] in self.selected]
        if self.busy or not chats:return
        aliases = self.aliases if self.pseudonyms.get() else None
        if not self.confirm_export(chats,aliases):return
        opts=html_export.options(self.root)
        if opts is None:return
        source=self.source
        if len(chats)==1:
            path=filedialog.asksaveasfilename(parent=self.root,defaultextension='.html',filetypes=[('HTML','*.html')],initialfile=tr('Razgovor - ','Conversation - ')+html_export.file_title(export_title(chats[0][3],aliases))+'.html')
        else:
            folder=filedialog.askdirectory(parent=self.root,title=tr('Gde sačuvati novi folder sa HTML razgovorima?','Where should the new HTML conversations folder be saved?'))
            if not folder:return
            import tempfile
            path=tempfile.mkdtemp(prefix='Messenger HTML - ',dir=folder)
        if not path:return
        def work():
            for number,chat in enumerate(chats,1):
                rows,_=load_conversation(source,chat[0])
                title = export_title(chat[3],aliases)
                if aliases is not None:
                    rows = [export_row(r,aliases) for r in rows]
                target=path if len(chats)==1 else Path(path)/f'{number:04d} - {html_export.file_title(title)}.html'
                html_export.write_html(target,title,rows,*opts)
        self.run(work,path,'HTML')
    def run(self,fn,path,fmt="HTML"):
        self.busy=True; old=self.status.get(); self.status.set(tr(f'Čuvanje {fmt}…',f'Saving {fmt}…',f'Αποθήκευση {fmt}…')); self.update_buttons(); self.root.configure(cursor='watch')
        def finish(err):
            self.busy=False; self.root.configure(cursor=''); self.status.set(old); self.update_buttons()
            if err:messagebox.showerror(tr('Izvoz nije uspeo','Export failed'),err)
            else:messagebox.showinfo(tr(f'{fmt} sačuvan',f'{fmt} saved',f'{fmt} αποθηκεύτηκε'),path)
        def worker():
            try:fn(); err=None
            except Exception as e:err=str(e)
            self.root.after(0,lambda:finish(err))
        threading.Thread(target=worker,daemon=True).start()

if __name__=='__main__':
    from languages import launch
    root=tk.Tk(); launch(root,App); root.mainloop()
