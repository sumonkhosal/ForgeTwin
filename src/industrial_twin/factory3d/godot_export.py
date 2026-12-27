"""Export a versioned, deterministic *visual-only* Godot 4 factory motion file.

No GDScript execution, robot controller output, or hardware interface is
included. World positions are transformed once from station Z-up to Godot Y-up.
"""
from __future__ import annotations
import hashlib
import json
from .interference import _read_motion

SCHEMA='forgetwin-godot-factory-motion-v047-1'


def export_godot_motion(raw):
    if not isinstance(raw,dict):raise ValueError('Expected Godot export request')
    motion=raw.get('motion')
    duration,origin,clean=_read_motion(motion)
    # Use the same explicit transform as the browser, including the origin.
    # x, z, -y is a coordinate convention change, not a new kinematic model.
    def convert(v):return [round(origin[0]+v[0],7),round(origin[1]+v[2],7),round(origin[2]-v[1],7)]
    tracks=[]
    for tr,source in zip(clean,motion['tracks']):
        if len(tr['samples'])>12000:raise ValueError('Motion exceeds portable frame limit')
        rows=[]
        for (_,p),sm in zip(tr['samples'],source['samples']):
            row={'t_s':round(sm['t_s'],6),'link_points_godot_m':[convert(x) for x in p],
                 'tcp_godot_m':convert(sm['tcp_m'])}
            if sm.get('base_m') is not None:row['base_godot_m']=convert(sm['base_m'])
            rows.append(row)
        tracks.append({'id':tr['id'],'robot_id':tr['robot_id'],'kind':source['kind'],
                       'start_s':tr['start_s'],'end_s':tr['end_s'],
                       'review_status':source.get('review_status','REVIEW_REQUIRED'),'samples':rows})
    src=hashlib.sha256(json.dumps(motion,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return {'schema_version':SCHEMA,'source_schema_version':motion['schema_version'],
            'source_sha256':motion.get('source_sha256'),'evidence_sha256':src,'origin':'SIMULATED',
            'coordinate_system':'RIGHT_HANDED_GODOT_Y_UP_METRES',
            'transform_rule':'godot=[origin_x+station_x, origin_y+station_z, origin_z-station_y]',
            'duration_s':duration,'tracks':tracks,'hardware_output':False,'machine_approved':False,
            'verified_in_godot':False,
            'warnings':['Portable visual playback only; no controller-grade time sync or safety checks.',
             'Same time in browser and Godot yields same input sampled motion; exact rendering parity requires desktop verification.',
             'Articulated geometry is a segment/sphere proxy, not imported manufacturer joint meshes.']}
