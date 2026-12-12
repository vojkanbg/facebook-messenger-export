"""Read-only conversation viewer. No dependencies beyond Tkinter."""
from languages import tr, donation
import html_export
from statistics_html import message_timestamp
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, filedialog, messagebox
import csv, io, re, queue, threading
from pathlib import Path
from datetime import date
from normalize import csv_bytes, keep_message, message_kind, display_text
from xlsx_export import write_xlsx
from shared_links import LinksTab
from personalization import Bookmarks, alias_map, alias_control, export_row, export_title, preview
import sqlite3
def column_headers():return (tr('Datum','Date'),tr('Vreme','Time'),tr('Pošiljalac','Sender'),tr('Broj telefona','Phone number'),tr('Poruka','Message'))

def filter_rows(rows, term, raw=False, hide_empty=False, hide_media=False):
    term=term.strip().casefold()
    return [i for i,r in enumerate(rows) if keep_message(r[4],hide_empty,hide_media) and (not term or any(term in str(v).casefold() for v in (*r[:4],r[5] if raw else r[4])))]

def table_text(rows, raw=False, headers=False):
    out=io.StringIO(newline='')
    w=csv.writer(out,delimiter='\t',lineterminator='\r\n')
    if headers:w.writerow(column_headers())
    # Spreadsheet-safe values without altering the actual source data.
    for r in rows:
        vals=[*r[:4],r[5] if raw else r[4]]
        w.writerow([("'"+v if v and (i==3 or v.lstrip().startswith(('=','+','-','@'))) else v) for i,v in enumerate(vals)])
    return out.getvalue()

class ConversationViewer:
    def __init__(self, parent, name, rows, note='', source=None, key='', aliases=None):
        self.bookmarks = Bookmarks(source,key,rows) if source is not None else None
        self.aliases = alias_map(r[2] for r in rows) if aliases is None else aliases
        self.name=name; self.rows=rows; self.visible=[]; self.pending=None; self.active_col=4; self.sort_col=0; self.reverse=False
        self.win=tk.Toplevel(parent); self.win.title(tr(f'Razgovor — {name}',f'Conversation — {name}',f'Συνομιλία — {name}')); self.win.geometry('1240x740'); self.win.minsize(850,490)
        frame=ttk.Frame(self.win,padding=12); frame.pack(fill='both',expand=True)
        top=ttk.Frame(frame); top.pack(fill='x'); donation(top).pack(side='right')
        ttk.Label(top,text=name,style='Title.TLabel').pack(anchor='w')
        if note: ttk.Label(frame,text=note,wraplength=850).pack(anchor='w',pady=(2,5))
        ttk.Label(frame,text=tr('Izvoz sadrži tekst poruka. Slike i fajlovi nisu uključeni.','Exports contain message text only. Images and files are not included.')).pack(anchor='w')
        from conversation_stats import ConversationStats
        tabs=ttk.Notebook(frame)
        tabs.pack(fill='both',expand=True)
        frame=ttk.Frame(tabs)
        tabs.add(frame,text=tr('Poruke','Messages'))
        self.stats_tab = ttk.Frame(tabs)
        tabs.add(self.stats_tab, text=tr('Statistika','Statistics'))
        self.links = LinksTab(tabs)
        tabs.add(self.links,text=tr("Linkovi","Links","Σύνδεσμοι"))
        self.links_dirty = True
        self.stats_dirty = True
        def show_stats(event):
            if tabs.select() == str(self.links) and self.links_dirty:
                if self.pending is not None:
                    self.refresh()
                self.links.refresh(self.rows[i] for i in self.visible)
                self.links_dirty = False
            if tabs.select() == str(self.stats_tab) and self.stats_dirty:
                if self.pending is not None:
                    self.refresh()
                for widget in self.stats_tab.winfo_children():
                    widget.destroy()
                ConversationStats(self.stats_tab, [self.rows[i] for i in self.visible]).pack(fill='both', expand=True)
                self.stats_dirty = False
        tabs.bind('<<NotebookTabChanged>>', show_stats)
        tools=ttk.Frame(frame); tools.pack(fill='x',pady=6)
        ttk.Label(tools,text=tr('Pretraga:','Search:')).pack(side='left')
        self.search=tk.StringVar(); self.entry=ttk.Entry(tools,textvariable=self.search); self.entry.pack(side='left',fill='x',expand=True,padx=6)
        ttk.Button(tools,text=tr('Očisti','Clear'),command=lambda:self.search.set('')).pack(side='left')
        self.raw=tk.BooleanVar(value=False); ttk.Checkbutton(tools,text=tr('Tekst iz ZIP-a (pre čišćenja)','ZIP text (before cleanup)'),variable=self.raw,command=self.refresh).pack(side='left',padx=8)
        self.wrap=tk.BooleanVar(value=False)
        ttk.Checkbutton(tools,text=tr('Prelomi tekst','Wrap text'),variable=self.wrap,command=self.refresh).pack(side='left')
        limits = ttk.Frame(frame)
        limits.pack(fill='x', pady=(0,4))
        self.start_date = tk.StringVar()
        self.end_date = tk.StringVar()
        for label, variable in ((tr('Od','From','Από'),self.start_date),(tr('Do','To','Έως'),self.end_date)):
            ttk.Label(limits,text=label).pack(side='left')
            ttk.Entry(limits,textvariable=variable,width=12).pack(side='left',padx=4)
            variable.trace_add('write',self.schedule_refresh)
        ttk.Label(limits,text='YYYY-MM-DD').pack(side='left')
        self.senders = {}
        self.people_label = tk.StringVar()
        people = ttk.Menubutton(limits,textvariable=self.people_label)
        menu = tk.Menu(people,tearoff=False)
        people.configure(menu=menu)
        people.pack(side='left',padx=8)
        menu.add_command(label=tr('Svi učesnici','All participants','Όλοι οι συμμετέχοντες'),command=self.clear_senders)
        menu.add_separator()
        for sender in sorted({r[2] for r in rows},key=str.casefold):
            selected = tk.BooleanVar(value=False)
            self.senders[sender] = selected
            menu.add_checkbutton(label=sender or '—',variable=selected,command=self.refresh)
        self.date_error = ttk.Label(limits,foreground='#922')
        self.date_error.pack(side='left')
        marks = ttk.Frame(frame)
        marks.pack(fill='x')
        self.stars_only = tk.BooleanVar(value=False)
        ttk.Button(marks,text=tr('★ Dodaj/ukloni zvezdicu','★ Toggle bookmark','★ Εναλλαγή σελιδοδείκτη'),command=self.toggle_star).pack(side='left')
        ttk.Checkbutton(marks,text=tr('Samo obeležene','Bookmarked only','Μόνο σελιδοδείκτες'),variable=self.stars_only,command=self.refresh).pack(side='left')
        self.pseudonyms = alias_control(marks)
        filters=ttk.Frame(frame); filters.pack(fill='x',pady=(0,5))
        self.hide_empty=tk.BooleanVar(value=True); self.hide_media=tk.BooleanVar(value=False)
        ttk.Checkbutton(filters,text=tr('Sakrij prazne poruke','Hide empty messages'),variable=self.hide_empty,command=self.refresh).pack(side='left')
        ttk.Checkbutton(filters,text=tr('Sakrij oznake medijskih poruka','Hide media placeholders'),variable=self.hide_media,command=self.refresh).pack(side='left',padx=10)
        self.order=ttk.Combobox(filters,state='readonly',width=16,values=(tr('Najstarije prvo','Oldest first'),tr('Najnovije prvo','Newest first')))
        self.order.current(0)
        self.order.pack(side='left')
        self.order.bind('<<ComboboxSelected>>',lambda event:self.sort(0,self.order.current()==1))
        self.filter_count=tk.StringVar(); ttk.Label(filters,textvariable=self.filter_count).pack(side='right')
        self.count=tk.StringVar(); ttk.Label(tools,textvariable=self.count).pack(side='right')
        split=ttk.Panedwindow(frame,orient='vertical')
        table=ttk.Frame(split); split.add(table,weight=4)
        self.tree=ttk.Treeview(table,columns=tuple(range(5)),show='headings',selectmode='extended')
        for i,(h,width) in enumerate(zip(column_headers(),(100,85,165,145,520))):
            self.tree.heading(str(i),text=h,command=lambda i=i:self.sort(i)); self.tree.column(str(i),width=width,minwidth=65,stretch=i==4)
        self.font=tkfont.Font(font=ttk.Style(self.win).lookup('Treeview','font') or 'TkDefaultFont',root=self.win)
        self.wrap_width=None
        def resize(event):
            if self.wrap.get() and self.tree.column('4','width')!=self.wrap_width:self.schedule_refresh()
        self.tree.bind('<Configure>',resize)
        self.tree.bind('<ButtonRelease-1>',lambda event:self.win.after_idle(resize,None))
        self.tree.grid(row=0,column=0,sticky='nsew'); table.rowconfigure(0,weight=1); table.columnconfigure(0,weight=1)
        vs=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview); vs.grid(row=0,column=1,sticky='ns'); hs=ttk.Scrollbar(table,orient='horizontal',command=self.tree.xview); hs.grid(row=1,column=0,sticky='ew'); self.tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        detail=ttk.LabelFrame(split,text=tr('Cela poruka — selektovanje i kopiranje teksta','Full message — select and copy text'),padding=6); split.add(detail,weight=1)
        self.detail=tk.Text(detail,wrap='word',height=6,font=('Segoe UI',10),undo=False); self.detail.grid(row=0,column=0,sticky='nsew'); detail.columnconfigure(0,weight=1); detail.rowconfigure(0,weight=1)
        ds=ttk.Scrollbar(detail,command=self.detail.yview); ds.grid(row=0,column=1,sticky='ns'); self.detail.configure(yscrollcommand=ds.set,state='disabled')
        bar=ttk.Frame(frame); bar.pack(side='bottom',fill='x',pady=(4,0))
        ttk.Button(bar,text=tr('Izaberi sve prikazane','Select all shown'),command=self.select_all).pack(side='left')
        ttk.Button(bar,text=tr('Kopiraj redove','Copy rows'),command=self.copy_rows).pack(side='left',padx=4)
        ttk.Button(bar,text=tr('Kopiraj ćeliju','Copy cell'),command=self.copy_cell).pack(side='left')
        html_export.export_button(bar,self.save_html).pack(side='right')
        ttk.Button(bar,text=tr('Sačuvaj XLSX…','Save XLSX…'),command=lambda:self.save('xlsx')).pack(side='right')
        ttk.Button(bar,text=tr('Sačuvaj CSV…','Save CSV…'),command=self.save).pack(side='right',padx=5)
        self.feedback=tk.StringVar(value=tr('Ctrl+A: svi prikazani redovi • Ctrl+C: kopiraj redove • Ctrl+F: pretraga','Ctrl+A: select all shown • Ctrl+C: copy rows • Ctrl+F: search'))
        ttk.Label(frame,textvariable=self.feedback).pack(side='bottom',anchor='w')
        split.pack(fill='both',expand=True)
        self.tree.bind('<<TreeviewSelect>>',self.show_detail); self.tree.bind('<Button-1>',self.remember_col,add='+')
        self.tree.bind('<Control-a>',self.select_all); self.tree.bind('<Control-c>',self.copy_rows)
        self.tree.bind('<Button-3>',self.context)
        self.detail.bind('<Control-a>',self.select_detail); self.detail.bind('<Control-c>',self.copy_detail)
        self.win.bind('<Control-f>',self.focus_search); self.win.bind('<Escape>',lambda e:self.close())
        self.search.trace_add('write',self.schedule_refresh); self.win.protocol('WM_DELETE_WINDOW',self.close)
        self.refresh(); self.entry.focus_set()
    def toggle_star(self):
        selection = self.chosen()
        if not selection or self.bookmarks is None:
            return
        focus = self.tree.focus()
        index = int(focus.split(':')[0]) if focus in self.tree.selection() else selection[0]
        try:
            self.bookmarks.toggle(index)
        except (OSError, sqlite3.Error) as error:
            messagebox.showerror('★',str(error),parent=self.win)
            return
        self.refresh()

    def clear_senders(self):
        for variable in self.senders.values():
            variable.set(False)
        self.refresh()

    def close(self):
        if self.pending is not None:self.win.after_cancel(self.pending)
        self.win.destroy()
    def schedule_refresh(self,*_):
        if self.pending is not None:self.win.after_cancel(self.pending)
        self.pending=self.win.after(180,self.refresh)
    def focus_search(self,e=None): self.entry.focus_set(); self.entry.selection_range(0,'end'); return 'break'
    def values(self,i):
        r=self.rows[i]; return (*r[:4],r[5] if self.raw.get() else r[4])
    def refresh(self):
        if self.pending is not None:
            self.win.after_cancel(self.pending); self.pending=None
        selected={iid.split(":")[0] for iid in self.tree.selection()}
        self.visible=filter_rows(self.rows,self.search.get(),self.raw.get(),self.hide_empty.get(),self.hide_media.get())
        try:
            stars = self.bookmarks.selected() if self.bookmarks else set()
        except (OSError,sqlite3.Error) as error:
            messagebox.showerror('★',str(error),parent=self.win)
            stars = set()
        if self.stars_only.get():
            self.visible = [i for i in self.visible if self.bookmarks and self.bookmarks.ids[i] in stars]
        start, end = self.start_date.get().strip(), self.end_date.get().strip()
        chosen = {name for name, flag in self.senders.items() if flag.get()}
        self.people_label.set(tr('Učesnici','Participants','Συμμετέχοντες')+' ▾ '+(str(len(chosen)) if chosen else tr('Svi','All','Όλοι')))
        try:
            for value in (start,end):
                if value and date.fromisoformat(value).isoformat() != value:
                    raise ValueError()
            if start and end and start > end:
                raise ValueError()
        except ValueError:
            self.date_error.configure(text=tr('Proveri datume i redosled.','Check dates and range.','Έλεγξε τις ημερομηνίες.'))
            self.visible = []
        else:
            self.date_error.configure(text='')
            self.visible = [i for i in self.visible
                            if (not chosen or self.rows[i][2] in chosen)
                            and (not start or self.rows[i][0] >= start)
                            and (not end or self.rows[i][0] and self.rows[i][0] <= end)]
        self.stats_dirty = True
        self.links_dirty = True
        if self.sort_col is not None:
            def key(i):
                v=self.values(i)[self.sort_col]
                if self.sort_col==0:
                    return message_timestamp(self.rows[i])
                return v.casefold()
            self.visible.sort(key=key,reverse=self.reverse)
        old=self.tree.get_children()
        if old:self.tree.delete(*old)
        self.wrap_width=self.tree.column('4','width')
        for i in self.visible:
            vals=self.values(i)
            if self.bookmarks and self.bookmarks.ids[i] in stars:
                vals = ("★ "+vals[0], *vals[1:])
            if self.wrap.get():
                lines=self.wrapped_lines(vals[4],max(12,self.wrap_width-12))
                for n,line in enumerate(lines):
                    self.tree.insert('','end',iid=f'{i}:{n}' if n else str(i),
                                     values=(*(('',)*4 if n else vals[:4]),line))
            else:
                preview=vals[4].replace('\n',' ↵ ').replace('\r','').replace('\t','   ')
                self.tree.insert('','end',iid=str(i),values=(*vals[:4],preview[:1000]+('…' if len(preview)>1000 else '')))
        keep=[str(i) for i in self.visible if str(i) in selected]
        if keep:self.tree.selection_set(keep); self.tree.focus(keep[0]); self.tree.see(keep[0])
        self.count.set(tr(f'{len(self.visible):,} / {len(self.rows):,} poruka',f'{len(self.visible):,} / {len(self.rows):,} messages',f'{len(self.visible):,} / {len(self.rows):,} μηνύματα')); self.filter_count.set(tr(f'Prazne: {sum(message_kind(r[4])=="empty" for r in self.rows)} • Oznake priloga: {sum(message_kind(r[4])=="media" for r in self.rows)}',f'Empty: {sum(message_kind(r[4])=="empty" for r in self.rows)} • Media placeholders: {sum(message_kind(r[4])=="media" for r in self.rows)}',f'Κενά: {sum(message_kind(r[4])=="empty" for r in self.rows)} • Ενδείξεις πολυμέσων: {sum(message_kind(r[4])=="media" for r in self.rows)}')); self.show_detail()
    def wrapped_lines(self,text,width):
        for paragraph in text.expandtabs(4).split('\n'):
            if not paragraph:yield ''
            while paragraph:
                high=min(len(paragraph),width*2+1)
                low=1
                while low<high:
                    mid=(low+high+1)//2
                    if self.font.measure(paragraph[:mid])<=width:low=mid
                    else:high=mid-1
                count=low
                if count<len(paragraph):
                    space=paragraph.rfind(' ',0,count)
                    if space>=0:count=space+1
                yield paragraph[:count]
                paragraph=paragraph[count:]
    def sort(self,i,reverse=None):
        self.reverse=(not self.reverse if self.sort_col==i else False) if reverse is None else reverse
        self.sort_col=i
        self.order.set(self.order.cget("values")[int(self.reverse)] if i==0 else "")
        for j,h in enumerate(column_headers()):self.tree.heading(str(j),text=h+ ((' ▼' if self.reverse else ' ▲') if j==i else ''))
        self.refresh()
    def remember_col(self,e):
        col=self.tree.identify_column(e.x)
        if col:self.active_col=max(0,min(4,int(col[1:])-1))
    def chosen(self):
        ids={iid.split(":")[0] for iid in self.tree.selection()}; return [i for i in self.visible if str(i) in ids]
    def show_detail(self,e=None):
        chosen=self.chosen(); focus=self.tree.focus(); i=int(focus.split(":")[0]) if focus and focus in self.tree.selection() else (chosen[0] if chosen else None)
        self.detail.configure(state='normal'); self.detail.delete('1.0','end')
        if i is not None:
            v=self.values(i); text=v[4]; kind=message_kind(self.rows[i][4]); self.detail.insert('1.0',text if text.strip() else tr('[Prazan zapis: izvor ne sadrži tekst. Vrsta poruke nije utvrđena.]','[Empty record: no source text. Message type unknown.]')); term=self.search.get().strip()
            self.detail.tag_configure('hit',background='#ffe18a',foreground='#222222')
            if term:
                start='1.0'
                while True:
                    n=tk.IntVar(); pos=self.detail.search(term,start,stopindex='end',nocase=True,count=n)
                    if not pos or not n.get():break
                    end=f'{pos}+{n.get()}c'; self.detail.tag_add('hit',pos,end); start=end
        self.detail.configure(state='disabled')
    def select_all(self,e=None):self.tree.selection_set([str(i) for i in self.visible]); self.show_detail(); return 'break'
    def clip(self,text):self.win.clipboard_clear(); self.win.clipboard_append(text); self.win.update_idletasks()
    def copy_rows(self,e=None):
        chosen=self.chosen()
        if chosen:self.clip(table_text([self.rows[i] for i in chosen],self.raw.get())); self.feedback.set(tr(f'Kopirano redova: {len(chosen)} (TSV).',f'Rows copied: {len(chosen)} (TSV).',f'Αντιγράφηκαν γραμμές: {len(chosen)} (TSV).'))
        return 'break'
    def copy_cell(self):
        chosen=self.chosen()
        if chosen:
            focus=self.tree.focus(); i=int(focus.split(":")[0]) if focus in self.tree.selection() else chosen[0]; self.clip(self.values(i)[self.active_col]); self.feedback.set(tr('Kopirana cela vrednost ćelije.','Cell copied.'))
    def select_detail(self,e=None):self.detail.tag_add('sel','1.0','end-1c'); return 'break'
    def copy_detail(self,e=None):
        try:self.clip(self.detail.get('sel.first','sel.last'))
        except tk.TclError:pass
        return 'break'
    def context(self,e):
        iid=self.tree.identify_row(e.y)
        if not iid:return
        self.remember_col(e)
        if iid not in self.tree.selection():self.tree.selection_set(iid)
        self.tree.focus(iid); self.show_detail()
        menu=tk.Menu(self.win,tearoff=False); menu.add_command(label=tr('Kopiraj ćeliju','Copy cell'),command=self.copy_cell); menu.add_command(label=tr('Kopiraj redove','Copy rows'),command=self.copy_rows)
        try:menu.tk_popup(e.x_root,e.y_root)
        finally:menu.grab_release()
    def save_html(self):
        if self.pending is not None:
            self.refresh()
        opts=html_export.options(self.win, (len(self.visible),len(self.rows)))
        if opts is None:return
        shown, photo, empty = opts
        rows = [self.rows[i] for i in self.visible] if shown else self.rows
        aliases = self.aliases if self.pseudonyms.get() else None
        if not preview(self.win,rows,aliases):return
        title = export_title(self.name,aliases)
        if aliases is not None:
            rows = [export_row(r,aliases) for r in rows]
        path=filedialog.asksaveasfilename(parent=self.win,defaultextension='.html',filetypes=[('HTML','*.html')],initialfile=tr('Razgovor - ','Conversation - ')+html_export.file_title(title)+'.html')
        if not path:return
        results=queue.Queue()
        def worker():
            try:
                html_export.write_html(path,title,rows,photo,empty)
                results.put(None)
            except Exception as error:results.put(str(error))
        def poll():
            try:error=results.get_nowait()
            except queue.Empty:self.win.after(100,poll);return
            if error:messagebox.showerror(tr('HTML izvoz','HTML export'),error,parent=self.win)
            else:self.feedback.set(tr('HTML sačuvan: ','HTML saved: ')+path)
        threading.Thread(target=worker,daemon=True).start()
        self.feedback.set(tr('Čuvanje HTML razgovora…','Saving HTML conversation…'))
        self.win.after(100,poll)
    def save(self,fmt='csv'):
        if self.pending is not None:self.refresh()
        aliases = self.aliases if self.pseudonyms.get() else None
        values = [self.values(i) for i in self.visible]
        if not preview(self.win,values,aliases):return
        title = export_title(self.name,aliases)
        suffix='.'+fmt
        name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',title).strip(' .')[:100] or 'Messenger-razgovor'
        p=filedialog.asksaveasfilename(parent=self.win,defaultextension=suffix,filetypes=[(tr('Excel radna sveska','Excel workbook'),'*.xlsx')] if fmt=='xlsx' else [('CSV','*.csv')],initialfile=name+suffix)
        if not p:return
        try:
            if fmt=='xlsx':write_xlsx(p,column_headers(),(export_row(row,aliases) for row in values))
            else:Path(p).write_bytes(csv_bytes(column_headers(),(export_row(row,aliases) for row in values),phone_cols=(3,),multiline=True))
            self.feedback.set(tr(f'Sačuvano {len(self.visible)} poruka: {p}',f'Saved {len(self.visible)} messages: {p}',f'Αποθηκεύτηκαν {len(self.visible)} μηνύματα: {p}'))
        except (OSError,ValueError,UnicodeError) as e:messagebox.showerror(tr('Greška','Error'),str(e),parent=self.win)
