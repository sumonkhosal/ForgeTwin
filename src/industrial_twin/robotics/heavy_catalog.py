"""Reference high-payload robots: not official manufacturer CAD or kinematics."""
import json
from importlib import resources

def catalog():
    return json.loads(resources.files('industrial_twin').joinpath('static','heavy_robot_catalog_v017.json').read_text())

def model(mid):
    for x in catalog()['models']:
        if mid==x['id']:return x
    raise ValueError('Unknown industrial robot model')
