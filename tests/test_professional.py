"""Regression and persistence coverage for 0.3 operator engineering features."""
from __future__ import annotations
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from industrial_twin.runtime import Runtime
from industrial_twin.workspace import DEFAULT_POSITIONS, validate_layout


class ProfessionalReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=str(Path(self.tmp.name)/'pilot.sqlite3')
        self.rt=Runtime(self.db,auto_start=False)

    def tearDown(self):
        self.rt.close()
        self.tmp.cleanup()

    def test_default_layout_is_valid(self):
        self.assertEqual(validate_layout(DEFAULT_POSITIONS)['hall1/cnc/cnc01'],[9.9,3.4,0.0])

    def test_layout_rejects_malformed_asset_set(self):
        with self.assertRaisesRegex(ValueError,'exactly'):
            validate_layout({'hall1/cnc/cnc01':[10,3,0]})

    def test_layout_rejects_non_numeric_and_nonfinite(self):
        import math
        for bad in (float('nan'),float('inf'),'3'):
            with self.subTest(bad=bad):
                bad_layout={k:list(v) for k,v in DEFAULT_POSITIONS.items()}
                bad_layout['hall1/agv/agv01'][0]=bad
                with self.assertRaises(ValueError):validate_layout(bad_layout)

    def test_layout_rejects_outside_hall(self):
        positions={k:list(v) for k,v in DEFAULT_POSITIONS.items()}
        positions['hall1/agv/agv01'][0]=0.1
        with self.assertRaisesRegex(ValueError,'outside'):
            validate_layout(positions)

    def test_layout_rejects_overlapping_footprints(self):
        positions={k:list(v) for k,v in DEFAULT_POSITIONS.items()}
        positions['hall1/agv/agv01']=[2.3,3,0]
        with self.assertRaisesRegex(ValueError,'Footprints conflict'):
            validate_layout(positions)

    def test_layout_cannot_change_z(self):
        positions={k:list(v) for k,v in DEFAULT_POSITIONS.items()}
        positions['hall1/agv/agv01'][2]=0.2
        with self.assertRaisesRegex(ValueError,'Z coordinate'):
            validate_layout(positions)

    def test_save_layout_increases_revision_and_updates_metadata(self):
        positions={k:list(v) for k,v in DEFAULT_POSITIONS.items()}
        positions['hall1/agv/agv01']=[3.1,8.7,0]
        changed=self.rt.save_layout(positions,0)
        self.assertEqual(changed['revision'],1)
        self.assertEqual(changed['positions']['hall1/agv/agv01'],[3.1,8.7,0.0])
        self.assertEqual(self.rt.metadata()['layout_revision'],1)
        self.assertEqual([a for a in self.rt.metadata()['assets']['assets'] if a['type']=='AGV'][0]['position'],[3.1,8.7,0.0])

    def test_layout_optimistic_lock_conflict(self):
        self.rt.save_layout(DEFAULT_POSITIONS,0)
        with self.assertRaisesRegex(ValueError,'revision conflict'):
            self.rt.save_layout(DEFAULT_POSITIONS,0)
        self.assertEqual(self.rt.layout()['revision'],1)

    def test_reset_layout_is_versioned(self):
        self.rt.save_layout(DEFAULT_POSITIONS,0)
        self.assertEqual(self.rt.reset_layout(1)['revision'],2)

    def test_layout_saved_across_restart(self):
        self.rt.save_layout(DEFAULT_POSITIONS,0)
        self.rt.close()
        self.rt=Runtime(self.db,auto_start=False)
        self.assertEqual(self.rt.layout()['revision'],1)

    def test_template_save_and_delete(self):
        scenario=self.rt.state()['scenario']
        template=self.rt.save_template('Baseline A','my test',scenario)
        self.assertEqual(len(self.rt.templates()['templates']),1)
        self.assertEqual(template['configuration'],scenario)
        self.rt.delete_template(template['template_id'])
        self.assertEqual(self.rt.templates()['templates'],[])

    def test_template_validation(self):
        with self.assertRaisesRegex(ValueError,'name'):
            self.rt.save_template('   ','',self.rt.state()['scenario'])
        with self.assertRaisesRegex(ValueError,'description'):
            self.rt.save_template('Valid','a'*241,self.rt.state()['scenario'])
        with self.assertRaisesRegex(ValueError,'integer'):
            self.rt.save_template('Valid','',{'cnc_process_s':1.4})

    def test_template_persists_across_restart(self):
        t=self.rt.save_template('Stored Run','',self.rt.state()['scenario'])
        self.rt.close();self.rt=Runtime(self.db,auto_start=False)
        self.assertEqual(self.rt.templates()['templates'][0]['template_id'],t['template_id'])

    def test_template_does_not_mutate_running_simulation(self):
        before=self.rt.state()
        self.rt.save_template('Only a copy','',{'cnc_process_s':4})
        after=self.rt.state()
        self.assertEqual(before['scenario'],after['scenario'])
        self.assertEqual(before['run_id'],after['run_id'])

    def test_note_added_with_virtual_timestamp(self):
        self.rt.action('advance',12)
        record=self.rt.add_note('Inspect upstream buffering','warning')
        self.assertEqual(record['at_s'],12)
        self.assertEqual(record['severity'],'warning')
        self.assertEqual(len(self.rt.notes()['notes']),1)

    def test_note_invalid_time_and_severity(self):
        for args in [dict(note='Test',severity='unavailable'),dict(note='Test',at_s=100),dict(note='')]:
            with self.subTest(args=args),self.assertRaises(ValueError):self.rt.add_note(**args)

    def test_note_delete(self):
        item=self.rt.add_note('Review test state')
        self.rt.delete_note(item['run_id'],item['note_id'])
        self.assertEqual(self.rt.notes()['notes'],[])

    def test_historical_run_notes_persist(self):
        rid=self.rt.state()['run_id']
        self.rt.add_note('Specific run record',run_id=rid)
        self.rt.action('reset')
        self.assertEqual(len(self.rt.notes(rid)['notes']),1)

    def test_comparison_rejects_duplicates(self):
        rid=self.rt.state()['run_id']
        with self.assertRaisesRegex(ValueError,'distinct'):
            self.rt.compare_runs([rid,rid])

    def test_comparison_of_two_recorded_runs(self):
        a=self.rt.state()['run_id']
        self.rt.action('advance',100)
        self.rt.action('reset')
        b=self.rt.state()['run_id']
        self.rt.action('advance',120)
        report=self.rt.compare_runs([a,b])
        self.assertEqual(len(report['runs']),2)
        self.assertFalse(report['comparable_horizons'])
        self.assertTrue(all(row['origin']=='SIMULATED' for row in report['runs']))

    def test_draft_study_does_not_change_current_scenario(self):
        old=self.rt.state()
        result=self.rt.study(180,{'cnc_process_s':18,'arrival_every_s':2})
        self.assertEqual(result['results'][0]['configuration']['cnc_process_s'],18)
        self.assertEqual(self.rt.state()['scenario'],old['scenario'])
        self.assertEqual(self.rt.state()['run_id'],old['run_id'])

    def test_evidence_archive_contains_verified_checksums(self):
        self.rt.action('advance',75)
        self.rt.add_note('Review source',severity='info')
        buffer=io.BytesIO(self.rt.export_evidence())
        with zipfile.ZipFile(buffer) as z:
            names=z.namelist()
            self.assertEqual(set(names),{'run_report.json','events.csv','notes.json','event_counts.json','manifest.json'})
            manifest=json.loads(z.read('manifest.json'))
            self.assertEqual(manifest['source_origin'],'SIMULATED')
            self.assertFalse(manifest['physical_evidence'])
            for name,meta in manifest['files'].items():
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),meta['sha256'])
            self.assertIn(b'Review source',z.read('notes.json'))
            self.assertIn(b'event_id',z.read('events.csv'))

    def test_evidence_older_run(self):
        rid=self.rt.state()['run_id']
        self.rt.action('advance',12)
        self.rt.action('reset')
        with zipfile.ZipFile(io.BytesIO(self.rt.export_evidence(rid))) as z:
            self.assertEqual(json.loads(z.read('manifest.json'))['run_id'],rid)


if __name__=='__main__': unittest.main()
