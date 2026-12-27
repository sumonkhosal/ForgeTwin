"""Static startup asset diagnostic; this does not test WebGL/3D graphics."""
from pathlib import Path
from html.parser import HTMLParser
import json
root=Path(__file__).resolve().parent
static=root/'src/industrial_twin/static'
class Scan(HTMLParser):
    def __init__(self):
        super().__init__();self.scripts=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script':
            src=dict(attrs).get('src')
            if src:self.scripts.append(src)
h=(static/'universal_builder.html').read_text(encoding='utf-8')
p=Scan();p.feed(h)
assert h.count('<script')==h.count('</script>'), 'BROKEN: unclosed <script> tag'
assert '/universal_builder.js' in p.scripts, 'BROKEN: Project Builder main JS missing'
assert '/conveyors_v300.js' in p.scripts, 'BROKEN: Conveyor JS missing'
for src in p.scripts:
    assert (static/src.lstrip('/')).exists(), f'BROKEN: Missing JS asset {src}'
for name in ['v301_demo_classic.json','v301_demo_survey.json','v301_demo_pulseforge.json']:
    project=json.loads((static/name).read_text(encoding='utf-8'))
    body=project.get('payload',project)
    assert body.get('plants') and body.get('workcell_motion'),f'BROKEN: {name}'
print('PASS: factory startup HTML, JS assets, and three complete demo files present.')
print('NOTE: This check does NOT establish GPU/browser rendering or physical equipment validity.')
