"""ForgeTwin v0.10 reference-equipment CAD generator.

New original reference-informed assemblies; no OEM CAD is embedded.
Units in mm for STEP, metres for GLB. License: MIT (code and original assets).
The mechanical details are visual approximation and not engineering drawings.
"""
from __future__ import annotations
import math, json, csv, hashlib
from pathlib import Path
from dataclasses import dataclass
import numpy as np
import cadquery as cq
import trimesh
from trimesh.visual.material import PBRMaterial

ROOT = Path(__file__).resolve().parents[1] / 'assets'
PALETTE={
    'white':(0.83,0.87,0.88,1), 'light':(0.68,0.73,0.76,1),
    'silver':(0.56,0.61,0.64,1), 'steel':(0.37,0.43,0.47,1),
    'dark':(0.12,0.16,0.19,1),'black':(0.045,0.06,0.07,1),
    'floor':(0.19,0.23,0.25,1), 'blue':(0.30,0.57,0.69,1),
    'cyan':(0.18,0.46,0.58,0.48), 'glass':(0.18,0.27,0.34,0.35),
    'orange':(0.91,0.48,0.12,1),'yellow':(0.94,0.71,0.16,1),
    'red':(0.75,0.18,0.14,1), 'green':(0.19,0.64,0.35,1),
    'rubber':(0.12,0.14,0.16,1), 'metal':(0.67,0.70,0.71,1),
    'brass':(0.67,0.51,0.23,1), 'belt':(0.10,0.13,0.16,1),
    'card':(0.75,0.58,0.35,1)
}
@dataclass
class Part:
    name: str
    shape: cq.Shape
    material: str
    group: str = 'static'
class Model:
    def __init__(self,slug,title):
        self.slug=slug; self.title=title; self.parts=[];self.docs={}
    def add(self, name,shape,mat='silver',group='static'):
        self.parts.append(Part(name, shape if isinstance(shape,cq.Shape) else shape.val(), mat, group))
    def bounds(self):
        vs=[p.shape.BoundingBox() for p in self.parts]
        return [round(min(x.xmin for x in vs),1), round(min(x.ymin for x in vs),1),round(min(x.zmin for x in vs),1),round(max(x.xmax for x in vs),1),round(max(x.ymax for x in vs),1),round(max(x.zmax for x in vs),1)]
    def save(self):
        ass=cq.Assembly(name=self.slug)
        for p in self.parts:
            rgba=PALETTE[p.material]
            ass.add(p.shape,name=p.name,color=cq.Color(*rgba))
        st=ROOT/'step'/f'{self.slug}.step'
        ass.save(str(st),exportType='STEP',mode='default')
        scene=trimesh.Scene()
        triangles=0
        for p in self.parts:
            vertices,faces=p.shape.tessellate(tolerance=1.7,angularTolerance=0.19)
            if not faces: continue
            mesh=trimesh.Trimesh(vertices=np.array([[v.x/1000,v.y/1000,v.z/1000] for v in vertices]),faces=faces,process=False)
            rgba=PALETTE[p.material]; col=tuple(int(round(255*x)) for x in rgba)
            mesh.visual.material = PBRMaterial(baseColorFactor=col, metallicFactor=0.22 if p.material in ('silver','steel','metal','dark','brass') else 0.02, roughnessFactor=.43, doubleSided=True, alphaMode='BLEND' if col[-1]<255 else 'OPAQUE')
            scene.add_geometry(mesh,node_name=p.name,geom_name=p.name)
            triangles+=len(mesh.faces)
        gp=ROOT/'glb'/f'{self.slug}.glb';gp.write_bytes(scene.export(file_type='glb'))
        dat=dict(slug=self.slug,title=self.title,units_step='millimetres',units_glb='metres',bounds_mm=self.bounds(),parts=len(self.parts),triangles_glb=triangles,
            components=[dict(name=p.name,group=p.group,material=p.material,volume_mm3=round(p.shape.Volume(),1)) for p in self.parts],
            caveats=['Original independently modeled visual engineering study, not OEM CAD','Exterior fine details approximate unless explicitly specified','Not a validated collision, dynamic, safety or machine manufacturing model'],**self.docs)
        (ROOT/'meta'/f'{self.slug}.json').write_text(json.dumps(dat,indent=2),encoding='utf-8')
        print(self.slug, 'parts',len(self.parts),'triangles',triangles,'stepMB',round(st.stat().st_size/1e6,2),'glbMB',round(gp.stat().st_size/1e6,2),flush=True)
        return dat

def box(c,s,fillet=0):
    w=cq.Workplane('XY').box(*[float(v) for v in s]).translate(tuple(c))
    if fillet:
        try:w=w.edges().fillet(fillet)
        except Exception:pass
    return w.val()

def cylinder(p,axis,r,length):
    axis=np.asarray(axis,dtype=float);axis=axis/(np.linalg.norm(axis) or 1)
    return cq.Solid.makeCylinder(float(r),float(length),cq.Vector(*p),cq.Vector(*axis))

def tube(p,axis,outer,inner,length):
    return cylinder(p,axis,outer,length).cut(cylinder(p,axis,inner,length))

def cone(p,axis,r1,r2,length):
    axis=np.asarray(axis,dtype=float);axis/=np.linalg.norm(axis)
    return cq.Solid.makeCone(float(r1),float(r2),float(length),cq.Vector(*p),cq.Vector(*axis))

def rod(a,b,r):
    a=np.array(a,dtype=float);b=np.array(b,dtype=float)
    v=b-a; return cylinder(a,v,r,np.linalg.norm(v))

def collar(m,name,p,axis,r,width,mat='dark',group='static'):
    m.add(name,cylinder(np.array(p)-np.array(axis)*width/2,axis,r,width),mat,group)

def cnc_model():
    m=Model('cnc_vertical_reference','High-detail vertical CNC reference cell (VF-2-class, independent exterior)')
    m.docs.update(reference=['https://www.haascnc.com/machines/vertical-mills/vf-series/models/small/vf-2.html'],
    documented_parameters={'x_travel_mm':762,'y_travel_mm':406,'z_travel_mm':508},
    modeled_envelope_mm=[2480,2250,2700],
    accuracy={'travel':'manufacturer published','enclosure':'independent design approximation','internals':'functional layout not validated'},
    moving_groups=['x_y_table','z_spindle','door_left','door_right','toolcarousel'])
    # substantial cast base and chip pan
    m.add('01_Grounded_Cast_Bed',box((0,0,190),(2300,2160,380),44),'steel')
    m.add('02_Chip_Containment_Pan',box((0,0,415),(2060,1940,80),16),'dark')
    for ix in [-920,920]:
      for iy in [-850,850]:
        m.add(f'Bed_leveling_mount_{ix}_{iy}',cylinder((ix,iy,0),(0,0,1),71,45),'black')
        m.add(f'Mount_washer_{ix}_{iy}',tube((ix,iy,40),(0,0,1),77,38,8),'metal')
    # machine structural Z column and internal rails
    m.add('03_Main_Z_Column',box((0,820,1425),(780,460,1740),45),'steel')
    m.add('04_Column_Machined_Face',box((0,544,1500),(530,78,1430),12),'silver')
    for x in (-215,215):
        m.add(f'Z_linear_guide_{x}',box((x,495,1510),(31,49,1370),4),'metal')
        for z in (930,1420,1920):
            m.add(f'Z_guide_carriage_{x}_{z}',box((x,460,z),(104,95,125),7),'dark')
    m.add('Z_ball_screw',cylinder((0,463,830),(0,0,1),17,1380),'metal')
    m.add('Z_ball_screw_nut',cylinder((0,463,1420),(0,0,1),44,102),'brass')
    m.add('Z_servo_drive',box((0,464,2190),(230,220,200),18),'dark')
    m.add('Z_servo_encoder_ring',cylinder((0,465,2300),(0,0,1),64,48),'silver')
    # Y saddle and X travel carriage
    m.add('Y_cross_slide',box((0,-50,610),(1200,780,170),20),'steel','x_y_table')
    for x in (-420,420):
        m.add(f'X_rail_{x}',box((0,-50,704),(1175,34,24),3),'metal','x_y_table')
    m.add('X_axis_ball_screw',cylinder((-560,-50,750),(1,0,0),15,1140),'metal','x_y_table')
    m.add('X_servo',box((630,-50,749),(190,115,120),13),'dark','x_y_table')
    # slotted table and vice
    m.add('Machined_Table_Body',box((0,-110,827),(1050,410,125),11),'metal','x_y_table')
    for y in [-235,-110,15]:
        m.add(f'T_slot_dark_recess_{y}',box((0,y,891),(1015,26,7)),'dark','x_y_table')
        m.add(f'T_slot_center_insert_{y}',box((0,y,894),(1012,10,3)),'silver','x_y_table')
    m.add('Machine_Vise_Fixed_Jaw',box((-240,-110,978),(95,290,102),3),'steel','x_y_table')
    m.add('Machine_Vise_Movable_Jaw',box((155,-110,978),(95,290,102),3),'steel','x_y_table')
    m.add('Vise_Lead_Screw',cylinder((-182,-110,968),(1,0,0),16,290),'metal','x_y_table')
    m.add('Sample_CNC_Workpiece',box((-45,-110,984),(225,170,115),6),'brass','x_y_table')
    # moving Z head, spindle and BT-like tool holder, coolant nozzles
    m.add('Z_Spindle_Carriage',box((0,335,1550),(465,430,640),37),'light','z_spindle')
    m.add('Head_Front_Cowl',box((0,65,1575),(380,235,410),42),'white','z_spindle')
    m.add('Spindle_Bearing_Housing',cylinder((0,0,1218),(0,0,1),115,360),'steel','z_spindle')
    m.add('Spindle_Nose',cone((0,0,1160),(0,0,1),58,94,88),'metal','z_spindle')
    m.add('Toolholder_Cone',cone((0,0,1060),(0,0,1),23,50,108),'dark','z_spindle')
    m.add('Cutting_End_Mill',cylinder((0,0,975),(0,0,1),14,88),'metal','z_spindle')
    for a in [-65,65]:
        m.add(f'Blue_coolant_nozzle_{a}',rod((a,65,1320),(a*.5,10,1110),16),'blue','z_spindle')
        m.add(f'Coolant_jet_tip_{a}',cone((a*.5,10,1080),(0,0,1),10,18,45),'metal','z_spindle')
    # 16 station horizontal automatic tool changer, interior visible
    m.add('ATC_turret_mount',box((-780,720,1900),(330,370,390),30),'dark')
    m.add('ATC_turret_wheel',cylinder((-780,720,2110),(0,0,1),255,55),'steel','toolcarousel')
    for j in range(16):
        a=j*2*math.pi/16; x=-780+212*math.cos(a);y=720+212*math.sin(a)
        m.add(f'ATC_socket_{j:02d}',cylinder((x,y,2040),(0,0,1),31,67),'dark','toolcarousel')
        m.add(f'ATC_tool_{j:02d}',cone((x,y,1960),(0,0,1),16,24,90),'metal','toolcarousel')
    # back & left/right structural skin, canopy and ventilation
    m.add('Enclosure_back',box((0,1080,1425),(2300,85,1830),10),'white')
    for side in [-1,1]:
        m.add(f'Enclosure_sidewall_{side}',box((side*1195,0,1430),(85,2160,1810),12),'white')
        m.add(f'Side_access_panel_{side}',box((side*1239,410,1300),(13,640,750),8),'light')
        for y in (170,650):
            for z in (1000,1400):
                m.add(f'Side_panel_screw_{side}_{y}_{z}',cylinder((side*1251,y,z),(side,0,0),11,13),'dark')
    m.add('Canopy_roof',box((0,0,2430),(2350,2210,132),9),'white')
    m.add('Enclosure_front_header',box((0,-1125,2275),(2350,90,290),6),'white')
    m.add('Front_left_fixed_panel',box((-1045,-1123,1390),(260,72,1580),9),'white')
    m.add('Front_right_fixed_panel',box((1045,-1123,1390),(260,72,1580),9),'white')
    m.add('Top_beacon',cylinder((980,-875,2500),(0,0,1),40,124),'orange')
    m.add('Beacon_base',cylinder((980,-875,2480),(0,0,1),49,23),'dark')
    # elegant double sliding doors - visible mullions, glazing
    for side,name in [(-1,'left'),(1,'right')]:
        cx=side*418;group=f'door_{name}'
        m.add(f'Folding_Door_Underpanel_{name}',box((cx,-1173,885),(805,43,510),5),'light',group)
        m.add(f'Folding_Door_Window_{name}',box((cx,-1180,1575),(747,17,870),6),'glass',group)
        for xo in (-405,405):
            m.add(f'Door_vertical_stile_{name}_{xo}',box((cx+xo,-1186,1500),(44,48,1460),8),'steel',group)
        for z in (1130,2018):
            m.add(f'Door_horizontal_stile_{name}_{z}',box((cx,-1186,z),(850,48,46),5),'steel',group)
        m.add(f'Door_handle_{name}',cylinder((cx-side*295,-1225,1460),(0,0,1),19,290),'metal',group)
        m.add(f'Door_latch_{name}',box((cx-side*295,-1235,1450),(110,28,45),9),'dark',group)
    m.add('Door_overhead_linear_track',box((0,-1210,2074),(1940,52,58),7),'metal')
    m.add('Door_lower_track',box((0,-1210,638),(1940,52,25),4),'steel')
    # operator control console at front right, angled looking pad
    m.add('Control_pendant_support',box((1460,-1030,1460),(90,130,950),15),'dark')
    m.add('Control_pendant_head',box((1450,-1180,1730),(470,185,680),18),'light')
    m.add('HMI_dark_glass',box((1450,-1280,1840),(369,10,240),5),'black')
    m.add('HMI_display',box((1450,-1287,1840),(331,5,211),2),'blue')
    for i in range(4):
        for j in range(7):
            m.add(f'Operator_key_{i}_{j}',box((1300+j*46,-1290,1625-i*42),(31,9,25),2),'dark')
    for i in range(3):
        m.add(f'Operator_selector_{i}',cylinder((1335+i*115,-1300,1380),(0,-1,0),23,13),'silver')
    m.add('Emergency_stop_red',cylinder((1305,-1315,1440),(0,-1,0),39,38),'red')
    m.add('Coolant_Tank_Door',box((-900,-1115,245),(460,24,235),5),'light')
    m.add('Coolant_Tank_Grip',box((-900,-1150,245),(120,34,20),3),'metal')
    for i in range(10):
       m.add(f'Right_rear_vent_{i}',box((1210,550+i*48,2010),(16,30,14),1),'dark')
    return m

DH=[(0.0,180.7,math.pi/2),(-612.7,0,0),(-571.55,0,0),(0,174.15,math.pi/2),(0,119.85,-math.pi/2),(0,116.55,0)]

def fk(q):
    assert len(q)==6
    t=np.eye(4);result=[t.copy()]
    for theta,(a,d,alpha) in zip(q,DH):
        c,s=math.cos(theta),math.sin(theta); ca,sa=math.cos(alpha),math.sin(alpha)
        A=np.array([[c,-s*ca,s*sa,a*c],[s,c*ca,-c*sa,a*s],[0,sa,ca,d],[0,0,0,1]])
        t=t@A;result.append(t.copy())
    return result

def cb_model(q=None,slug='cobot_ur10e_reference'):
    m=Model(slug,'UR10e-class articulated cobot visual study (independently modeled)')
    q=q or [0,-math.pi/2,math.pi/2,-math.pi/2,math.pi/2,0]
    frames=fk(q); centers=[T[:3,3]+np.array([0,0,820]) for T in frames]
    m.docs.update(reference=['https://www.universal-robots.com/manuals/EN/HTML/SW10_12/Content/prod-usr-man/complianceUR10e/H_g5_sections/appendix_g5/tech_spec_sheet.htm','https://www.universal-robots.com/br/developer/hardware-and-motion/robot-motion-dh-parameters/'],
    documented_parameters={'reach_mm':1300,'mounting_footprint_diameter_mm':190,'axes':6,'dh_a_mm':[v[0] for v in DH], 'dh_d_mm':[v[1] for v in DH], 'dh_alpha_rad':[v[2] for v in DH]},
    home_q_rad=q,position_xyz_mm=[np.round(x,3).tolist() for x in centers],
    accuracy={'dh_parameters':'manufacturer published','link_outer_shapes':'visual approximation','joint_motion':'FK demonstrator only; no collision/dynamic validation'},
    joint_groups=[f'joint_{i}' for i in range(1,7)])
    # pedestal sized to display on factory floor
    m.add('01_Foot_Plate',box((0,0,28),(430,430,56),12),'steel')
    for x in (-175,175):
      for y in (-175,175):
        m.add(f'Ground_anchor_{x}_{y}',tube((x,y,60),(0,0,1),16,8,14),'metal')
    m.add('02_Robot_Pedestal_Tube',tube((0,0,83),(0,0,1),145,130,680),'dark')
    m.add('03_Pedestal_Adapter_Flange',cylinder((0,0,761),(0,0,1),112,35),'metal')
    m.add('04_Mounting_Base_Cylinder',cylinder((0,0,793),(0,0,1),95,112),'dark','joint_1')
    m.add('05_Mounting_Base_Silver_Ring',tube((0,0,808),(0,0,1),97,87,19),'metal','joint_1')
    for i in range(8):
       a=2*math.pi*i/8
       m.add(f'Mounting_ring_bolt_{i}',cylinder((91*math.cos(a),91*math.sin(a),808),(0,0,1),7.5,15),'silver','joint_1')
    # joint origins in published DH frames; end-effector appended
    for i in range(1,7):
        p=centers[i];prev=centers[i-1];axis=frames[i-1][:3,2]  # joint axis z before DH transform
        # machined joint covers; OD chosen for visual appearance only
        r=[0,97,99,88,77,70,60][i]
        m.add(f'J{i}_rotary_core',cylinder(p-axis*44,axis,r,88),'dark',f'joint_{i}')
        m.add(f'J{i}_machined_ring',tube(p-axis*52,axis,r*.97,r*.80,19),'metal',f'joint_{i}')
        m.add(f'J{i}_blue_dome',cylinder(p+axis*42,axis,r*.76,21),'blue',f'joint_{i}')
        m.add(f'J{i}_center_cap',cylinder(p+axis*64,axis,r*.35,7),'silver',f'joint_{i}')
        for b in range(6):
            th=2*math.pi*b/6
            # radial positions on axis perpendicular plane
            base=np.array([1.,0,0]);base-=axis*np.dot(base,axis)
            if np.linalg.norm(base)<1e-3: base=np.array([0.,1,0]);base-=axis*np.dot(base,axis)
            base/=np.linalg.norm(base);side=np.cross(axis,base)
            loc=p + axis*48 + (base*math.cos(th)+side*math.sin(th))*r*.63
            m.add(f'J{i}_cap_bolt_{b}',cylinder(loc,axis,5,5),'metal',f'joint_{i}')
    for i in range(1,7):
        a=centers[i-1];b=centers[i];L=np.linalg.norm(b-a)
        if L>100:
          # shaped sleeve follows actual DH-derived segment, all independently manufactured pieces
          m.add(f'Link_{i}_structural_tube',rod(a,b, [0,61,68,63,47,44,35][i]),'silver',f'joint_{i}')
          d=(b-a)/L
          m.add(f'Link_{i}_metal_collar_A',cylinder(a+d*20,d,[0,73,79,72,55,48,40][i],26),'steel',f'joint_{i}')
          m.add(f'Link_{i}_metal_collar_B',cylinder(b-d*42,d,[0,73,79,72,55,48,40][i],26),'steel',f'joint_{i}')
          m.add(f'Link_{i}_parallel_cable',rod(a+np.array([12,28,0]),b+np.array([12,28,0]),9),'black',f'joint_{i}')
          for frac in (0.25,.5,.75):
             p0=a+d*(L*frac)
             m.add(f'Link_{i}_rib_{int(frac*100)}',cylinder(p0-d*7,d,[0,64,71,67,49,47,38][i],14),'light',f'joint_{i}')
        else:
          m.add(f'Link_{i}_short_adapter',rod(a,b,37),'silver',f'joint_{i}')
    # tool flange and 2 jaw gripper with pneumatic hardware
    p=centers[6];z=frames[6][:3,2]
    m.add('Tool_ISO_Pattern_Flange',cylinder(p-z*9,z,53,19),'metal','tool')
    m.add('Gripper_Base_Block',box(p+z*58,(110,90,85),8),'dark','tool')
    p2=p+z*110
    for s in (-1,1):
        m.add(f'Pneumatic_Parallel_Gripper_Jaw_{s}',box(p2+np.array([s*44,0,0]),(17,29,135),5),'metal','tool')
        m.add(f'Gripper_Rubber_Pad_{s}',box(p2+np.array([s*33,0,0]),(8,25,70),2),'rubber','tool')
    return m

def conveyor_model():
    m=Model('conveyor_pallet_reference','Pallet transfer conveyor with original aluminum-frame CAD details')
    m.docs.update(reference=['https://www.boschrexroth.com/en/us/c/transfer-system-ts-2plus/'],
      documented_parameters={'pallet_size_range_mm':[[160,160],[1200,1200]],'nominal_speed_m_min':[6,9,12,15,18],'max_pallet_mass_kg':240},
      modeled_parameters={'length_mm':3400,'width_mm':720,'height_mm':930,'pallet_size_mm':[450,420],'selected_speed_m_min':12},
      accuracy={'rated_payload_speed':'manufacturer family values','individual frame profiles':'illustrative original design','belt tracking':'schematic, not calibrated'},
      moving_groups=['drive_roller','return_roller','dual_belts','pallet','stop_gate'])
    # Conveyor aligned x; top rails 900 mm
    for sy in (-303,303):
        m.add(f'Side_Extrusion_Main_{sy}',box((0,sy,875),(3380,75,93),7),'silver')
        m.add(f'Side_Extrusion_Top_Channel_{sy}',box((0,sy,924),(3320,13,8),2),'dark')
        m.add(f'Side_Extrusion_Side_Channel_{sy}',box((0,sy*1.12,882),(3280,14,14),2),'dark')
        for ix in range(-1650,1651,220):
            m.add(f'Side_T_Slot_Fixture_{sy}_{ix}',box((ix,sy*1.14,923),(22,12,25),3),'steel')
    # pair of enclosed recirculating transport belts, 18 m/min max only if configured
    for sy in [-230,230]:
        m.add(f'Belt_support_track_{sy}',box((0,sy,910),(3220,82,36),4),'metal')
        m.add(f'Continuous_Transport_Belt_{sy}',box((0,sy,942),(3230,63,16),4),'belt','dual_belts')
        m.add(f'Lower_Belt_Return_{sy}',box((0,sy,837),(3050,53,10),3),'rubber','dual_belts')
        for x in (-1570,1570):
            m.add(f'Belt_guide_roller_{sy}_{x}',cylinder((x,sy-42,912),(0,1,0),48,84),'metal','drive_roller' if x>0 else 'return_roller')
    for x in (-1690,1690):
        m.add(f'Transfer_roller_{x}',cylinder((x,-297,911),(0,1,0),54,594),'steel','drive_roller' if x>0 else 'return_roller')
        m.add(f'Roller_axle_{x}',cylinder((x,-356,911),(0,1,0),18,712),'metal')
    # end guards and cross-members
    for x in (-1615,-1000,-400,400,1000,1615):
        m.add(f'Crossmember_{x}',box((x,0,804),(81,606,74),6),'silver')
        m.add(f'Crossmember_profile_channel_{x}',box((x,0,802),(15,480,17),3),'dark')
    # supported legs and bracing
    for x in [-1420,-475,475,1420]:
      for y in [-292,292]:
        m.add(f'Profile_leg_{x}_{y}',box((x,y,448),(74,74,793),6),'silver')
        m.add(f'Leg_T_slot_{x}_{y}',box((x,y+41,443),(13,7,730),2),'dark')
        m.add(f'Leveling_foot_{x}_{y}',cylinder((x,y,0),(0,0,1),67,30),'black')
        m.add(f'Leveling_screw_{x}_{y}',cylinder((x,y,27),(0,0,1),20,90),'metal')
      m.add(f'Frame_cross_brace_{x}',box((x,0,490),(46,584,55),4),'steel')
    # gearbox, motor, bearings & protective housing
    m.add('Drive_Motor_Three_Phase',cylinder((1650,-560,822),(0,1,0),95,210),'steel')
    m.add('Drive_Gearbox_Reduction',box((1650,-365,822),(245,230,245),28),'dark')
    m.add('Drive_Output_Coupling',cylinder((1650,-367,918),(0,1,0),39,150),'metal')
    for j in range(11):
        m.add(f'Motor_Cooling_Fin_{j}',tube((1650,-569+j*15,822),(0,1,0),99,92,7),'silver')
    m.add('Encoder_Housing',cylinder((-1688,-410,912),(0,1,0),44,83),'blue')
    m.add('Control_Cabinet',box((1380,-650,470),(315,200,420),14),'light')
    m.add('Control_Cabinet_Window',box((1380,-760,568),(198,9,118),5),'black')
    for i in range(3):
       m.add(f'Cabinet_Indicator_{i}',cylinder((1290+i*90,-768,445),(0,-1,0),17,11),['green','yellow','red'][i])
    m.add('Safety_EStop_Pushbutton',cylinder((1380,-770,363),(0,-1,0),29,32),'red')
    # pallet assembly and part carrier clamping hardware
    m.add('Workpiece_Carrier_Pallet',box((-200,0,991),(450,420,67),8),'metal','pallet')
    m.add('Pallet_Rubber_Edge',box((-200,0,1032),(430,400,16),4),'black','pallet')
    m.add('Sample_Fixture_Block',box((-200,0,1100),(215,180,128),10),'orange','pallet')
    for x in (-390,-10):
      for y in (-182,182):
        m.add(f'Pallet_Locator_{x}_{y}',cylinder((x,y,1030),(0,0,1),16,28),'steel','pallet')
    # powered stop gate and photoelectric sensor pair, vertical safety light
    m.add('Pneumatic_Stop_Gate_Housing',box((580,0,1005),(133,220,121),7),'yellow','stop_gate')
    m.add('Pneumatic_Stop_Plunger',cylinder((580,0,1066),(0,0,1),19,108),'metal','stop_gate')
    for side in (-1,1):
       m.add(f'Sensor_Trail_{side}',box((690,side*366,1090),(40,49,160),7),'dark')
       m.add(f'Sensor_Photoeye_{side}',cylinder((690,side*365,1154),(0,-side,0),19,33),'red')
       m.add(f'Sensor_Cable_{side}',rod((690,side*390,1090),(770,side*394,854),8),'black')
    m.add('Side_Guard_A',box((0,353,990),(3240,14,65),4),'light')
    m.add('Side_Guard_B',box((0,-353,990),(3240,14,65),4),'light')
    for x in [-1500,1500]:
        m.add(f'Safety_Stop_Limit_Switch_{x}',box((x,365,1040),(70,70,65),6),'yellow')
    return m

def build_all():
    output=[]
    for model in (cnc_model(), cb_model(), conveyor_model()): output.append(model.save())
    for label,q in [('reaching',[0,-math.pi/3,math.pi/3,0,math.pi/2,0]),('folded',[0,-math.pi/3,2*math.pi/3,-math.pi/2,-math.pi/2,0])]:
       model=cb_model(q,slug=f'cobot_ur10e_pose_{label}'); output.append(model.save())
    (ROOT/'meta'/'CATALOG.json').write_text(json.dumps(output,indent=2),encoding='utf-8')
    for file in list((ROOT/'step').glob('*.step'))+list((ROOT/'glb').glob('*.glb')):
        pass
    return output
if __name__=='__main__':build_all()
