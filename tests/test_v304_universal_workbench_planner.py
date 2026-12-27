"""v3.0.4: automatic Multiplant factory planning, Paint/Weld slot arms & full Your Company 3D workbench tests."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
from industrial_twin.universal_assets import pack, unpack
from industrial_twin.universal_factory_planner import engineering_study, infer_material_visuals, plan_factory
from industrial_twin.universal_geometry import layout_report
from industrial_twin.universal_layout_v210 import audit as layout_audit
from industrial_twin.universal_material_visuals import model_ids
from industrial_twin.universal_project import blank, simulate, validate
from industrial_twin.universal_requirements import FIELDS, compile_requirements

STATIC = ROOT / 'src' / 'industrial_twin' / 'static'


def _custom_user_company() -> dict:
    """Create a realistic custom multi-plant factory using the Requirements composer."""
    import csv, io
    tables = {
        'plants': [
            {'id': 'FAB', 'name': 'Fabrication & Paint', 'workers': 8, 'shift_hours': 16, 'width': 40, 'depth': 30},
            {'id': 'ASM', 'name': 'Final Assembly & QC', 'workers': 6, 'shift_hours': 16, 'width': 40, 'depth': 30},
        ],
        'materials': [
            {'id': 'sheet', 'name': 'Steel Sheet'},
            {'id': 'frame', 'name': 'Welded Frame'},
            {'id': 'painted', 'name': 'Painted Frame'},
            {'id': 'unit', 'name': 'Finished Unit'},
        ],
        'storage': [
            {'plant': 'FAB', 'material': 'sheet', 'zone': 'raw', 'capacity': 200, 'initial': 120},
            {'plant': 'FAB', 'material': 'frame', 'zone': 'wip', 'capacity': 120, 'initial': 20},
            {'plant': 'FAB', 'material': 'painted', 'zone': 'out', 'capacity': 120, 'initial': 20},
            {'plant': 'ASM', 'material': 'painted', 'zone': 'in', 'capacity': 120, 'initial': 40},
            {'plant': 'ASM', 'material': 'unit', 'zone': 'done', 'capacity': 200, 'initial': 0},
        ],
        'operations': [
            {'id': 'WELD', 'name': 'Frame Weld', 'plant': 'FAB', 'kind': 'weld', 'output_material': 'frame', 'output_zone': 'wip', 'minutes': 14, 'positions': 2, 'workers': 1, 'kw': 22, 'continuous': 'false', 'reject_pct': 0, 'reject_material': '', 'reject_zone': '', 'width': 3.5, 'depth': 2.5, 'height': 2.4},
            {'id': 'PAINT', 'name': 'Robot Paint', 'plant': 'FAB', 'kind': 'paint', 'output_material': 'painted', 'output_zone': 'out', 'minutes': 16, 'positions': 2, 'workers': 1, 'kw': 28, 'continuous': 'false', 'reject_pct': 0, 'reject_material': '', 'reject_zone': '', 'width': 4.0, 'depth': 2.8, 'height': 2.6},
            {'id': 'FINAL', 'name': 'Final QA & Assemble', 'plant': 'ASM', 'kind': 'assemble', 'output_material': 'unit', 'output_zone': 'done', 'minutes': 15, 'positions': 2, 'workers': 1, 'kw': 12, 'continuous': 'false', 'reject_pct': 0, 'reject_material': '', 'reject_zone': '', 'width': 3.6, 'depth': 2.4, 'height': 2.2},
        ],
        'recipe': [
            {'operation': 'WELD', 'material': 'sheet', 'zone': 'raw', 'quantity': 1},
            {'operation': 'PAINT', 'material': 'frame', 'zone': 'wip', 'quantity': 1},
            {'operation': 'FINAL', 'material': 'painted', 'zone': 'in', 'quantity': 1},
        ],
        'suppliers': [
            {'id': 'sup_steel', 'name': 'Steel Mill', 'plant': 'FAB', 'material': 'sheet', 'zone': 'raw', 'lead_min': 120, 'review_min': 120, 'reorder_point': 60, 'target': 150, 'cost_eur': 40},
        ],
        'routes': [
            {'id': 'ship_painted', 'name': 'FAB -> ASM', 'source_plant': 'FAB', 'source_zone': 'out', 'destination_plant': 'ASM', 'destination_zone': 'in', 'material': 'painted', 'lead_min': 40, 'interval_min': 60, 'capacity': 24, 'fleet': 2, 'cost_eur': 80},
        ],
        'demand': [
            {'id': 'cust_1', 'plant': 'ASM', 'material': 'unit', 'zone': 'done', 'daily': 18},
        ],
    }
    sheets = {}
    for key, header in FIELDS.items():
        buf = io.StringIO()
        w = csv.DictWriter(buf, header.split(), delimiter='\t', lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(tables[key])
        sheets[key] = buf.getvalue()
    settings = {'name': 'Custom Auto Factory', 'days': 5, 'seed': 1, 'electricity_eur_kwh': 0.14, 'labor_eur_hour': 28, 'traceability': True, 'detail_playback': True}
    return compile_requirements(sheets, settings, {'layout': True, 'clearance': 0.75, 'mesh': True, 'motion': True})['project']


class UniversalWorkbenchPlannerTests(unittest.TestCase):
    def test_custom_project_auto_plans_spacing_robots_conveyors_and_staff(self):
        custom = _custom_user_company()
        planned = plan_factory(custom, include_agv=True)
        proj = planned['project']
        validate(proj)
        self.assertGreaterEqual(proj['plants'][0]['width'], 54.0)
        self.assertGreaterEqual(proj['plants'][0]['depth'], 38.0)
        self.assertGreaterEqual(planned['summary']['robots'], 3)
        self.assertGreaterEqual(planned['summary']['conveyors'], 1)
        self.assertGreaterEqual(planned['summary']['walk_corridors'], 2)
        self.assertGreaterEqual(planned['summary']['agv_routes'], 2)
        self.assertEqual(planned['summary']['overlaps'], 0)
        self.assertEqual(planned['summary']['audit_conflicts'], 0)
        self.assertFalse(layout_report(proj)['overlaps'])
        for pl in proj['plants']:
            self.assertEqual(layout_audit(proj, pl['id'])['score']['conflicts'], 0)
        sim = simulate(proj)
        self.assertGreater(sim['summary']['delivered'], 0)
        self.assertEqual(sim['summary']['audit_errors'], 0)
        self.assertIsNotNone(sim.get('genealogy'))
        self.assertTrue(sim['genealogy']['deliveries'])

    def test_engineering_studies_cam_and_robot_for_custom_project(self):
        planned = plan_factory(_custom_user_company())['project']
        cam = engineering_study(planned, kind='cam', station='WELD')
        self.assertEqual(cam['kind'], 'cam')
        self.assertGreater(cam['cycle_seconds'], 0)
        self.assertGreaterEqual(len(cam['path']), 4)
        rob = engineering_study(planned, kind='robot', station='PAINT', model='ur10e')
        self.assertEqual(rob['kind'], 'robot')
        self.assertEqual(rob['station'], 'PAINT')
        self.assertEqual(rob['plant'], 'FAB')
        self.assertGreater(rob['cycle_seconds'], 0)
        self.assertGreaterEqual(len(rob['path']), 4)

    def test_paint_booth_renders_all_parallel_slot_arms(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const base = 'src/industrial_twin/static/';
const ctx = vm.createContext({Math, Map, Set, Object, Array, Number});
for (const f of ['workcell_motion_v213.js', 'factory_showcase_v302.js'])
  vm.runInContext(fs.readFileSync(base + f, 'utf8'), ctx, {filename: f});
const raw = JSON.parse(fs.readFileSync(base + 'v301_demo_classic.json', 'utf8'));
const p = JSON.parse(fs.readFileSync('examples/showcases/Classic1600_Complete_v300.json', 'utf8'));
const proj = p.payload || p;
const paint = proj.plants.find(pl => pl.id === 'paint');
ctx.proj = proj; ctx.paint = paint;
const res = vm.runInContext('FactoryShowcase302.compose(proj, paint, [0, 0], 0.5, true)', ctx);
assert.strictEqual(res.stats.robots, 3, 'Paint T10 + T20 + T30 configured stations');
assert.ok(res.stats.robotArms >= 9, 'All paint & wash parallel bays receive robot arms, got ' + res.stats.robotArms);
"""
        res = subprocess.run(['node', '-e', script], cwd=ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_showcase_and_custom_plans_populate_domain_product_visuals(self):
        valid_ids = set(model_ids())
        classic = unpack(json.loads((STATIC / 'v301_demo_classic.json').read_text(encoding='utf-8')))
        c_mv = classic.get('material_visuals') or {}
        for mat, expected_model in (('engines', 'boxer_engine'), ('gearboxes', 'transaxle'), ('bare_shell', 'classic_body'), ('painted_shell', 'classic_painted'), ('finished', 'classic_complete')):
            self.assertIn(mat, c_mv)
            self.assertEqual(c_mv[mat]['model'], expected_model)
            self.assertIn(c_mv[mat]['model'], valid_ids)

        survey = unpack(json.loads((STATIC / 'v301_demo_survey.json').read_text(encoding='utf-8')))
        s_mv = survey.get('material_visuals') or {}
        for mat, expected_model in (('frames', 'survey_shell'), ('electronics_ready', 'electronics_tray'), ('imaging_ready', 'survey_camera'), ('modules_ready', 'module_tray'), ('finished', 'shipping_case')):
            self.assertIn(mat, s_mv)
            self.assertEqual(s_mv[mat]['model'], expected_model)
            self.assertIn(s_mv[mat]['model'], valid_ids)

        custom = _custom_user_company()
        custom['name'] = 'Custom Car Paint & Engine Works'
        custom['materials'].extend([{'id': 'gear_steel', 'name': 'Steel Gear Blank'}, {'id': 'transaxle', 'name': 'Transaxle Unit'}])
        planned = plan_factory(custom)['project']
        inferred = infer_material_visuals(planned)['material_visuals']
        self.assertIn('gear_steel', inferred)
        self.assertIn('painted', inferred)
        for cfg in inferred.values():
            self.assertIn(cfg['model'], valid_ids)

    def test_real_3d_product_models_and_full_paint_lane_connectivity(self):
        script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const base = 'src/industrial_twin/static/';
const ctx = vm.createContext({Math, Map, Set, Object, Array, Number});
for (const f of ['product_visuals_v303.js', 'workcell_motion_v213.js', 'factory_showcase_v302.js', 'living_factory_v207.js', 'conveyors_v300.js']) {
  vm.runInContext(fs.readFileSync(base + f, 'utf8'), ctx, {filename: f});
}
ctx.catalog = JSON.parse(fs.readFileSync(base + 'universal_product_catalog_v180.json', 'utf8'));
vm.runInContext('ProductVisuals303.setCatalog(catalog)', ctx);

const badCartons = new Set(['#e6aa4f', '#c6a77d', '#c1a37d', '#b99b72']);
for (const demo of ['Classic1600_Complete_v300.json', 'SurveyUAV_Complete_v300.json']) {
  const raw = JSON.parse(fs.readFileSync('examples/showcases/' + demo, 'utf8'));
  const proj = raw.payload || raw;
  ctx.proj = proj;
  let meshProducts = 0, paintConveyors = 0;
  for (const pl of proj.plants) {
    ctx.pl = pl;
    const lf = vm.runInContext('LivingFactory.compose(proj, pl, [0, 0], null, new Map(), {enabled: true, box: false, time: null, showcase: true, seconds: 1})', ctx);
    const cv = vm.runInContext('Conveyors300.compose(proj, pl, [0, 0], 120, null, false)', ctx);
    const sc = vm.runInContext('FactoryShowcase302.compose(proj, pl, [0, 0], 0.5, true)', ctx);
    if (pl.id === 'paint') paintConveyors = lf.stats.conveyors;
    for (const o of [...lf.objects, ...cv.objects, ...sc.objects]) {
      if (o.shape === 'mesh') meshProducts++;
      assert.ok(!badCartons.has(o.color), demo + ' ' + pl.id + ' emitted generic carton color ' + o.color);
    }
  }
  assert.ok(meshProducts >= 400, demo + ' should emit real 3D mesh product models, got ' + meshProducts);
  if (demo.startsWith('Classic')) {
    assert.ok(paintConveyors >= 7, 'Paint shop should connect all lanes and docks, got ' + paintConveyors);
  }
}
"""
        res = subprocess.run(['node', '-e', script], cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_http_endpoints_and_workbench_dom_contract(self):
        html = (STATIC / 'universal_builder.html').read_text(encoding='utf-8')
        css = (STATIC / 'universal_builder.css').read_text(encoding='utf-8')
        js = (STATIC / 'universal_builder.js').read_text(encoding='utf-8')
        for id_ in (
            'workbenchNav', 'wbAutoPlanPanel', 'wbMaterialsPanel', 'wbLogisticsPanel',
            'wbTracePanel', 'wbAnalysisPanel', 'wbStudiesPanel', 'reqAutoPlan',
            'apPreview', 'apApply', 'apRun', 'wbEnableTraceRun', 'wbStudyCam', 'wbStudyRobot',
        ):
            self.assertEqual(html.count(f'id="{id_}"'), 1, id_)
        self.assertIn('.wbSubView', css)
        for token in ('setupWorkbench', 'loadPlannedShowcase', '/v301_demo_classic.json', '/v301_demo_survey.json', '/v301_demo_pulseforge.json', '/v301_demo_pulseforge_handling.json'):
            self.assertIn(token, js, token)

        for js_file in ('universal_builder.js', 'factory_showcase_v302.js'):
            chk = subprocess.run(['node', '--check', str(STATIC / js_file)], capture_output=True, text=True, timeout=10)
            self.assertEqual(chk.returncode, 0, chk.stderr)

        custom = _custom_user_company()
        with tempfile.TemporaryDirectory() as d:
            rt = Runtime(str(Path(d) / 'db'), auto_start=False)
            srv = TwinHTTPServer(('127.0.0.1', 0), rt, None)
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            base = f'http://127.0.0.1:{srv.server_port}'
            try:
                def post(path: str, payload: dict) -> dict:
                    req = urllib.request.Request(
                        base + path,
                        data=json.dumps(pack(payload)).encode(),
                        headers={'Content-Type': 'application/json', 'X-ForgeTwin-Asset-Package': '1'},
                    )
                    with urllib.request.urlopen(req, timeout=20) as f:
                        data = json.loads(f.read().decode())
                    return unpack(data) if isinstance(data, dict) and data.get('format') == 'forgetwin-asset-package-1' else data

                ap = post('/api/v1/universal/auto-plan', {'project': custom, 'include_agv': True})
                self.assertEqual(ap['summary']['overlaps'], 0)
                self.assertEqual(ap['summary']['audit_conflicts'], 0)
                self.assertGreaterEqual(ap['summary']['robots'], 3)
                self.assertGreaterEqual(len(ap['plants']), 2)

                st_study = post('/api/v1/universal/engineering-study', {'project': ap['project'], 'kind': 'robot', 'station': 'PAINT', 'model': 'ur10e'})
                self.assertEqual(st_study['kind'], 'robot')
                self.assertEqual(st_study['plant'], 'FAB')
                self.assertGreater(st_study['cycle_seconds'], 0)
                self.assertGreater(len(st_study['path']), 4)

                with urllib.request.urlopen(base + '/v301_demo_pulseforge_handling.json', timeout=10) as f:
                    pfh = json.loads(f.read().decode())
                self.assertGreaterEqual(len(pfh.get('workcell_motion', {})), 9)
                self.assertGreaterEqual(len(pfh.get('handling_routes', {})), 1)
                def js_rt(x):
                    if isinstance(x, bool): return x
                    if isinstance(x, float) and x.is_integer(): return int(x)
                    if isinstance(x, list): return [js_rt(v) for v in x]
                    if isinstance(x, dict): return {k: js_rt(v) for k, v in x.items()}
                    return x
                for demo in ('v301_demo_classic.json', 'v301_demo_survey.json', 'v301_demo_pulseforge.json', 'v301_demo_pulseforge_handling.json'):
                    raw_d = json.loads((STATIC / demo).read_text(encoding='utf-8'))
                    unp = unpack(raw_d) if raw_d.get('format') == 'forgetwin-asset-package-1' else raw_d
                    validate(js_rt(unp))
            finally:
                srv.shutdown()
                srv.server_close()
                rt.close()
                th.join(3)


if __name__ == '__main__':
    unittest.main()
