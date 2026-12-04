"""Small dependency-free OOXML writer for read-only Viber conversation exports."""
from languages import tr
import math, os, re, tempfile, zipfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG='http://schemas.openxmlformats.org/package/2006/relationships'
XML='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'

def xml_text(v):
    s=str(v)
    # Escape literal OOXML escape tokens, then XML-disallowed controls.
    s=re.sub(r'_x[0-9a-fA-F]{4}_',lambda m:'_x005F_'+m.group()[1:],s)
    s=re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]',lambda m:f'_x{ord(m.group()):04X}_',s)
    return escape(s).replace('\r','&#13;')

def units(v):return len(v.encode('utf-16-le',errors='surrogatepass'))//2

def write_xlsx(path,headers,rows,link_col=None):
    links=[]; width_count=len(headers)
    path=Path(path); fd,tmp=tempfile.mkstemp(prefix='.viber-xlsx-',suffix='.tmp',dir=path.parent); os.close(fd)
    n=0
    try:
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as z:
            def put(name,s):z.writestr(name,XML+s)
            put('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
            put('_rels/.rels',f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
            put('xl/workbook.xml',f'<workbook xmlns="{NS}" xmlns:r="{REL}"><bookViews><workbookView/></bookViews><sheets><sheet name="Poruke" sheetId="1" r:id="rId1"/></sheets></workbook>')
            put('xl/_rels/workbook.xml.rels',f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{REL}/styles" Target="styles.xml"/></Relationships>')
            put('xl/styles.xml',f'<styleSheet xmlns="{NS}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF59409A"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top"/></xf><xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1"/><xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
            with z.open('xl/worksheets/sheet1.xml','w',force_zip64=True) as f:
                def w(s):f.write(s.encode('utf-8'))
                w(XML+f'<worksheet xmlns="{NS}" xmlns:r="{REL}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetFormatPr defaultRowHeight="16"/><cols>')
                widths=(15,18,25,23,95,65,38)[:width_count]
                for i,width in enumerate(widths,1):w(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>')
                w('</cols><sheetData>')
                def row(num,vals,header=False):
                    vals=tuple(str(v) for v in vals)
                    if len(vals)!=width_count:raise ValueError(tr('Neispravan broj kolona.','Invalid column count.'))
                    if not header and link_col is not None and vals[link_col]:links.append((f'{chr(65+link_col)}{num}',Path(vals[link_col]).resolve().as_uri()))
                    for v in vals:
                        if units(v)>32767:raise ValueError(tr(f'Poruka u redu {num} premašuje Excel ograničenje od 32767 znakova. Izvezite CSV ili JSONL da ne izgubite sadržaj.',f'Message in row {num} exceeds the Excel limit of 32767 characters. Export CSV to keep the full message.',f'Το μήνυμα στη γραμμή {num} υπερβαίνει το όριο των 32767 χαρακτήρων του Excel. Εξαγάγετε σε CSV για ολόκληρο το μήνυμα.'))
                    h=23 if header else min(409, max(16, 15*sum(max(1,math.ceil(len(line)/85)) for line in vals[4].split('\n'))+4))
                    w(f'<row r="{num}" ht="{h}" customHeight="1">')
                    for i,v in enumerate(vals):
                        style=1 if header else (2 if i==4 else 0)
                        w(f'<c r="{chr(65+i)}{num}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{xml_text(v)}</t></is></c>')
                    w('</row>')
                row(1,headers,True)
                for n,vals in enumerate(rows,1):
                    if n>1048575:raise ValueError(tr('Previše poruka za jedan Excel list. Izvezite manji filtrirani prikaz.','Too many messages for one worksheet. Filter the conversation before exporting.'))
                    row(n+1,vals)
                w(f'</sheetData><autoFilter ref="A1:{chr(64+width_count)}{n+1}"/>')
                if links:
                    w('<hyperlinks>')
                    for j,(cell,target) in enumerate(links,1):w(f'<hyperlink ref="{cell}" r:id="rId{j}"/>')
                    w('</hyperlinks>')
                w('</worksheet>')
            if links:put('xl/worksheets/_rels/sheet1.xml.rels',f'<Relationships xmlns="{PKG}">'+''.join(f'<Relationship Id="rId{j}" Type="{REL}/hyperlink" Target={quoteattr(target)} TargetMode="External"/>' for j,(_,target) in enumerate(links,1))+'</Relationships>')
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return n
