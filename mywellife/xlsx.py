"""Bounded, dependency-free XLSX table adapter shared by stock imports.

Only literal cells are accepted. Formulae, external relationships and active content
are rejected rather than evaluated. Rows retain spreadsheet row numbers.
"""
from io import BytesIO
import posixpath
import re
import zlib
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED

MAX_BYTES = 4 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
MAX_ROWS = 10001
MAX_DATA_ROWS = 10000
MAX_TOTAL_ROWS = 10006
MAX_COLS = 32
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def column_name(index):
    result = ''
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def workbook(sheets):
    """Return a literal XLSX workbook from {sheet name: rows of scalar cells}."""
    output = BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        names = list(sheets)
        if sum(max(0,len(rows)-1) for rows in sheets.values()) > MAX_DATA_ROWS: raise ValueError('工作簿最多10000条数据。')
        archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' + ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1,len(names)+1)) + '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        archive.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr('xl/workbook.xml', '<workbook xmlns="'+NS[1:-1]+'" xmlns:r="'+REL[1:-1]+'"><sheets>'+''.join(f'<sheet name="{escape(name, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>' for i,name in enumerate(names,1))+'</sheets></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(names)+1))+'<Relationship Id="styles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        # Text format applies to future input rows as well as populated cells.
        archive.writestr('xl/styles.xml', '<styleSheet xmlns="'+NS[1:-1]+'"><fonts count="1"><font/></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="49" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>')
        for i, rows in enumerate(sheets.values(),1):
            # Bound wide prose columns, allowing Excel to auto-fit wrapped row heights.
            widths=[min(64,max(24,max((sum(2 if ord(c)>127 else 1 for c in str(row[j])) for row in rows if j<len(row)),default=0)+2)) for j in range(max((len(row) for row in rows),default=0))]
            data = '<worksheet xmlns="'+NS[1:-1]+'"><cols>'+''.join(f'<col min="{j}" max="{j}" style="1" width="{width}" customWidth="1"/>' for j,width in enumerate(widths,1))+'</cols><sheetData>'
            for n,row in enumerate(rows,1):
                if n > MAX_ROWS or len(row) > MAX_COLS: raise ValueError('工作簿行列超限。')
                data += f'<row r="{n}">'+''.join(f'<c r="{column_name(j+1)}{n}" t="inlineStr" s="1"><is><t>{escape(str(value))}</t></is></c>' for j,value in enumerate(row))+'</row>'
            archive.writestr(f'xl/worksheets/sheet{i}.xml', data+'</sheetData></worksheet>')
    return output.getvalue()


def read_workbook(content):
    """Return {sheet name: [(row number, literal string cells), ...]}.

    Dates must be ISO text, avoiding ambiguous locale/Excel serial conversion.
    """
    if not isinstance(content, bytes) or len(content) > MAX_BYTES:
        raise ValueError('工作簿不得超过4MB。')
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > 128 or sum(e.file_size for e in entries) > MAX_EXPANDED or len({e.filename for e in entries}) != len(entries):
                raise ValueError('工作簿解压大小或文件数量超限。')
            for entry in entries:
                path = entry.filename
                if '\\' in path or path.startswith('/') or '..' in path.split('/') or entry.flag_bits & 1 or path.lower().endswith(('.bin','.vba')):
                    raise ValueError('工作簿包含不支持的路径或活动内容。')
            def xml(path):
                raw = archive.read(path)
                if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
                    raise ValueError('工作簿不得包含实体声明。')
                return ET.fromstring(raw)
            for entry in entries:
                if entry.filename.endswith('.rels'):
                    if any(r.get('TargetMode') == 'External' for r in xml(entry.filename)):
                        raise ValueError('工作簿不得包含外部链接。')
            rels = {r.get('Id'):r.get('Target') for r in xml('xl/_rels/workbook.xml.rels')}
            shared = []
            if 'xl/sharedStrings.xml' in archive.namelist():
                shared = [''.join(t.text or '' for t in item.iter(NS+'t')) for item in xml('xl/sharedStrings.xml')]
            result, count, data_count = {}, 0, 0
            for sheet in xml('xl/workbook.xml').find(NS+'sheets'):
                target = rels[sheet.get(REL+'id')]
                path = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/'+target)
                if not path.startswith('xl/worksheets/') or sheet.get('name') in result:
                    raise ValueError('工作表路径或名称无效。')
                rows, row_numbers = [], set()
                for row in xml(path).iter(NS+'row'):
                    count += 1
                    number = int(row.get('r','0'))
                    if number in row_numbers: raise ValueError('工作表行号重复。')
                    row_numbers.add(number)
                    data_count += int(number != 1)
                    if data_count > MAX_DATA_ROWS or count > MAX_TOTAL_ROWS or not 1 <= number <= MAX_ROWS:
                        raise ValueError('工作簿最多10000条数据（含六表表头）。')
                    cells = {}
                    for cell in row.findall(NS+'c'):
                        if cell.find(NS+'f') is not None:
                            raise ValueError('工作簿不得包含公式，请粘贴为值。')
                        match = re.fullmatch(r'([A-Z]{1,2})(\d+)',cell.get('r',''))
                        if not match or int(match[2]) != number:
                            raise ValueError('单元格坐标无效。')
                        col = 0
                        for letter in match[1]: col = col * 26 + ord(letter)-64
                        if col > MAX_COLS or col in cells:
                            raise ValueError('列数超限或单元格重复。')
                        value = cell.findtext(NS+'v','')
                        if cell.get('t') == 's': value = shared[int(value)]
                        elif cell.get('t') == 'inlineStr': value = ''.join(t.text or '' for t in cell.iter(NS+'t'))
                        elif cell.get('t') not in (None, 'n', 'str', 'd'): raise ValueError('不支持的单元格类型。')
                        if len(value) > 2000: raise ValueError('单元格文字超限。')
                        cells[col] = value
                    rows.append((number,[cells.get(j,'') for j in range(1,max(cells,default=0)+1)]))
                result[sheet.get('name')] = rows
            return result
    except (BadZipFile, KeyError, IndexError, ET.ParseError, TypeError, OverflowError, RuntimeError, NotImplementedError, UnicodeError, OSError, zlib.error) as error:
        raise ValueError('工作簿格式无效或不支持。') from error
