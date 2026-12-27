"""Package shell / campus UI contracts. Browser audit covers actual playback."""
from importlib import resources
import re
from pathlib import Path
import unittest
from industrial_twin.universal_assets import unpack
from industrial_twin.universal_project import simulate
import json

class CampusTests(unittest.TestCase):
    def test_same_iframe_path_and_distinct_modes(self):
        js=resources.files('industrial_twin').joinpath('static','suite.js').read_text()
        self.assertRegex(js,r"id:'universal', name:'Universal Project Builder', path:'/project-builder', innerTab:'design'")
        self.assertRegex(js,r"id:'universal3d',name:'Your Company 3D',path:'/project-builder',innerTab:'campus'")
        self.assertIn('const frameKey = view.path;',js)
        self.assertIn("k === '/project-builder'",js)
        self.assertIn("currentKey==='network/universal3d'",js)
        self.assertIn("data-go=\"network/universal3d\"",resources.files('industrial_twin').joinpath('static','suite.html').read_text())
    def test_campus_markup_unique_controls(self):
        html=resources.files('industrial_twin').joinpath('static','universal_builder.html').read_text()
        for name in ('campusMode','campusQuick','campusExample','campusRun','campusPlay','campusSeek','campusFirstTrip','campusLabels','campusBack','perspectiveScene'):
            self.assertEqual(len(re.findall(r'id="'+name+'"',html)),1,name)
    def test_project_and_simulation_unchanged(self):
        p=unpack(json.loads((Path(__file__).resolve().parents[1]/'src/industrial_twin/static/universal_pulseforge.json').read_text()))
        r=simulate(p)
        self.assertEqual(len(p['plants']),7)
        self.assertEqual(r['summary']['delivered'],646)
        self.assertEqual(r['summary']['backlog'],54)
        self.assertEqual(r['summary']['audit_errors'],0)
        self.assertFalse(r['event_log_truncated'])
