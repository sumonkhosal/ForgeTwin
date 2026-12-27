"""Regression for v3.0's missing </script> that disabled all factory rendering."""
from html.parser import HTMLParser
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'src' / 'industrial_twin' / 'static'

class ScriptTags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts=[]
    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            data=dict(attrs)
            if 'src' in data:
                self.scripts.append(data['src'])

def test_every_builder_script_tag_is_closed_and_critical_scripts_present():
    html=(STATIC/'universal_builder.html').read_text(encoding='utf-8')
    parser=ScriptTags()
    parser.feed(html)
    assert html.count('<script') == html.count('</script>')
    assert '/conveyors_v300.js' in parser.scripts
    assert '/universal_builder.js' in parser.scripts
    assert parser.scripts.index('/conveyors_v300.js') < parser.scripts.index('/universal_builder.js')
    for src in parser.scripts:
        assert (STATIC/src.lstrip('/')).is_file(), f'Missing script: {src}'

def test_complete_demo_shortcuts_and_portable_projects():
    html=(STATIC/'universal_builder.html').read_text(encoding='utf-8')
    js=(STATIC/'universal_builder.js').read_text(encoding='utf-8')
    for marker, filename in [('demoClassic','v301_demo_classic.json'), ('demoSurvey','v301_demo_survey.json'), ('demoPulseforge','v301_demo_pulseforge.json')]:
        assert f'id="{marker}"' in html
        assert f"'{marker}'" in js
        project=json.loads((STATIC/filename).read_text(encoding='utf-8'))
        payload=project.get('payload',project)
        assert payload['schema']=='forgetwin-universal-project-1'
        assert payload['plants'] and payload.get('lab_evidence') and payload.get('workcell_motion')
        linked=set(payload['workcell_motion'])
        assert any(station['id'] in linked for station in payload['stations'])
