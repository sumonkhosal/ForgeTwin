"""Job-time visual attachments. This is a bounded illustration format, not a controller or IK model."""
import re


def validate_motion_profiles(p):
    from .project import num
    profiles = p.get('motion_profiles', {})
    if not isinstance(profiles, dict) or len(profiles) > 250:
        raise ValueError('Invalid visual motion register')
    total = 0
    for pid, rows in profiles.items():
        assets = {a['id']: a for a in p.get('geometry', {}).get(pid, {}).get('assets', [])}
        if not isinstance(rows, list) or len(rows) > 100 or not assets:
            raise ValueError('Visual motion requires existing hall geometry; maximum 100 attachments per hall')
        total += len(rows)
        if total > 1000:
            raise ValueError('Visual motion project budget exceeded')
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or set(row) != {'id','asset','axis','travel','cycles','x','y','z','width','depth','height'}:
                raise ValueError('Invalid visual attachment fields')
            key, aid, axis = row['id'], row['asset'], row['axis']
            if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key) or key in seen:
                raise ValueError('Invalid or duplicate attachment ID')
            seen.add(key)
            if not isinstance(aid, str) or aid not in assets or assets[aid]['type'] in ('roof_panel','wall','fence','column','aisle_marker'):
                raise ValueError('Visual attachment requires a nonstructural existing asset')
            if axis not in ('x','y','z','yaw') or not num(row['travel'], -360 if axis == 'yaw' else -20, 360 if axis == 'yaw' else 20) or not num(row['cycles'],1,20,True):
                raise ValueError('Invalid visual motion axis, travel or cycles')
            if not all(num(row[k], *bounds) for k,bounds in {'x':(-100,100),'z':(-100,100),'y':(0,30),'width':(.02,20),'depth':(.02,20),'height':(.02,20)}.items()):
                raise ValueError('Invalid visual attachment dimensions/offsets')
            if axis=='y' and row['y']+min(0,row['travel']) < 0:
                raise ValueError('Visual attachment would move below the floor')
    return profiles
