from pathlib import Path
from zipfile import ZipFile
from lxml import etree
from PIL import Image,ImageDraw
from pypdf import PdfReader
import json,re,sys
scratch=Path(__file__).resolve().parent
run=Path(sys.argv[1])
doc=Path(sys.argv[2])
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
with ZipFile(doc) as z:
    xml=etree.fromstring(z.read('word/document.xml'))
def texts(el): return ''.join(el.xpath('.//w:t/text()',namespaces=ns))
paragraphs=xml.xpath('//w:p',namespaces=ns)
red=[texts(r) for r in xml.xpath('//w:r[w:rPr/w:color[@w:val="C00000"]]',namespaces=ns)]
records=[(int(f.parent.name),row) for f in sorted(run.glob('*/steps.jsonl')) for row in map(json.loads,f.read_text().splitlines())]
actions=set(row['action'] for _,row in records)
titles=[texts(p) for p in paragraphs if re.fullmatch(r'\d\.\d\d　.+',texts(p)) and texts(p).split('　',1)[1] in actions]
assert len(titles)==len(actions)
for case,row in records:
    prefix=f'{case}.{row["step"]:02d}　{row["status"]}　'
    match=[p for p in paragraphs if texts(p).startswith(prefix)]
    assert len(match)==1
    assert (texts(match[0]) in red)==(row['status'] in ('失败','阻塞'))
assert len(xml.xpath('//*[local-name()="drawing"]'))==sum(bool(r.get('file'))+len(r.get('extra',[])) for _,r in records)
folder=Path(sys.argv[3])
pages=sorted(folder.glob('page-*.png'),key=lambda f:int(f.stem.split('-')[-1]))
pdf=PdfReader(next(folder.glob('*.pdf')))
assert len(pages)==len(pdf.pages) and all(p.extract_text().strip() for p in pdf.pages)
out=Image.new('RGB',(1056,((len(pages)+5)//6)*240),'#d3dadd')
draw=ImageDraw.Draw(out)
for i,f in enumerate(pages):
    with Image.open(f) as im:
        im.thumbnail((170,216))
        x=i%6*176;y=i//6*240
        out.paste(im,(x,y));draw.text((x+4,y+216),str(i+1),fill='black')
out.save(folder/'contact.jpg',quality=94)
print(len(pages),'pages',len(actions),'unique titles',len(records),'records',sum(r['status']=='失败' for _,r in records),'failed records',len(xml.xpath('//*[local-name()="drawing"]')),'images')
