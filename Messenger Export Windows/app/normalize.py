"""Local Viber mobile export parsing. No network access; originals retained."""
import csv, io, json, re, datetime as dt


DATE = r'(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2})'
TIME = r'\d{1,2}:\d{2}:\d{2}(?:\.\d+)?'
PHONE = re.compile(r'^\+?\d{3,16}$')
SCI = re.compile(r'^[+-]?\d+(?:[.,]\d+)?[eE][+-]?\d+$')
UNKNOWN = {'','unknown','unknown_number','null','none','n/a'}

def decode(data):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')): return data.decode('utf-16')
    return data.decode('utf-8-sig')

def pattern(d):
    sep=re.escape(d)
    return re.compile(r'^('+DATE+r')'+sep+r'('+TIME+r')'+sep+r'([^'+sep+r'\r\n]*)'+sep+r'([^'+sep+r'\r\n]*)'+sep+r'(.*)$')

def valid_stamp(date,time):
    try:
        dt.time.fromisoformat(time.zfill(8))
        for fmt in ('%d/%m/%Y','%d/%m/%y','%d-%m-%y','%d-%m-%Y','%d.%m.%Y','%d.%m.%y','%Y-%m-%d'):
            try: dt.datetime.strptime(date,fmt); return True
            except ValueError: pass
    except ValueError: pass
    return False

def is_header(row):
    return len(row)>=5 and row[0].strip().casefold() in ('date','datum') and row[1].strip().casefold() in ('time','vreme')

def parse(data):
    text=decode(data).replace('\r\n','\n').replace('\r','\n'); lines=text.split('\n')
    if lines and lines[-1]=='': lines.pop()
    options=[',','\t',';']
    counts={d:sum(bool(pattern(d).match(line)) for line in lines[:500]) for d in options}
    # Strict CSV supports fully quoted fields and embedded newlines.
    csv.field_size_limit(16*1024*1024)
    for d in sorted(options,key=lambda x:counts[x],reverse=True):
        try:
            rows=list(csv.reader(io.StringIO(text,newline=''),delimiter=d,strict=True)); rows=[r for r in rows if r]
            if rows and is_header(rows[0]): rows.pop(0)
            if rows and all(len(r)==5 and valid_stamp(r[0],r[1]) for r in rows):
                return rows,[], 'standard CSV'
        except csv.Error: pass
    d=max(options,key=lambda x:counts[x]); pat=pattern(d); rows=[]; orphan=[]; current=None
    for line in lines:
        m=pat.match(line)
        if m and valid_stamp(m[1],m[2]):
            if current is not None: rows.append(current)
            current=list(m.groups())
        elif current is not None:
            current[4]+='\n'+line
        elif line.strip() and not is_header(line.split(d)):
            orphan.append(line)
    if current is not None: rows.append(current)
    if not rows and not orphan and text.strip(): orphan=[text]
    return rows,orphan,'heurističko spajanje redova' if rows else 'neprepoznat format'

def readable(body):
    if not body.lstrip().startswith(('[','{')): return body
    try: obj=json.loads(body)
    except (ValueError,RecursionError): return body
    if not isinstance(obj,(list,dict)): return body
    chunks=[]; urls=[]; push=[]; previews=[]; recognized=False
    def add(dest,v):
        if isinstance(v,str) and v.strip() and v not in dest: dest.append(v)
    def walk(x):
        nonlocal recognized
        if isinstance(x,list):
            for a in x: walk(a)
        elif isinstance(x,dict):
            if 'Type' in x or 'Action' in x: recognized=True
            add(chunks,x.get('Text')); add(push,x.get('PushText')); add(previews,x.get('PreviewText'))
            a=x.get('Action')
            if isinstance(a,dict) and isinstance(a.get('parameters'),dict): add(urls,a['parameters'].get('url'))
            for k,v in x.items():
                if isinstance(v,(list,dict)): walk(v)
    walk(obj)
    if not recognized: return body
    result=[]
    for value in chunks+push+previews+urls:
        if value and not any(value in existing for existing in result): result.append(value)
    return '\n'.join(result) if result else body

def display_text(body):
    # Decode only common Viber newline escapes, not arbitrary Unicode or paths.
    # Preserve explicitly double-escaped sequences and obvious Windows path tokens.
    chunks=re.split(r'((?:[A-Za-z]:\\|\\\\)[^\s]+)',str(body))
    for i in range(0,len(chunks),2):
        chunks[i]=re.sub(r'(?<!\\)\\r\\n|(?<!\\)\\n', '\n', chunks[i])
    return ''.join(chunks).replace('\r\n','\n').replace('\r','\n')

MEDIA = re.compile(r'^(?:photo|video|voice|audio|file|document|pdf|sticker|gif|picture|image|location|contact) message[.!]?$',re.I)

def message_kind(body):
    body=str(body).strip()
    if not body or not body.strip('\u200b\u200c\u200d\ufeff \t\r\n'):return 'empty'
    if MEDIA.fullmatch(body):return 'media'
    return 'text'

def keep_message(body, hide_empty=True, hide_media=True):
    kind=message_kind(body)
    return not (hide_empty and kind=='empty' or hide_media and kind=='media')

def phone_status(v):
    v=v.strip()
    if v.casefold() in UNKNOWN:return 'nedostaje'
    if SCI.fullmatch(v):return 'naučna notacija – proveriti original'
    if not PHONE.fullmatch(v):return 'neobičan format – proveriti original'
    return 'izvorni zapis'

def normalize(data):
    rows,orphan,method=parse(data); result=[]
    for date,time,name,number,body in rows:
        status=phone_status(number)
        result.append(dict(datum=date,vreme=time,posiljalac=name,telefon=number,status_telefona=status,poruka=display_text(readable(body)),izvorna_poruka=body))
    return result,orphan,method

def flat(s):
    # One physical row per message. Escape backslashes before control characters.
    return str(s).replace('\\','\\\\').replace('\r','\\r').replace('\n','\\n').replace('\t','\\t')

def safe_sheet(s,phone=False):
    s=flat(s)
    # Prevent formula interpretation. Phone values intentionally treated as text.
    if s and (phone or s.lstrip().startswith(('=','+','-','@'))): return "'"+s
    return s

def csv_bytes(header,rows,phone_cols=(),multiline=False):
    out=io.StringIO(newline=''); w=csv.writer(out,quoting=csv.QUOTE_ALL,lineterminator='\r\n'); w.writerow(header)
    for row in rows:
        if multiline:
            w.writerow([("'"+str(v) if str(v) and (i in phone_cols or str(v).lstrip().startswith(('=','+','-','@'))) else str(v)) for i,v in enumerate(row)])
        else: w.writerow([safe_sheet(v,i in phone_cols) for i,v in enumerate(row)])
    return out.getvalue().encode('utf-8-sig')

