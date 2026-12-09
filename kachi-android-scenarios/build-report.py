from io import BytesIO
from pathlib import Path
import json,re,sys
from PIL import Image
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
scratch=Path(__file__).resolve().parent
root=Path(sys.argv[1]).resolve()

from suite_report import NAMES,load_rows,result
doc=Document()
sec=doc.sections[0]
sec.page_width=Inches(8.5);sec.page_height=Inches(11)
sec.top_margin=sec.bottom_margin=Inches(.65)
sec.left_margin=sec.right_margin=Inches(.75)
for style in ['Normal','Title','Heading 1','Heading 2']:
 st=doc.styles[style]
 st.font.name='PingFang SC';st.font.color.rgb=RGBColor.from_string('182E39' if style=='Normal' else '000000')
 st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'PingFang SC')
doc.styles['Normal'].font.size=Pt(10)
doc.styles['Title'].font.size=Pt(27)
for border in doc.styles['Title'].element.xpath('.//w:pBdr'):
 border.getparent().remove(border)
doc.styles['Heading 1'].font.size=Pt(20)
doc.styles['Normal'].paragraph_format.space_after=Pt(4)
rows_by_case={i:load_rows(root/str(i)) for i in NAMES}
statuses={i:result(rows) for i,rows in rows_by_case.items()}
version=json.loads((root/'run.json').read_text())['version']
doc.add_paragraph('Kachi Android 真机复测报告',style='Title')
from datetime import datetime
stamp = re.search(r"(\d{8})-(\d{6})", root.name)
day = datetime.strptime("".join(stamp.groups()), "%Y%m%d%H%M%S") if stamp else datetime.fromtimestamp((root/"run.json").stat().st_mtime)
file_day = day.strftime("%Y年%m月%d日 %H时%M分")
doc.add_paragraph(f'{file_day}　｜　Kachi Dev {version}')
passed=sum(s=='通过' for s in statuses.values())
step_count=sum(map(len,rows_by_case.values()))
image_count=sum(bool(r.get('file'))+len(r.get('extra',[])) for rows in rows_by_case.values() for r in rows)
doc.add_paragraph(f'本轮通过 {passed} / 5 个场景，共 {step_count} 条执行记录、{image_count} 张真机截图。')
from collections import defaultdict
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.shared import RGBColor

red = RGBColor.from_string('C00000')
groups = defaultdict(list)
failed_records = []
for case, rows in rows_by_case.items():
    for row in rows:
        groups[row['action']].append((case, row))
        if row['status'] in ('失败','阻塞'):
            failed_records.append((case, row))

def add_text(paragraph, value, *, failed=False, bold=False):
    run = paragraph.add_run(value)
    run.bold = bold or failed
    if failed:
        run.font.color.rgb = red
    return run

def number(case, row):
    return f"{case}.{row['step']:02d}"

def actual(case, row):
    return row['actual']

summary = doc.add_table(rows=0, cols=2)
summary.style = 'Light Shading Accent 1'
for c, v in zip(summary.add_row().cells, ['场景', '最终结果']):
    c.text = v
for case in NAMES:
    left, right = summary.add_row().cells
    left.text = f'{case}　{NAMES[case]}'
    right.text = statuses[case]
p = doc.add_paragraph()
add_text(p, '未通过的执行记录', bold=True)
doc.add_paragraph(f'共 {len(failed_records)} 条失败或阻塞记录。')
issue_groups = defaultdict(list)
for case, row in failed_records:
    issue_groups[(case, row["action"])].append(row)
for (case, label), attempts in issue_groups.items():
    p = doc.add_paragraph()
    add_text(p, label + "　", failed=True)
    for i, row in enumerate(attempts):
        if i:
            p.add_run().add_break()
        add_text(p, f"{number(case,row)} {row['status']}　{actual(case,row)}", failed=True)
    retries = [r for owner,r in groups[label] if owner == case and r['step'] > attempts[-1]['step'] and r['status'] == '通过']
    if retries:
        note = "按更新的单价选中礼物" if label == "选中测试礼物" else "复核通过"
        p.add_run(f"　{number(case,retries[0])} {note}。")
doc.add_paragraph('以下按场景展示。相同操作共用一个标题，每次执行保留原步骤号、预期、结果及截图。')

for case in NAMES:
    cards = []
    for label, records in groups.items():
        if records[0][0] != case:
            continue
        size = sum(len(row.get('extra', []))+bool(row.get('file')) for _, row in records)
        if size >= 2 and len(cards) % 2:
            cards.append(None)
        for index, (owner, row) in enumerate(records):
            pictures = [(f, '选中第 9 张图片' if '相册' in f else '赠送前') for f in row.get('extra', [])]
            if row.get('file'):
                pictures.append((row['file'], '操作后'))
            for pos, (file, phase) in enumerate(pictures or [(None, None)]):
                cards.append((owner, row, file, phase, index == 0 and pos == 0, pos == 0, len(records)))
    for offset in range(0,len(cards),2):
        doc.add_page_break()
        if offset == 0:
            doc.add_heading(f'场景 {case}　{NAMES[case]}',1)
            doc.add_paragraph(f'场景结果　{statuses[case]}')
            shared = [(owner,row,recs[0]) for recs in groups.values() for owner,row in recs if owner == case and recs[0][0] != case]
            for owner, row, (first_case, first_row) in shared:
                doc.add_paragraph(f'{number(owner,row)} 的记录和截图见 {number(first_case,first_row)}，两次进入列表的结果并列展示。')
        table=doc.add_table(rows=1,cols=2)
        table.autofit=False
        for cell,card in zip(table.rows[0].cells,cards[offset:offset+2]):
            if card is None:
                continue
            owner,row,file,phase,first,begin,count=card
            cell.width=Inches(3.44)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            failed=row['status'] in ('失败','阻塞')
            if first:
                title=cell.paragraphs[0]
                add_text(title,f"{number(owner,row)}　{row['action']}",failed=failed and count==1,bold=True)
            if begin:
                expectation=cell.add_paragraph() if first else cell.paragraphs[0]
                expectation.add_run('预期　'+row['expected'])
                p=cell.add_paragraph()
                add_text(p,f"{number(owner,row)}　{row['status']}　{actual(owner,row)}",failed=failed)
            if not file:
                continue
            with Image.open(root/str(owner)/file) as src:
                im=src.convert('RGB');im.thumbnail((810,1800))
            buf=BytesIO()
            im.save(buf,format='JPEG',quality=85)
            buf.seek(0)
            para=cell.add_paragraph()
            para.alignment=WD_ALIGN_PARAGRAPH.CENTER
            para.add_run().add_picture(buf,width=Inches(2.46))
            cell.add_paragraph(f'图 {number(owner,row)}　{phase}')
name = f'Kachi Android 真机复测报告 {file_day}'
doc.core_properties.title=name
output=Path(sys.argv[2]) if len(sys.argv)>2 else root/(name+'.docx')
doc.save(output)
print(output)
