"""Statistika izvezenih redova. Grafik radi lokalno, bez dodatnih biblioteka."""
from languages import tr
from collections import Counter
from datetime import datetime, timedelta
from functools import lru_cache
from html import escape
import json


@lru_cache(maxsize=8192)
def parse_day(value):
    for fmt in ('%d/%m/%Y','%d/%m/%y','%d-%m-%y','%d-%m-%Y','%d.%m.%Y','%d.%m.%y','%Y-%m-%d'):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def message_timestamp(row):
    day = parse_day(str(row[0]).strip())
    hour, sep, rest = str(row[1]).strip().partition(':')
    try:
        clock = datetime.time(datetime.fromisoformat('2000-01-01T'+hour.zfill(2)+sep+rest))
    except ValueError:
        return ''
    return day.isoformat()+'T'+clock.isoformat(timespec='microseconds') if day else ''


def collect_stats(rows, included):
    senders = Counter()
    annual = Counter()
    days = Counter()
    bounds = []
    missing = 0
    for row in rows:
        day = parse_day(str(row[0]).strip())
        if day:
            if not bounds:
                bounds = [day, day]
            else:
                bounds = [min(bounds[0], day), max(bounds[1], day)]
        if not included(row):
            continue
        sender = str(row[2]).strip()
        if sender.casefold() in ('', 'unknown', 'unknown_number'):
            sender = tr('Nepoznat pošiljalac','Unknown sender')
        phone = str(row[3]).strip()
        if sender.casefold() == 'me':
            sender, phone = tr('Ja (Me)','Me'), ''
        senders[sender, phone] += 1
        annual[(sender,phone), day.year if day else None] += 1
        if day:
            days[day.isoformat()] += 1
        else:
            missing += 1
    return senders, days, bounds, missing, annual


def sender_table(senders, annual, bounds, missing):
    years = list(range(bounds[0].year, bounds[1].year + 1)) if bounds else []
    if missing:
        years.append(None)
    total_label = tr('Ukupno','Total','Σύνολο')
    headers = [tr('Pošiljalac','Sender'), total_label]
    headers.extend(str(year) if year else tr('Bez datuma','Unknown date') for year in years)
    table = []
    totals = Counter()
    for person,count in senders.most_common():
        name,phone = person
        label = name + (' · '+phone if phone and phone!=name else '')
        table.append([label,count,*[annual[person,year] for year in years]])
    for (_,year),count in annual.items():
        totals[year] += count
    table.append([total_label,sum(senders.values()),*[totals[year] for year in years]])
    return headers,table


def summary(rows, included):
    senders, days, bounds, missing, annual = collect_stats(rows, included)
    headers, table = sender_table(senders,annual,bounds,missing)
    parts = [f'<section><h2>{tr("Poruke po pošiljaocu","Messages by sender")}</h2><div class="year-scroll"><table class="annual"><thead><tr>']
    parts.extend('<th scope="col">'+escape(label)+'</th>' for label in headers)
    parts.append('</tr></thead><tbody>')
    for row in table:
        parts.append('<tr><th scope="row">'+escape(row[0])+'</th>')
        parts.extend(f'<td>{count}</td>' for count in row[1:])
        parts.append('</tr>')
    parts.append('</tbody></table></div></section>')
    if bounds:
        start, end = bounds
        years = ''.join(f'<option>{year}</option>' for year in range(start.year,end.year+1))
        parts.append(f"""<section><h2>{tr("Razmenjene poruke kroz vreme","Messages over time")}</h2>
<label>{tr("Prikaz","View")} <select id="period"><option value="7">{tr("Nedeljno","Weekly")}</option><option value="1">{tr("Dnevno","Daily")}</option><option value="0">{tr("Mesečno","Monthly")}</option></select></label>
<label>{tr("Period","Range")} <select id="year"><option value="">{tr("Cela istorija","Entire history")}</option>{years}</select></label>
<svg id="chart" viewBox="0 0 960 170" role="img" aria-label="{tr("Broj poruka kroz vreme","Number of messages over time")}" style="width:100%;display:block"></svg>
<output id="detail"></output></section>""")
        parts.append('<script>const first="'+start.isoformat()+'",last="'+end.isoformat()+'",counts='+json.dumps(days)+';'+CHART.replace('Ukupno u periodu',tr('Ukupno u periodu','Total in range')).replace('Poruke:',tr('Poruke:','Messages:'))+'</script>')
    if missing:
        parts.append(f'<p>{tr("Bez prepoznatog datuma","Without a recognized date")}: {missing} {tr("poruka","messages")}.</p>')
    return ''.join(parts)


CHART = """
const chart=document.querySelector('#chart'),period=document.querySelector('#period'),year=document.querySelector('#year'),detail=document.querySelector('#detail');
const day=86400000, date=t=>new Date(t).toISOString().slice(0,10);
const label=t=>date(t).split('-').reverse().join('.');
function draw(){
 const y=year.value,step=Number(period.value);
 const begin=Date.parse(y && y+'-01-01'>first ? y+'-01-01':first);
 const end=Date.parse(y && y+'-12-31'<last ? y+'-12-31':last);
 const base=step===7 ? begin-((new Date(begin).getUTCDay()+6)%7)*day:begin;
 const month=t=>new Date(t).getUTCFullYear()*12+new Date(t).getUTCMonth();
 const index=t=>step===0?month(t)-month(begin):Math.floor((t-base)/(day*step));
 const bins=Array(index(end)+1).fill(0);
 for(let t=begin;t<=end;t+=day)bins[index(t)]+=counts[date(t)]||0;
 const peak=bins.reduce((a,b)=>Math.max(a,b),1),w=890/bins.length;
 const lines=bins.map((n,i)=>n?'M'+(50+(i+.5)*w)+' 140v-'+(115*n/peak):'').join('');
 chart.innerHTML='<text x="4" y="30">'+peak+'</text><text x="20" y="140">0</text><path d="M50 140H940" stroke="#8795a3"/><path d="'+lines+'" stroke="#205e83" stroke-width="'+Math.max(.5,w*.85)+'"/><text x="50" y="164">'+label(begin)+'</text><text x="940" y="164" text-anchor="end">'+label(end)+'</text>';
 detail.textContent='Ukupno u periodu: '+bins.reduce((a,b)=>a+b,0);
 chart.onpointermove=e=>{
  const box=chart.getBoundingClientRect(),x=(e.clientX-box.left)*960/box.width;
  const i=Math.max(0,Math.min(bins.length-1,Math.floor((x-50)/w)));
  const t=base+i*step*day;
  if(step===0){const m=month(begin)+i;detail.textContent=(m%12+1)+'/'+Math.floor(m/12)+' · Poruke: '+bins[i];return;}
  detail.textContent=label(Math.max(begin,t))+(step===7?' – '+label(Math.min(end,t+6*day)):'')+' · Poruke: '+bins[i];
 };
}
period.onchange=year.onchange=draw;draw();
"""
