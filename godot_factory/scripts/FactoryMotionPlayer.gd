extends Node3D
## ForgeTwin v0.47 — portable, study-only motion playback from the browser factory.
## Source is an exported JSON visualisation. No controller, PLC, or safety output.
const DEMO_FILE := "res://data/factory_motion_v047_demo.json"
const IMPORT_FILE := "user://factory_motion_v047.json"
var tracks: Array = []
var actors: Array = []
var duration_s: float = 0.0
var loaded: bool = false
var note: String = "No factory motion loaded"

func _ready() -> void:
    name = "UnifiedFactoryMotion_v047_VISUAL_ONLY"
    reload()

func reload() -> void:
    for node in actors:
        if is_instance_valid(node):node.queue_free()
    tracks.clear()
    actors.clear()
    loaded = false
    var path := IMPORT_FILE if FileAccess.file_exists(IMPORT_FILE) else DEMO_FILE
    var file := FileAccess.open(path,FileAccess.READ)
    if file == null:
        note = "No browser-exported factory motion file"
        return
    var result = JSON.parse_string(file.get_as_text())
    file.close()
    if typeof(result) != TYPE_DICTIONARY or str(result.get("schema_version", "")) != "forgetwin-godot-factory-motion-v047-1":
        note = "Invalid v0.47 visual motion schema"
        return
    if str(result.get("coordinate_system", "")) != "RIGHT_HANDED_GODOT_Y_UP_METRES" or result.get("hardware_output",true) != false:
        note = "Unsupported coordinate / execution mode"
        return
    duration_s = float(result.get("duration_s",0))
    if duration_s < 0 or duration_s > 36000:return
    var sources = result.get("tracks",[])
    if typeof(sources) != TYPE_ARRAY or sources.size()>6:return
    for tr in sources:
        if typeof(tr) != TYPE_DICTIONARY:return
        var samples = tr.get("samples",[])
        if typeof(samples)!=TYPE_ARRAY or samples.is_empty() or samples.size()>12000:return
        var root := Node3D.new()
        root.name = str(tr.get("id","robot"))
        add_child(root)
        var pieces: Array=[]
        var circles: Array=[]
        var accent := Color("e0a45d") if str(tr.get("kind","")) == "external_axis" else Color("42c7cf")
        for j in range(6):
            var cyl := CylinderMesh.new()
            cyl.top_radius = .063 if j<3 else .043
            cyl.bottom_radius = cyl.top_radius
            cyl.height = .2
            var node := MeshInstance3D.new()
            node.mesh=cyl
            var mat := StandardMaterial3D.new()
            mat.albedo_color = Color("e2e9ed")
            mat.metallic = .32
            mat.roughness = .36
            node.material_override = mat
            root.add_child(node)
            pieces.append(node)
        for j in range(7):
            var ball := SphereMesh.new()
            ball.radius = .08
            ball.height = .16
            var node := MeshInstance3D.new()
            node.mesh=ball
            var mat := StandardMaterial3D.new()
            mat.albedo_color = accent if j%2 else Color("597fa0")
            node.material_override=mat
            root.add_child(node)
            circles.append(node)
        tracks.append(samples)
        actors.append(root)
        root.set_meta("segments",pieces)
        root.set_meta("joints",circles)
    loaded=true
    note = "Portable factory motion loaded (visual-only; no collision certification)"
    set_time(0.0)

func _vec(a: Array) -> Vector3:
    return Vector3(float(a[0]),float(a[1]),float(a[2]))

func set_time(t: float) -> void:
    if not loaded:return
    for k in range(tracks.size()):
        var samples: Array=tracks[k]
        var idx:=0
        while idx < samples.size()-2 and float(samples[idx+1].get("t_s",0)) < t:
            idx += 1
        var a: Dictionary=samples[idx]
        var b: Dictionary=samples[min(idx+1,samples.size()-1)]
        var ta:=float(a.get("t_s",0));var tb:=float(b.get("t_s",ta))
        var f:=clampf((t-ta)/(tb-ta),0,1) if tb>ta else 0.0
        var pa: Array=a.get("link_points_godot_m",[])
        var pb: Array=b.get("link_points_godot_m",[])
        if pa.size()!=7 or pb.size()!=7:continue
        var root: Node3D=actors[k]
        var segments: Array=root.get_meta("segments")
        var joints: Array=root.get_meta("joints")
        var positions: Array=[]
        for i in range(7):
            positions.append(_vec(pa[i]).lerp(_vec(pb[i]),f))
        for i in range(7):
            joints[i].position=positions[i]
        for i in range(6):
            var start: Vector3=positions[i]
            var end: Vector3=positions[i+1]
            var direction:=end-start
            segments[i].position=(start+end)*.5
            segments[i].visible=direction.length()>0.0001
            if segments[i].visible:
                (segments[i].mesh as CylinderMesh).height=direction.length()
                segments[i].quaternion=Quaternion(Vector3.UP,direction.normalized())
