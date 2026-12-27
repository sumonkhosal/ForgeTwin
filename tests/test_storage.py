import tempfile
from pathlib import Path
import unittest
from industrial_twin.simulation import Plant
from industrial_twin.storage import EventStore


class EventStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=EventStore(Path(self.temp.name)/'events.db')
    def tearDown(self):
        self.db.close();self.temp.cleanup()
    def test_insert_and_dedupe(self):
        p=Plant('storage');p.step(12);events=p.take_events()
        n=self.db.append(events)
        self.assertEqual(n,len(events))
        self.assertEqual(self.db.append(events),0)
        self.assertEqual(self.db.event_count('storage'),n)
    def test_replay_tick(self):
        p=Plant('storage');self.db.append(p.take_events());p.step(80);self.db.append(p.take_events())
        r=self.db.replay('storage',65)
        self.assertEqual(r['state']['virtual_time_s'],65)
        self.assertEqual(r['state']['origin'],'SIMULATED')
    def test_replay_upper_bounds(self):
        p=Plant('storage');self.db.append(p.take_events());p.step(14);self.db.append(p.take_events())
        self.assertEqual(self.db.replay('storage',1000)['state']['virtual_time_s'],14)
    def test_missing_run(self):
        self.assertIsNone(self.db.replay('missing',3))
        self.assertEqual(self.db.event_count('missing'),0)
    def test_events_sorted(self):
        p=Plant('storage');p.step(26);self.db.append(p.take_events())
        items=self.db.events('storage',limit=100)
        self.assertTrue(items)
        self.assertTrue(all(item['event_type']!='SNAPSHOT' for item in items))
        self.assertEqual([x['seq'] for x in items],sorted(x['seq'] for x in items))
    def test_persists_between_connections(self):
        path=Path(self.temp.name)/'events.db'
        p=Plant('persist');p.step(23);self.db.append(p.take_events());n=self.db.event_count('persist')
        other=EventStore(path)
        try:
            self.assertEqual(other.event_count('persist'),n)
            self.assertEqual(other.max_tick('persist'),23)
        finally:other.close()
    def test_runs_list(self):
        a=Plant('a');b=Plant('b');self.db.append(a.take_events());self.db.append(b.take_events())
        self.assertEqual({r['run_id'] for r in self.db.runs()},{'a','b'})
    def test_negative_replay(self):
        with self.assertRaises(ValueError):self.db.replay('t',-1)
    def test_invalid_events_range(self):
        with self.assertRaises(ValueError):self.db.events('a',limit=0)
        with self.assertRaises(ValueError):self.db.events('a',after_seq=-1)

if __name__=='__main__':unittest.main()
