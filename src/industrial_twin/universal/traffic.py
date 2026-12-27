"""Opt-in, conservative v2.11 workforce travel and exclusive corridor occupancy.

Distances and speed are user assumptions. These are *not* validated swept paths,
traffic controls, safe separation, robot motion, or physical plant certification.
Nothing is inferred automatically from a visual path or a worker animation.
"""
from collections import defaultdict
import heapq
import math
from .layout_audit import geometry_stamp
from .project import num


def _need(ok, message):
    if not ok:
        raise ValueError('v2.11 operational movement: '+message)


def distance(points):
    return sum(math.hypot(b[0]-a[0], b[1]-a[1]) for a,b in zip(points,points[1:]))


def validate_traffic(p, maps):
    paths={x['id']:x for x in p.get('layout_paths',[])}
    for key in ('workforce_travel','traffic_control'):
        obj=p.get(key,{})
        _need(isinstance(obj,dict) and len(obj)<=len(maps['plants']), 'invalid '+key+' register')
    for pid,policy in p.get('workforce_travel',{}).items():
        _need(pid in maps['plants'] and isinstance(policy,dict) and set(policy)=={'speed_m_min','home_stations','links'},'invalid workforce travel policy')
        roster={r['id']:r for r in p.get('worker_rosters',{}).get(pid,[])}
        _need(bool(roster) and num(policy['speed_m_min'],0.1,300), 'named roster and finite positive worker speed required')
        homes=policy['home_stations']; links=policy['links']
        _need(isinstance(homes,dict) and set(homes)==set(roster) and all(isinstance(v,str) and v in maps['stations'] and maps['stations'][v]['plant']==pid for v in homes.values()),'every named worker needs a home operation in the same plant')
        _need(isinstance(links,list) and 1<=len(links)<=100, 'define 1–100 explicit station-to-station pedestrian links')
        edges=set(); graph=defaultdict(set)
        for row in links:
            _need(isinstance(row,dict) and set(row)=={'from','to','path_id'},'invalid workforce path-link fields')
            a,b,rid=row['from'],row['to'],row['path_id'];path=paths.get(rid)
            _need(a!=b and a in maps['stations'] and b in maps['stations'] and maps['stations'][a]['plant']==pid and maps['stations'][b]['plant']==pid,'worker link stations must be different operations in the same plant')
            _need(path is not None and path['kind']=='pedestrian' and path['plant']==pid and path['source_geometry_sha256']==geometry_stamp(p,pid),'worker link requires a current, explicitly reviewed pedestrian corridor')
            pair=tuple(sorted((a,b)))
            _need(pair not in edges,'duplicate worker station link')
            edges.add(pair); graph[a].add(b); graph[b].add(a)
        for wid,worker in roster.items():
            allowed={sid for sid,st in maps['stations'].items() if st['plant']==pid and ('*' in worker['skills'] or sid in worker['skills'])}
            reached={homes[wid]}; pending=[homes[wid]]
            while pending:
                for neighbor in graph[pending.pop()]-reached:
                    reached.add(neighbor);pending.append(neighbor)
            _need(allowed<=reached,'all qualified worker stations must be connected to their home by reviewed links: '+wid)
    for pid,policy in p.get('traffic_control',{}).items():
        _need(pid in maps['plants'] and isinstance(policy,dict) and set(policy)=={'station_paths','conflict_groups','headway_min'},'invalid traffic policy')
        _need(num(policy['headway_min'],0,120,True),'traffic headway must be an integer 0–120 minutes')
        rules=policy['station_paths']; groups=policy['conflict_groups']
        _need(isinstance(rules,dict) and 1<=len(rules)<=100,'traffic control needs handled station-path bindings')
        handle=p.get('local_handling',{}).get(pid,{}).get('stations',[])
        for sid,rid in rules.items():
            path=paths.get(rid)
            _need(sid in handle and sid in p.get('handling_routes',{}) and path is not None and path['plant']==pid and path['kind'] in ('forklift','agv','manual_cart') and path['source_geometry_sha256']==geometry_stamp(p,pid),'station must have a named handled waypoint mission and a current, reviewed vehicle corridor')
            mission=p['handling_routes'][sid]['waypoints']
            authored=path['waypoints']
            _need(authored==mission or authored==list(reversed(mission)),
                  'reserved corridor waypoints must match the named carrier mission (forward or reverse); edit and review both sources together')
        _need(isinstance(groups,list) and len(groups)<=100,'invalid crossing group register')
        seen=set()
        for group in groups:
            _need(isinstance(group,list) and 2<=len(group)<=30 and all(isinstance(x,str) and x in rules.values() for x in group) and len(group)==len(set(group)),'crossing group must list two or more mapped corridors')
            signature=tuple(sorted(group));_need(signature not in seen,'duplicate crossing group');seen.add(signature)
    return True


def path_for_worker(policy, paths, start, end, include_links=False):
    """Deterministic shortest route on declared links; returns points & length.

    This is graph-distance on user-authored waypoints, not safe navigation.
    """
    if start==end:return ([],0.0,[]) if include_links else ([],0.0)
    graph=defaultdict(list)
    for item in policy['links']:
        path=paths[item['path_id']]['waypoints'];a,b=item['from'],item['to'];weight=distance(path)
        graph[a].append((b,weight,path,item['path_id']))
        graph[b].append((a,weight,list(reversed(path)),item['path_id']))
    q=[(0.0,start,[])];seen=set()
    while q:
        length,node,steps=heapq.heappop(q)
        if node in seen:continue
        if node==end:
            pts=[]
            for segment,link_id in steps:pts.extend(segment if not pts else segment[1:])
            return (pts,length,[link_id for _,link_id in steps]) if include_links else (pts,length)
        seen.add(node)
        for nxt,cost,points,link_id in sorted(graph[node],key=lambda row:(row[0],row[3])):
            if nxt not in seen:heapq.heappush(q,(length+cost,nxt,steps+[(points,link_id)]))
    return ([],float('inf'),[]) if include_links else ([],float('inf'))


def traffic_keys(policy,sid):
    rid=policy['station_paths'].get(sid)
    if rid is None:return ()
    return ('corridor:'+rid,)+(tuple('crossing:'+str(i) for i,g in enumerate(policy['conflict_groups']) if rid in g))


def _segment_gap(pt,waypoints):
    """Distance from authored crossing marker to nearest segment (not swept geometry)."""
    def gap(a,b):
        dx=b[0]-a[0];dz=b[1]-a[1];d=dx*dx+dz*dz
        u=max(0,min(1,((pt[0]-a[0])*dx+(pt[1]-a[1])*dz)/d)) if d else 0
        return math.hypot(pt[0]-a[0]-u*dx,pt[1]-a[1]-u*dz)
    return min(gap(a,b) for a,b in zip(waypoints,waypoints[1:]))

def validate_mixed_crossings(p,maps):
    """Explicitly reviewed intersections between one pedestrian and one vehicle path.

    A coarse static geometry test prevents arbitrary distant marker bindings; this
    is NOT swept volume, speed-dependent risk, signage, or safety verification.
    """
    groups=p.get('mixed_crossings',{})
    _need(isinstance(groups,dict) and len(groups)<=len(maps['plants']),'mixed crossings register must be plant-indexed')
    paths={row['id']:row for row in p.get('layout_paths',[])}
    for pid,rows in groups.items():
        _need(pid in maps['plants'] and isinstance(rows,list) and 1<=len(rows)<=80,'mixed crossings require a known plant and 1–80 authored points')
        worker=p.get('workforce_travel',{}).get(pid);traffic=p.get('traffic_control',{}).get(pid)
        _need(worker is not None and traffic is not None,'mixed crossings require both enabled worker travel and vehicle traffic policies')
        walk_ids={x['path_id'] for x in worker['links']};drive_ids=set(traffic['station_paths'].values());seen=set()
        hall=maps['plants'][pid];stamp=geometry_stamp(p,pid)
        for row in rows:
            _need(isinstance(row,dict) and set(row)=={'id','pedestrian_path','vehicle_path','headway_min','marker'},'mixed crossing record fields invalid')
            name=row['id'];_need(isinstance(name,str) and name.isascii() and 1<=len(name)<=40 and all(c.isalnum() or c in '_-.' for c in name) and name not in seen,'invalid/duplicate mixed crossing id')
            seen.add(name)
            _need(num(row['headway_min'],0,120,True),'crossing headway must be a whole number 0–120 minutes')
            ped=paths.get(row['pedestrian_path']);veh=paths.get(row['vehicle_path'])
            _need(ped is not None and veh is not None and ped['id'] in walk_ids and veh['id'] in drive_ids and ped['plant']==pid and veh['plant']==pid and ped['kind']=='pedestrian' and veh['kind'] in ('forklift','agv','manual_cart') and ped['source_geometry_sha256']==stamp and veh['source_geometry_sha256']==stamp,'crossing must bind current reviewed pedestrian and vehicle paths used by the active simulation')
            pt=row['marker']
            _need(isinstance(pt,list) and len(pt)==2 and all(num(v,-100000,100000) for v in pt) and -hall['width']/2<=pt[0]<=hall['width']/2 and -hall['depth']/2<=pt[1]<=hall['depth']/2,'crossing marker must be within the plant in hall-centred metres')
            _need(_segment_gap(pt,ped['waypoints'])<=max(0.75,ped['width_m']/2+0.5) and _segment_gap(pt,veh['waypoints'])<=max(0.75,veh['width_m']/2+0.5),'crossing marker must be near BOTH declared corridor centerlines; review the layout')
    return True

def pedestrian_crossing_keys(groups,route_ids,pid):
    return tuple('mixed:'+pid+':'+x['id'] for x in groups.get(pid,[]) if x['pedestrian_path'] in route_ids)

def vehicle_crossing_keys(groups,rid,pid):
    return tuple('mixed:'+pid+':'+x['id'] for x in groups.get(pid,[]) if x['vehicle_path']==rid)
