extends Node3D
## Read-only visualizer of Robotics Lab results. No servo/control/PLC interfaces.
## Python planner coordinates: local X/Y/Z (Z-up). Godot: local X/Z/-Y (Y-up).

const SYNC_FILE := "res://data/robot_paths_v012.json"
var active_record: Dictionary = {}
var active_candidate: Dictionary = {}
var feasible: Array = []
var candidate_index := 0
var elapsed_s := 0.0
var playing := false
var latest_hash := ""
var file_poll_s := 0.0
var segments: Array[MeshInstance3D] = []
var joints: Array[MeshInstance3D] = []
var path_mesh: MeshInstance3D
var obstacle_root: Node3D
var state_text: String = "No Robotics Lab plan loaded"

func _ready() -> void:
    name = "ForgeTwin_Optimized_Trajectory_Player"
    for i in range(6):
        var mesh := CylinderMesh.new()
        mesh.top_radius = .064 if i < 3 else .043
        mesh.bottom_radius = mesh.top_radius
        mesh.height = .4
        var piece := MeshInstance3D.new()
        piece.mesh = mesh
        var mat := StandardMaterial3D.new()
        mat.albedo_color = Color("dbeef1") if i < 3 else Color("55c1dd")
        mat.metallic = .24
        mat.roughness = .32
        piece.material_override = mat
        add_child(piece)
        segments.append(piece)
    for i in range(7):
        var ball := MeshInstance3D.new()
        var sphere := SphereMesh.new()
        sphere.radius = .095 if i < 4 else .063
        sphere.height = sphere.radius * 2
        ball.mesh = sphere
        var mat := StandardMaterial3D.new()
        mat.albedo_color = Color("2e83b5") if i % 2 == 0 else Color("edf1ec")
        mat.metallic = .3
        ball.material_override = mat
        add_child(ball)
        joints.append(ball)
    for part in segments: part.visible=false
    for part in joints: part.visible=false
    path_mesh = MeshInstance3D.new()
    path_mesh.name = "Robot_TCP_Path_All_Candidates"
    add_child(path_mesh)
    obstacle_root = Node3D.new()
    obstacle_root.name = "Robot_Workcell_Obstacle_Proxies"
    add_child(obstacle_root)
    reload()

func _point(raw: Array) -> Vector3:
    return Vector3(float(raw[0]), float(raw[2]), -float(raw[1]))

func reload() -> void:
    var file := FileAccess.open(SYNC_FILE, FileAccess.READ)
    if file == null:
        state_text = "No saved file: calculate in Robotics Lab"
        return
    var document = JSON.parse_string(file.get_as_text())
    latest_hash = FileAccess.get_sha256(SYNC_FILE)
    file.close()
    if typeof(document) != TYPE_DICTIONARY or str(document.get("schema_version", "")) != "forgetwin-robot-factory-bridge-1":
        state_text = "Invalid or incompatible trajectory data"
        return
    var records: Array = document.get("records", [])
    active_record = {}
    for i in range(records.size() - 1, -1, -1):
        if str(records[i].get("asset_id", "")) == "godot:demo_cobot" and str(records[i].get("result",{}).get("status", "")) == "PLANNED":
            active_record = records[i]
            break
    if active_record.is_empty():
        state_text = "Run an optimization for Godot main hall"
        return
    feasible.clear()
    for candidate in active_record.get("result", {}).get("candidates", []):
        if candidate.get("feasible", false) and candidate.get("trajectory", []).size() > 1:
            feasible.append(candidate)
    if feasible.is_empty():
        state_text = "No feasible candidate in imported plan"
        return
    candidate_index = 0
    for i in range(feasible.size()):
        if str(feasible[i].get("strategy", "")) == str(active_record.get("chosen_strategy", "")):
            candidate_index = i
            break
    _activate_candidate()

func _activate_candidate() -> void:
    active_candidate = feasible[candidate_index]
    elapsed_s = 0
    playing = false
    state_text = "%s  ·  %s  ·  %.2fs  ·  POSITION-IK (virtual)" % [str(active_record.get("model", "UR10e")).to_upper(), str(active_candidate.get("strategy", "direct")), float(active_candidate.get("duration_s", 0))]
    _refresh_paths()
    _refresh_obstacles()
    _update_pose(0.0)

func next_candidate() -> void:
    if feasible.is_empty():return
    candidate_index = (candidate_index + 1) % feasible.size()
    _activate_candidate()

func play_pause() -> void:
    if active_candidate.is_empty():return
    if elapsed_s >= float(active_candidate.get("duration_s", 1)):
        elapsed_s = 0
    playing = not playing

func restart() -> void:
    elapsed_s = 0
    playing = false
    _update_pose(elapsed_s)

func _refresh_obstacles() -> void:
    for child in obstacle_root.get_children():child.queue_free()
    for obstacle in active_record.get("result",{}).get("obstacles", []):
        var low: Vector3=_point(obstacle.get("min_m",[0,0,0]))
        var high: Vector3=_point(obstacle.get("max_m",[0,0,0]))
        var mesh := BoxMesh.new()
        mesh.size = Vector3(abs(high.x-low.x),abs(high.y-low.y),abs(high.z-low.z))
        var shape := MeshInstance3D.new()
        shape.mesh = mesh
        shape.position = (low+high)*.5
        var material := StandardMaterial3D.new()
        material.albedo_color = Color(1.0,.2,.55,.24)
        material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
        material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        shape.material_override=material
        obstacle_root.add_child(shape)

func _refresh_paths() -> void:
    var lines := ImmediateMesh.new()
    for candidate in feasible:
        var selected: bool = candidate == active_candidate
        var material := StandardMaterial3D.new()
        material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        material.albedo_color = Color("32eddd") if selected else Color("8492a7", .38)
        material.no_depth_test = false
        material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
        lines.surface_begin(Mesh.PRIMITIVE_LINES, material)
        var trajectory: Array = candidate.get("trajectory", [])
        for i in range(trajectory.size() - 1):
            lines.surface_add_vertex(_point(trajectory[i].get("tcp_m", [0,0,0])))
            lines.surface_add_vertex(_point(trajectory[i + 1].get("tcp_m", [0,0,0])))
        lines.surface_end()
    path_mesh.mesh = lines

func _update_pose(time_at_s: float) -> void:
    if active_candidate.is_empty():
        for part in segments:part.visible = false
        for joint in joints:joint.visible = false
        return
    var steps: Array = active_candidate.get("trajectory", [])
    var idx := 0
    while idx < steps.size() - 2 and float(steps[idx+1].get("t_s",0)) < time_at_s:
        idx += 1
    var lower: Dictionary = steps[idx]
    var upper: Dictionary = steps[min(idx+1, steps.size()-1)]
    var t0 := float(lower.get("t_s",0))
    var t1 := float(upper.get("t_s",0))
    var factor := clampf((time_at_s-t0)/(t1-t0),0,1) if t1>t0 else 0.0
    var positions: Array = []
    var first: Array = lower.get("link_points_m", [])
    var second: Array = upper.get("link_points_m", [])
    for i in range(min(first.size(),second.size())):
        positions.append(_point(first[i]).lerp(_point(second[i]),factor))
    if positions.size() != 7:return
    for i in range(7):
        joints[i].position=positions[i]
        joints[i].visible=true
    for i in range(6):
        var a: Vector3=positions[i]
        var b: Vector3=positions[i+1]
        var direction := b-a
        segments[i].position = (a+b)*.5
        segments[i].visible=direction.length() > .0001
        if segments[i].visible:
            var link_mesh: CylinderMesh = segments[i].mesh as CylinderMesh
            link_mesh.height = direction.length()
            segments[i].quaternion = Quaternion(Vector3.UP,direction.normalized())

func _process(delta: float) -> void:
    file_poll_s += delta
    if file_poll_s >= 2.0:
        file_poll_s=0
        if FileAccess.file_exists(SYNC_FILE):
            var digest: String=FileAccess.get_sha256(SYNC_FILE)
            if digest != latest_hash:
                reload()
    if playing and not active_candidate.is_empty():
        elapsed_s = minf(float(active_candidate.get("duration_s",0)),elapsed_s+delta)
        _update_pose(elapsed_s)
        if elapsed_s>=float(active_candidate.get("duration_s",0)):
            playing=false
