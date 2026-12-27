"""Export editable Foodworks plant parameters into the Godot 4 project.
Offline data contract. Never issues commands to physical equipment.
"""
import argparse, json, os, tempfile, copy
from pathlib import Path
from industrial_twin.fries_factory import FriesWorkspace,STAGES
from industrial_twin.fleet_v06 import virtual_factory_route

ROOT=Path(__file__).resolve().parent.parent
DEFAULT_DEST=ROOT/'godot_factory'/'data'/'factory_profile.json'
DEFAULT_DB=Path.home()/'.industrial_twin'/'pilot.sqlite3'

def build_profile(scene):
 c=scene['config'];out={'schema_version':'forgetwin-godot-factory-v1',
   'origin':'SIMULATED','plant':'Fictional Frozen French Fries Factory',
   'units':'metres, kg, seconds, Celsius',
   'source_revision':scene.get('revision',0),
   'stages':[],
   'config':{'forklift_speed_mps':c['forklift_speed_mps'],
      'conveyor_speed_mps':c['conveyor_speed_mps'],
      'belt_length_m':3.7,
      'belt_width_m':c['belt_width_m'],
      'fryer_target_c':c['targets_c']['fryer'],
      'workforce_total':sum(c['workers'].values())+sum(c['support_workers'].values())},
   'fleet_paths_world':[[[x-30,z-16] for x,z in row['path']] for row in virtual_factory_route()['plans']],
   'limitations':['Not actual manufacturer CAD','Thermal PID and staff coefficients uncalibrated',
      'Forklift path reservation is synthetic and not certified','No physical-machine commands']}
 for sid,label,category,capacity,staff,loss,details in STAGES:
  pose=c['layout'][sid]
  out['stages'].append({'id':sid,'label':label,'kind':category,
     'position_m':[pose['x'],pose['z']],'yaw_deg':pose['yaw'],
     'capacity_kg_h':capacity,'workers':c['workers'][sid]})
 return out

def export(db:Path=DEFAULT_DB,dest:Path=DEFAULT_DEST):
 source=FriesWorkspace(str(db)).scene()
 profile=build_profile(source)
 dest.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(prefix='.profile_',dir=dest.parent,suffix='.json')
 try:
  with os.fdopen(fd,'w',encoding='utf-8') as f:
   json.dump(profile,f,indent=2)
   f.flush();os.fsync(f.fileno())
  os.replace(tmp,dest)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
 return profile

def main():
 parser=argparse.ArgumentParser(description='Export synthetic Foodworks configuration into Godot project JSON')
 parser.add_argument('--db',type=Path,default=DEFAULT_DB)
 parser.add_argument('--dest',type=Path,default=DEFAULT_DEST)
 args=parser.parse_args()
 d=export(args.db,args.dest)
 print(f"Godot profile exported: {args.dest} ({len(d['stages'])} original stations).\n"
       'Open the project in Godot. If a previous native layout was saved to Godot user://,\n'
       'that file takes precedence until reset/removed. No physical device control.')
if __name__=='__main__':main()
