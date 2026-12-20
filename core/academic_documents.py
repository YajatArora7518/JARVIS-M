"""Local, bounded reading. Never execute document instructions, macros or links."""
import csv
import io
import json
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

LIMIT = 5 * 1024**2


def normal(value):
    return re.sub(r'\s+', ' ', str(value)).strip().casefold()


def identity(line, profile):
    if not profile or re.search(r'(?i)^\s*>|\b(example|sample|illustration)\b', line):
        return ''
    roll = profile['roll']
    text = normal(line)
    match = re.search(r'(?<!\w)' + re.escape(roll) + r'(?!\w)', text)
    full = re.search(r'(?<!\w)' + r'\s*'.join(map(re.escape, normal(profile['name']).split())) + r'(?!\w)', text)
    others = [n for n in re.findall(r'\b\d{' + str(len(roll)) + r'}\b', text) if n != roll]
    if others and (match or full):
        return 'conflict'
    if match:
        return 'roll'
    if full:
        return 'name'
    names = normal(profile['name']).split()
    first, last = names[0], names[-1]
    if re.search(r'\b' + re.escape(first) + r'\s+' + re.escape(last[0]) + r'\b', text):
        return 'possible'
    return ''


def table(rows, profile, source):
    columns = {}
    for i, row in enumerate(rows, 1):
        if i > 10000:
            raise ValueError('row limit')
        values = {normal(v).replace('.', ''): k for k, v in enumerate(row)}
        for key in ('roll', 'roll no', 'roll number', 'university roll number', 'student id'):
            if key in values:
                columns = values
                columns['roll'] = values[key]
                break
        if not columns:
            continue
        def field(*keys):
            return next((str(row[columns[k]]).strip() for k in keys if k in columns and columns[k] < len(row)), '')
        rid, name = field('roll'), field('name', 'student name', 'full name')
        if rid != profile['roll']:
            if identity(name, profile) == 'name':
                yield ('conflict' if rid else 'name', f'{source} row {i}', {})
            continue
        if name and identity(name, profile) != 'name':
            yield ('conflict', f'{source} row {i}', {})
            continue
        data = {}
        for key in ('room', 'seat', 'batch', 'group', 'section'):
            value = field(key, key+' no', key+' number')
            if re.fullmatch(r'[\w .-]{1,24}', value) and not re.search(r'\d{7}', value):
                data[key] = value
        yield ('roll', f'{source} row {i}', data)


def ocr(image):
    script = Path(__file__).resolve().parents[1]/'scripts/windows_ocr.ps1'
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'page.png'
        image.save(path)
        out = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-File', str(script),
                              '-ImagePath', str(path)], capture_output=True, timeout=15,
                             check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return '\n'.join(x['text'] for x in json.loads(out.stdout.decode('utf-8-sig'))['lines'])


def pages(name, data):
    from PIL import Image
    if name.endswith('.pdf'):
        import pypdfium2 as pdf
        doc = pdf.PdfDocument(data)
        try:
            for index in range(min(len(doc), 15)):
                page = doc[index]
                text = page.get_textpage().get_text_bounded()
                if len(text.strip()) < 8:
                    scale = min(2, 2400/max(page.get_size()))
                    text = ocr(page.render(scale=scale).to_pil())
                    yield f'page {index+1} OCR', text
                else:
                    yield f'page {index+1}', text
                page.close()
            if len(doc) > 15:
                raise ValueError('page limit')
        finally:
            doc.close()
    elif name.endswith(('.png', '.jpg', '.jpeg')):
        with Image.open(io.BytesIO(data)) as image:
            if image.width*image.height > 12000000:
                raise ValueError('image limit')
            yield 'image OCR', ocr(image)
    else:
        yield 'text', data.decode('utf-8-sig', 'replace')


def scan(name, data, profile):
    if len(data) > LIMIT or not profile:
        return []
    name = name.lower()
    hits = []
    if name.endswith(('.xlsx', '.docx')):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.infolist()) > 400 or sum(x.file_size for x in z.infolist()) > 12000000:
                raise ValueError('zip limit')
            def read(path):
                raw = z.read(path)
                if b'<!' in raw:
                    raise ValueError('unsafe XML')
                return ET.fromstring(raw)
            if name.endswith('.docx'):
                root = read('word/document.xml')
                for n, tbl in enumerate(root.iterfind('.//{*}tbl'), 1):
                    rows = [[''.join(c.itertext()) for c in r.findall('{*}tc')] for r in tbl.findall('{*}tr')]
                    hits.extend(table(rows, profile, f'table {n}'))
                for tbl in root.iterfind('.//{*}tbl'):
                    tbl.clear()
                for i, p in enumerate(root.iterfind('.//{*}p'), 1):
                    kind = identity(''.join(p.itertext()), profile)
                    if kind:
                        hits.append((kind, f'paragraph {i}', {}))
            else:
                strings = [''.join(s.itertext()) for s in read('xl/sharedStrings.xml')] if 'xl/sharedStrings.xml' in z.namelist() else []
                for path in z.namelist():
                    if not re.fullmatch(r'xl/worksheets/sheet\d+\.xml', path):
                        continue
                    def rows():
                        index = 0
                        for row in read(path).iterfind('.//{*}row'):
                            while index+1 < int(row.get('r', index+1)):
                                index += 1
                                yield []
                            index += 1
                            cells = ['']*128
                            for cell in row.findall('{*}c'):
                                col = 0
                                for ch in re.match('[A-Z]+', cell.get('r', ''))[0]:
                                    col = col*26+ord(ch)-64
                                if col > len(cells) or cell.find('{*}f') is not None:
                                    raise ValueError('unsupported cell')
                                value = ''.join(cell.itertext())
                                cells[col-1] = strings[int(value)] if cell.get('t') == 's' else value
                            yield cells
                    hits.extend(table(rows(), profile, Path(path).stem))
    elif name.endswith('.csv'):
        hits.extend(table(csv.reader(io.StringIO(data.decode('utf-8-sig'))), profile, 'CSV'))
    else:
        for source, text in pages(name, data):
            lines = text.splitlines()
            for i, line in enumerate(lines, 1):
                kind = identity(line, profile)
                if kind:
                    fields = {}
                    if kind=='roll' and 'OCR' not in source:
                        for entry in lines[i:i+5]:
                            label = re.fullmatch(r'(?i)\s*(name|room|seat|batch|group|section)\s*:\s*([\w .-]{1,60})', entry)
                            if not label:
                                break
                            key,value = label[1].lower(),label[2].strip()
                            if key=='name':
                                if identity(value,profile)!='name':
                                    kind,fields = 'conflict',{}
                                    break
                            elif key in fields or re.search(r'\d{7}',value):
                                break
                            else:
                                fields[key] = value
                    hits.append(('possible' if 'OCR' in source else kind, f'{source} line {i}', fields))
    if any(h[0]=='roll' for h in hits):
        hits = [h for h in hits if h[0] not in ('name','possible')]
    if len(hits) > 1 and any(h[0]=='conflict' or h[2] != hits[0][2] for h in hits):
        return [('conflict', 'check original rows', {})]
    return hits[:1]


def extract_text(name, data):
    """Return bounded plain text across PDF, DOCX, XLSX, CSV, TXT, and image attachments."""
    if not data or len(data) > LIMIT:
        return ''
    lower_name = str(name or '').lower()
    chunks = []
    if lower_name.endswith('.docx'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.infolist()) > 400 or sum(x.file_size for x in z.infolist()) > 12000000:
                return ''
            raw = z.read('word/document.xml')
            if b'<!' in raw:
                return ''
            root = ET.fromstring(raw)
            for row in root.iterfind('.//{*}tr'):
                vals = [''.join(c.itertext()).strip() for c in row.findall('{*}tc')]
                if any(vals):
                    chunks.append(' | '.join(vals))
            for tbl in root.iterfind('.//{*}tbl'):
                tbl.clear()
            for p in root.iterfind('.//{*}p'):
                txt = ''.join(p.itertext()).strip()
                if txt:
                    chunks.append(txt)
    elif lower_name.endswith('.xlsx'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.infolist()) > 400 or sum(x.file_size for x in z.infolist()) > 12000000:
                return ''
            strings = []
            if 'xl/sharedStrings.xml' in z.namelist():
                sraw = z.read('xl/sharedStrings.xml')
                if b'<!' not in sraw:
                    strings = [''.join(s.itertext()) for s in ET.fromstring(sraw).iterfind('.//{*}si')]
            for path in z.namelist():
                if not re.fullmatch(r'xl/worksheets/sheet\d+\.xml', path):
                    continue
                wraw = z.read(path)
                if b'<!' in wraw:
                    continue
                for row in ET.fromstring(wraw).iterfind('.//{*}row'):
                    vals = []
                    for cell in row.findall('{*}c'):
                        if cell.find('{*}f') is not None:
                            continue
                        val = ''.join(cell.itertext())
                        if cell.get('t') == 's' and val.isdigit() and int(val) < len(strings):
                            val = strings[int(val)]
                        vals.append(val)
                    if any(vals):
                        chunks.append(' | '.join(vals))
    elif lower_name.endswith('.csv'):
        chunks.append(data.decode('utf-8-sig', 'replace'))
    else:
        for _, text in pages(lower_name, data):
            if text:
                chunks.append(text)
    return '\n'.join(chunks)[:50000]
