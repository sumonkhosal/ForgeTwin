extends Node3D
## ForgeTwin 0.9 Modular Factory Builder: original independent machinery + human ergonomic demonstrator.
## Synthetic demonstration ONLY: no calibrated process physics, physical hardware, or human biometrics.

const PROFILE_FILE := "res://data/factory_profile.json"
const BLOCK_CATALOG_FILE := "res://data/modular_catalog.json"
const EXTRA_MACHINING_FILE := "res://data/machining_additions_v011.json"
const EXTRA_GANTRY_FILE := "res://data/gantry_additions_v013.json"
const HEAVY_V017 := "res://data/heavy_robots_v017.json"
const OEM_COBOTS := "res://data/oem_cobots_v019.json"
const PROCESS_STAGE_IDS := ["receiving","destone","wash","grade","peeler","trim","cutter","rinse","blanch","dryer","fryer","deoil","freezer","optical_sort","bagger","casepack","palletizer","coldstore"]
const SAVE_FILE := "user://forge_factory_layout.json"
const GRID_M := 0.5
const HALL_X := 60.0
const HALL_Z := 32.0

var profile: Dictionary = {}
var station_nodes: Dictionary = {}
var station_info: Dictionary = {}
var selected_id: String = ""
var simulation_running := true
var edit_enabled := false
var dragging := false
var time_s := 0.0
var speed_multiplier := 1.0
var angle_azimuth := -0.8
var angle_elevation := 0.65
var camera_distance := 71.0
var camera_target := Vector3(0, 0, 0)
var camera: Camera3D
var inspector_label: Label
var status_label: Label
var selected_label: Label
var slider_speed: HSlider
var slider_belt: HSlider
var slider_length: HSlider
var slider_width: HSlider
var slider_temp: HSlider
var slider_staff: HSlider
var slider_values: Label
var editing_fields := false
var forklift_nodes: Array[Node3D] = []
var people_nodes: Array[Node3D] = []
var model_root: Node3D
var robot_joints: Array[Node3D] = []
var camera_mount: Node3D
var virtual_cameras: Array[Camera3D] = []
var active_cctv := -1
var rfid_last_seen: Dictionary = {}
var rfid_event_total := 0
var conveyor_bodies: Array[StaticBody3D] = []
var crates: Array[RigidBody3D] = []
var crate_timer := 0.0
var visual_staff := 0
var thermal_current := 35.0
var thermal_integral := 0.0
var picker: OptionButton
var family_picker: OptionButton
var catalog_search: LineEdit
var catalog_assets: Dictionary = {}
var catalog_categories: Array = []
var picker_asset_ids: Array = []
var selected_family: String = "All categories"
var ergo_group: VBoxContainer
var ergo_status: Label
var ergo_height_slider: HSlider
var ergo_bench_slider: HSlider
var ergo_target_slider: HSlider
var ergo_load_slider: HSlider
var ergo_editing := false
var ergo_overlay: Node3D
var checker_label: Label
var block_scale_group: VBoxContainer
var block_scale_length: HSlider
var block_scale_height: HSlider
var block_scale_width: HSlider
var block_scale_values: Label
var block_scale_editing := false
var current_asset_kind := "conveyor"
var cnc_head_kind := "cnc_head_vertical"
var cnc_head_node: Node3D
var material_flow_nodes: Array[Node3D] = []
var material_flow_locations: Array[Vector3] = []
var selection_marker: Node3D
var fps_label: Label
var temperature_label: Label
var environment_settings: Environment
var art_lights: Array[OmniLight3D] = []
var robot_path_player: Node3D
var factory_motion_player: Node3D
var robot_path_status: Label

func _ready() -> void:
    _load_profile()
    _load_block_catalog()
    _build_environment()
    _build_factory()
    _build_robot_path_player()
    _build_factory_motion_player()
    _build_ergonomic_sample()
    _build_production_connections()
    _build_material_flow()
    _add_physics()
    _build_ui()
    _update_camera()
    _load_pending_library_block()
    if selected_id == "":_select("wash")
    _set_camera_preset(0)

func _load_profile() -> void:
    var path := SAVE_FILE if FileAccess.file_exists(SAVE_FILE) else PROFILE_FILE
    var f := FileAccess.open(path, FileAccess.READ)
    if f == null:
        push_error("Factory profile unavailable: " + path)
        profile = {"stages":[],"config":{}}
        return
    var parsed = JSON.parse_string(f.get_as_text())
    f.close()
    if typeof(parsed) != TYPE_DICTIONARY or not parsed.has("stages"):
        push_error("Invalid factory profile JSON")
        profile = {"stages":[],"config":{}}
        return
    profile = parsed
    for item in profile.get("stages", []):
        station_info[str(item.get("id", ""))] = item

func _load_block_catalog() -> void:
    var f := FileAccess.open(BLOCK_CATALOG_FILE, FileAccess.READ)
    if f == null:
        push_warning("Modular catalog missing")
        return
    var parsed = JSON.parse_string(f.get_as_text())
    f.close()
    if typeof(parsed) != TYPE_DICTIONARY:
        return
    catalog_categories = parsed.get("category_order", [])
    for entry in parsed.get("assets", []):
        if typeof(entry) == TYPE_DICTIONARY:
            catalog_assets[str(entry.get("id", ""))] = entry
    var add_file := FileAccess.open(EXTRA_MACHINING_FILE, FileAccess.READ)
    if add_file != null:
        var addition = JSON.parse_string(add_file.get_as_text())
        add_file.close()
        if typeof(addition) == TYPE_DICTIONARY:
            for entry in addition.get("assets", []):
                if typeof(entry) == TYPE_DICTIONARY:
                    catalog_assets[str(entry.get("id", ""))] = entry

    var heavy_file := FileAccess.open("res://data/heavy_robot_additions_v015.json", FileAccess.READ)
    if heavy_file != null:
        var heavy_addition = JSON.parse_string(heavy_file.get_as_text())
        heavy_file.close()
        if typeof(heavy_addition) == TYPE_DICTIONARY:
            for entry in heavy_addition.get("assets", []):
                if typeof(entry) == TYPE_DICTIONARY:
                    catalog_assets[str(entry.get("id", ""))] = entry

    var f017:=FileAccess.open(HEAVY_V017,FileAccess.READ)
    if f017!=null:
        var item=JSON.parse_string(f017.get_as_text())
        f017.close()
        if typeof(item)==TYPE_DICTIONARY:
            for entry in item.get('assets',[]):
                catalog_assets[str(entry.get('id',''))]=entry

    var oem_file := FileAccess.open(OEM_COBOTS, FileAccess.READ)
    if oem_file != null:
        var original_cobots = JSON.parse_string(oem_file.get_as_text())
        oem_file.close()
        if typeof(original_cobots) == TYPE_DICTIONARY:
            for entry in original_cobots.get("assets", []):
                if typeof(entry) == TYPE_DICTIONARY:
                    catalog_assets[str(entry.get("id", ""))] = entry

    var gantry_file := FileAccess.open(EXTRA_GANTRY_FILE, FileAccess.READ)
    if gantry_file != null:
        var gantry_addition = JSON.parse_string(gantry_file.get_as_text())
        gantry_file.close()
        if typeof(gantry_addition) == TYPE_DICTIONARY:
            for entry in gantry_addition.get("assets", []):
                if typeof(entry) == TYPE_DICTIONARY:
                    catalog_assets[str(entry.get("id", ""))] = entry

func _model_footprint(key: String) -> Vector2:
    var info: Dictionary = station_info.get(key, {})
    var asset_kind: String = str(info.get("kind", ""))
    var dims: Array = catalog_assets.get(asset_kind, {}).get("footprint_m", [2.4, 1.8])
    var s: Array = info.get("visual_scale",[1.0,1.0,1.0])
    return Vector2(float(dims[0])*float(s[0]),float(dims[1])*float(s[2]))

func _is_worker(key: String) -> bool:
    return str(station_info.get(key, {}).get("kind", "")).begins_with("worker_")

func _is_workbench(key: String) -> bool:
    return str(station_info.get(key, {}).get("kind", "")).begins_with("workbench_")

func _make_box(parent: Node3D, dimensions: Vector3, position: Vector3, color: Color, name_value: String = "Box") -> MeshInstance3D:
    var node := MeshInstance3D.new()
    node.name = name_value
    var mesh := BoxMesh.new()
    mesh.size = dimensions
    node.mesh = mesh
    var material := StandardMaterial3D.new()
    material.albedo_color = color
    material.metallic = 0.2
    material.roughness = 0.62
    node.material_override = material
    parent.add_child(node)
    node.position = position
    return node

func _build_environment() -> void:
    # The physical-looking hall is composed of ORIGINAL generic objects.
    # Do not interpret walls, lighting, clearances or models as an as-built site survey.
    var env := WorldEnvironment.new()
    var settings := Environment.new()
    settings.background_mode = Environment.BG_COLOR
    settings.background_color = Color("c0cfdb")
    settings.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    settings.ambient_light_color = Color("e2ebf0")
    settings.ambient_light_energy = 0.62
    settings.reflected_light_source = Environment.REFLECTION_SOURCE_BG
    settings.tonemap_mode = Environment.TONE_MAPPER_ACES
    settings.ssao_enabled = true
    settings.ssao_radius = 1.0
    settings.ssao_intensity = 1.3
    environment_settings = settings
    env.environment = settings
    add_child(env)
    var sunlight := DirectionalLight3D.new()
    sunlight.name = "SkylightKey"
    sunlight.rotation_degrees = Vector3(-59, 37, -6)
    sunlight.light_energy = 1.02
    sunlight.shadow_enabled = true
    add_child(sunlight)
    for x in [-24.0,-12.0,0.0,12.0,24.0]:
        for z in [-9.0,2.0,12.0]:
            var led := OmniLight3D.new()
            led.name = "HighBayLED_%d" % art_lights.size()
            led.position = Vector3(x, 8.0, z)
            led.omni_range = 14.0
            led.light_energy = 0.48
            led.light_color = Color("eef7ff")
            add_child(led)
            art_lights.append(led)
    model_root = Node3D.new()
    model_root.name = "Factory"
    add_child(model_root)
    var floor_mesh := _make_box(model_root, Vector3(HALL_X,0.18,HALL_Z), Vector3(0,-0.1,0), Color("abb7be"), "SealedIndustrialEpoxy")
    var floor_material := StandardMaterial3D.new()
    floor_material.albedo_texture = load("res://assets/textures/epoxy_floor.png")
    floor_material.uv1_triplanar = true
    floor_material.uv1_scale = Vector3(0.25,0.25,0.25)
    floor_material.roughness = 0.80
    floor_material.metallic = 0.06
    floor_mesh.material_override = floor_material
    _build_hall_shell()
    _build_safety_markings()
    camera = Camera3D.new()
    camera.name = "FreeOrbitCamera"
    camera.current = true
    camera.fov = 52.0
    camera.near = 0.08
    camera.far = 500.0
    add_child(camera)

func _build_hall_shell() -> void:
    # Open roof/front provide an unobstructed 3D engineering viewport.
    # Structural facade is deliberately at the far sides from the default camera.
    _make_box(model_root,Vector3(60,7.5,.20),Vector3(0,3.75,15.93),Color("dfe5e8"),"GlazedRearFacade")
    _make_box(model_root,Vector3(.22,7.5,31.8),Vector3(-29.85,3.75,0),Color("dbe2e6"),"WestGable")
    for x in range(-27,30,6):
        _make_box(model_root,Vector3(.20,7.8,.27),Vector3(float(x),3.9,15.68),Color("4f7182"),"SteelFacadeMullion")
        _make_box(model_root,Vector3(5.72,2.45,.07),Vector3(float(x)+2.85,5.67,15.53),Color("6c9da8"),"TintedGlazing")
        _make_box(model_root,Vector3(5.72,.13,.22),Vector3(float(x)+2.85,4.37,15.61),Color("435b6d"),"WindowSill")
    for z in range(-14,16,7):
        _make_box(model_root,Vector3(.22,7.8,.2),Vector3(-29.72,3.9,float(z)),Color("49697b"),"GableSteelColumn")
    # Exposed roof trusses instead of a roof blocking the scene.
    for x in range(-27,30,9):
        xf=float(x)
        _make_box(model_root,Vector3(.18,.2,31.5),Vector3(xf,8.08,0),Color("4b6473"),"LongitudinalSteelTruss")
        for z in range(-12,14,6):
            _make_box(model_root,Vector3(.14,.06,6),Vector3(xf,7.74,float(z)+3),Color("658091"),"RoofTie")
    # Suspended fixture housings + luminous inset from the same coordinates as the lights.
    for light in art_lights:
        lp=light.position
        _make_box(model_root,Vector3(1.7,.11,.44),Vector3(lp.x,7.82,lp.z),Color("e6edf0"),"LEDHighBayHousing")
        _make_box(model_root,Vector3(1.54,.025,.32),Vector3(lp.x,7.73,lp.z),Color("f9ffff"),"LuminairePanel")
        _make_box(model_root,Vector3(.03,.38,.03),Vector3(lp.x,8.02,lp.z),Color("4f6470"),"LuminaireHanger")
    # Color-coded facility pipework, electrical cable tray and compressed-air trunk.
    for z, y, color in [(13.2,6.3,Color("287fb0")),(13.6,5.9,Color("b55a48")),(14.05,6.65,Color("8cb0bc"))]:
        _make_box(model_root,Vector3(56,.13,.13),Vector3(0,y,z),color,"IndustrialUtilityHeader")
    for x in (-21,-9,3,15,26):
        _make_box(model_root,Vector3(.11,3.0,.11),Vector3(x,4.65,13.2),Color("327ba0"),"UtilityBranch")
    _make_box(model_root,Vector3(56,.1,.62),Vector3(0,7.1,14.2),Color("43515c"),"ElectricalCableTray")
    for x in range(-25,27,4):
        _make_box(model_root,Vector3(.9,.02,.018),Vector3(float(x),7.17,14.54),Color("edb65a"),"TrayMarker")
    # Rolling warehouse doors at the loading side of the virtual hall.
    for z in (-8.0,3.0):
        _make_box(model_root,Vector3(.06,4.15,5.3),Vector3(-29.67,2.08,z),Color("758e9c"),"LoadingBayRollup")
        for y in range(1,17):
            _make_box(model_root,Vector3(.075,.028,5.3),Vector3(-29.62,y*.24,z),Color("b4c2ca"),"RollupDoorSeam")
        _make_box(model_root,Vector3(.5,.16,6),Vector3(-29.34,.12,z),Color("ecc15a"),"DockThreshold")

func _build_safety_markings() -> void:
    # Warehouse truck corridor at z ~ 10, pedestrians beyond it; demonstrative only.
    for z in [8.2,13.2]:
        _make_box(model_root,Vector3(57,.022,.11),Vector3(0,.024,z),Color("ffcb55"),"ForkliftAisleBoundary")
    for x in range(-27,29,4):
        _make_box(model_root,Vector3(.58,.025,.09),Vector3(float(x),.028,10.7),Color("e9f0f1"),"AisleDirectionMarker")
    for x in range(-27,28,2):
        _make_box(model_root,Vector3(.7,.024,.12),Vector3(float(x),.03,6.65),Color("e7f0f1"),"PedestrianCrossingStripe")
    _make_box(model_root,Vector3(56,.023,.08),Vector3(0,.03,5.5),Color("64ad8b"),"PedestrianLaneDivider")
    # Sanitary wet processing zone with open drainage channels.
    for z in [-5.0,-11.0]:
        _make_box(model_root,Vector3(57,.028,.18),Vector3(0,.028,z),Color("758b90"),"FloorDrainChannel")
        for x in range(-27,28):
            _make_box(model_root,Vector3(.18,.028,.06),Vector3(float(x),.045,z),Color("dbe2e2"),"DrainGrating")

func _build_production_connections() -> void:
    var stages: Array=profile.get("stages",[]).filter(func(item):return PROCESS_STAGE_IDS.has(str(item.get("id",""))))
    for k in range(stages.size()-1):
        var start: Array=stages[k].get("position_m",[0,0])
        var finish: Array=stages[k+1].get("position_m",[0,0])
        var a := Vector3(float(start[0]),1.15,float(start[1]))
        var b := Vector3(float(finish[0]),1.15,float(finish[1]))
        var delta := b-a
        var distance := delta.length()
        if distance > 7.0:
            # The line-to-line transfer is displayed as a protected transfer route.
            _make_box(model_root,Vector3(.3,.07,distance),((a+b)*.5)-Vector3(0,.55,0),Color("447d91"),"InterlineMaterialTransfer")
            continue
        var connector := Node3D.new()
        connector.name="Transfer_%02d_%s_%s" % [k,str(stages[k].get("id","")),str(stages[k+1].get("id",""))]
        model_root.add_child(connector)
        connector.position = (a+b)*.5
        connector.rotation.y = atan2(-delta.z,delta.x)
        _make_box(connector,Vector3(max(1.0,distance-3.2),.12,1.0),Vector3.ZERO,Color("5b7683"),"FoodGradeTransferBelt")
        for z in [-.54,.54]:
            _make_box(connector,Vector3(max(1.0,distance-3.2),.21,.07),Vector3(0,.08,z),Color("d6e2e3"),"GuideRail")

func _build_material_flow() -> void:
    var stages: Array=profile.get("stages",[]).filter(func(item):return PROCESS_STAGE_IDS.has(str(item.get("id",""))))
    for stage in stages:
        var xy: Array=stage.get("position_m",[0,0])
        material_flow_locations.append(Vector3(float(xy[0]),1.66,float(xy[1])))
    for i in range(30):
        var item:=Node3D.new()
        item.name="SimulatedProduct_%02d" % i
        model_root.add_child(item)
        var mesh_instance:=MeshInstance3D.new()
        var mesh:=SphereMesh.new()
        mesh.radius=.13
        mesh.height=.23
        mesh_instance.mesh=mesh
        var mat:=StandardMaterial3D.new()
        mat.albedo_color=Color("cda05c") if i%3 != 0 else Color("ebbe70")
        mat.roughness=.78
        mesh_instance.material_override=mat
        item.add_child(mesh_instance)
        material_flow_nodes.append(item)

func _set_camera_preset(index:int) -> void:
    if active_cctv >= 0:
        active_cctv=-1
        camera.current=true
    if index==0:
        camera_target=Vector3(0,0,0)
        camera_distance=65.0
        angle_azimuth=-.80
        angle_elevation=.70
    elif index==1:
        camera_target=Vector3(-15,1,-7.5)
        camera_distance=24.0
        angle_azimuth=-1.04
        angle_elevation=.44
    elif index==2:
        camera_target=Vector3(17,1,-7.5)
        camera_distance=22.0
        angle_azimuth=-1.12
        angle_elevation=.35
    elif index==3:
        camera_target=Vector3(-6,1.2,2.5)
        camera_distance=25.0
        angle_azimuth=-.92
        angle_elevation=.41
    elif index==4:
        camera_target=Vector3(4,1.1,11.0)
        camera_distance=34.0
        angle_azimuth=-.9
        angle_elevation=.55
    _update_camera()

func _make_selection_marker() -> void:
    selection_marker=Node3D.new()
    selection_marker.name="FloorSelectionFootprint"
    model_root.add_child(selection_marker)
    for sign in [-1,1]:
        _make_box(selection_marker,Vector3(5.0,.018,.075),Vector3(0,.047,float(sign)*1.66),Color("f7b957"),"SelectionEdge")
        _make_box(selection_marker,Vector3(.075,.018,3.38),Vector3(float(sign)*2.5,.047,0),Color("f7b957"),"SelectionEdge")
    selection_marker.visible=false
    ergo_overlay=Node3D.new()
    ergo_overlay.name="ErgonomicsReachVisualization"
    model_root.add_child(ergo_overlay)
    ergo_overlay.visible=false

func _instantiate_model(kind: String, name_value: String) -> Node3D:
    # Use the original detailed reference assembly in the MAIN hall, not showroom-only.
    var reference_models := {"cnc":"res://assets/models/cnc_vertical_reference.glb", "cobot":"res://assets/models/cobot_ur10e_reference.glb", "conveyor":"res://assets/models/conveyor_pallet_reference.glb"}
    var resource_path := str(catalog_assets[kind]["model_path"]) if catalog_assets.has(kind) else str(reference_models.get(kind, "res://assets/" + kind + ".glb"))
    var packed = load(resource_path)
    if packed is PackedScene:
        var object = packed.instantiate()
        object.name = name_value
        return object
    var backup := Node3D.new()
    backup.name = name_value
    _make_box(backup,Vector3(2,1.4,1.5),Vector3(0,.8,0),Color("7a9fb5"),"TemporaryGenericEquipment")
    return backup

func _attach_station_identifier(parent:Node3D, title_text:String) -> void:
    var label:=Label3D.new()
    label.name="StationIdentification"
    label.text=title_text.to_upper()
    label.position=Vector3(0,4.2,0)
    label.font_size=55
    label.pixel_size=.006
    label.billboard=BaseMaterial3D.BILLBOARD_ENABLED
    label.modulate=Color("ebf4f8")
    label.outline_modulate=Color("1c3444")
    label.outline_size=14
    label.shaded=false
    label.no_depth_test=false
    parent.add_child(label)

func _build_factory() -> void:
    for stage in profile.get("stages", []):
        var id := str(stage.get("id", ""))
        var pos = stage.get("position_m", [0,0])
        var kind: String = str(stage.get("kind", ""))
        var model_key: String = kind if catalog_assets.has(kind) or kind.begins_with("custom/") or kind in ["conveyor","rack","cobot","cnc","forklift"] else id
        var piece := _instantiate_model(model_key,id)
        model_root.add_child(piece)
        piece.position = Vector3(float(pos[0]),0,float(pos[1]))
        piece.rotation_degrees.y = float(stage.get("yaw_deg", 0))
        var axes: Array=stage.get("visual_scale",[1.0,1.0,1.0])
        piece.scale=Vector3(float(axes[0]),float(axes[1]),float(axes[2]))
        station_nodes[id] = piece
        _attach_station_identifier(piece,str(stage.get("label",id)))
    for i in range(0 if bool(profile.get("empty_factory",false)) else 2):
        var forklift := _instantiate_model("forklift","Forklift_%d" % (i+1))
        model_root.add_child(forklift)
        forklift.position = Vector3(-26 + i*4,0,12)
        forklift_nodes.append(forklift)
    _resize_workers(int(profile.get("config", {}).get("workforce_total", 23)))
    var existing_aux := false
    for key in station_nodes.keys():
        if str(key).begins_with("Aux_"):existing_aux=true
    for asset in ([] if existing_aux or bool(profile.get("empty_factory",false)) else ["rack","rack","conveyor","cobot","cnc"]):
        var index := len(station_nodes)
        var node := _instantiate_model(asset,"Aux_" + asset + "_" + str(index))
        model_root.add_child(node)
        if asset == "rack":
            node.position = Vector3(-26 + (index % 3) * 5,0,13.4)
        elif asset == "cobot":
            node.position = Vector3(10,0,12)
        elif asset == "cnc":
            node.position = Vector3(22,0,12)
        else:
            node.position = Vector3(5,0,-12)
        station_nodes[node.name] = node
        station_info[node.name] = {"id":node.name,"label":asset.capitalize(),"kind":asset,"position_m":[node.position.x,node.position.z],"capacity_kg_h":0,"workers":0}
    # The previous independently oscillating robot is intentionally retired.
    # Only the Robotics Lab trajectory player animates a robot in the main hall.
    _build_virtual_cameras()
    _make_selection_marker()
    _swap_cnc_head("cnc_head_vertical")

func _build_robot_path_player() -> void:
    # Playback only. Path samples come from Python calculations and may be inaccurate.
    var playback_script = load("res://scripts/RobotPathPlayer.gd")
    robot_path_player = playback_script.new()
    model_root.add_child(robot_path_player)
    _position_robot_path_player()

func _build_factory_motion_player() -> void:
    # This player consumes the same absolute time_s as the other factory systems.
    # A user:// import takes precedence over the bundled synthetic demo.
    var motion_script=load("res://scripts/FactoryMotionPlayer.gd")
    factory_motion_player=motion_script.new()
    model_root.add_child(factory_motion_player)
    if factory_motion_player.get("loaded") == true and robot_path_player!=null:
        robot_path_player.visible=false # avoid double robot geometry from legacy player

func _refresh_factory_motion() -> void:
    if factory_motion_player==null:return
    factory_motion_player.call("reload")
    if robot_path_player!=null:
        robot_path_player.visible=not bool(factory_motion_player.get("loaded"))

func _position_robot_path_player() -> void:
    if robot_path_player == null:return
    # The baseline hall has an auxiliary cobot; user-selected cobots also work.
    var target_id: String = ""
    if station_nodes.has(selected_id) and str(station_info.get(selected_id, {}).get("kind", "")) in ["cobot", "cobot_ur10e_reference"]:
        target_id=selected_id
    else:
        for id in station_nodes.keys():
            if str(station_info.get(str(id), {}).get("kind", "")) in ["cobot", "cobot_ur10e_reference"]:
                target_id=str(id)
                break
    if target_id != "":
        robot_path_player.position = station_nodes[target_id].position
        robot_path_player.rotation.y = station_nodes[target_id].rotation.y

func _robot_playback_operation(action: String) -> void:
    if robot_path_player == null:return
    _position_robot_path_player()
    match action:
        "refresh": robot_path_player.call("reload")
        "play": robot_path_player.call("play_pause")
        "next": robot_path_player.call("next_candidate")
        "restart": robot_path_player.call("restart")
    if robot_path_status!=null:robot_path_status.text=str(robot_path_player.get("state_text"))

func _build_ergonomic_sample() -> void:
    # A small factory demonstration of staff near an adjustable workbench.
    # User-generated layouts do not get additional sample staff on reload.
    if profile.get("ergonomic_sample_initialized", false):
        return
    var examples := [
        ["demo_workbench", "workbench_manual", Vector3(3,0,-12.6)],
        ["demo_inspection", "workbench_inspection", Vector3(-2,0,-12.6)],
        ["demo_worker_standing", "worker_standing", Vector3(3.2,0,-11.35)],
        ["demo_worker_seated", "worker_seated", Vector3(-2.0,0,-11.28)]
    ]
    for info in examples:
        var id: String = str(info[0])
        if station_nodes.has(id):
            continue
        var key: String = str(info[1])
        var obj := _instantiate_model(key,id)
        model_root.add_child(obj)
        obj.position = info[2]
        station_nodes[id] = obj
        station_info[id] = {"id":id,"kind":key,"label":str(catalog_assets.get(key,{}).get("name",key)),"position_m":[obj.position.x,obj.position.z],"yaw_deg":0,"height_m":1.73,"work_height_m":.94,"task_distance_m":.36,"load_kg":1.0,"user_added":true}
    profile["ergonomic_sample_initialized"] = true

func _swap_cnc_head(kind:String) -> void:
    for id in station_nodes.keys():
        if str(id).begins_with("Aux_cnc_"):
            if cnc_head_node!=null:cnc_head_node.queue_free()
            var body:Node3D=station_nodes[id]
            cnc_head_node=_instantiate_model(kind,"ExchangeableCNCTool")
            body.add_child(cnc_head_node)
            cnc_head_node.position=Vector3(0,2.18,-.3)
            cnc_head_kind=kind
            return

func _next_camera() -> void:
    if virtual_cameras.is_empty():return
    active_cctv+=1
    if active_cctv>=virtual_cameras.size():
        active_cctv=-1
        camera.current=true
        if inspector_label!=null:inspector_label.text="Engineering orbit camera restored"
    else:
        virtual_cameras[active_cctv].current=true
        if inspector_label!=null:inspector_label.text="Synthetic CCTV camera %d of %d (no live video)" % [active_cctv+1,virtual_cameras.size()]

func _apply_belt_geometry() -> void:
    var length_m := float(profile.get("config",{}).get("belt_length_m",3.7))
    var width_m := float(profile.get("config",{}).get("belt_width_m",1.25))
    for id in station_nodes.keys():
        if str(id).begins_with("Aux_conveyor_"):
            station_nodes[id].scale=Vector3(length_m/3.8,1,width_m/1.4)
    for body in conveyor_bodies:
        var shape: CollisionShape3D=body.get_child(0)
        if shape!=null and shape.shape is BoxShape3D:
            shape.shape.size=Vector3(length_m,.12,width_m)
        var visible_belt: MeshInstance3D=body.get_child(1)
        if visible_belt!=null and visible_belt.mesh is BoxMesh:
            visible_belt.mesh.size=Vector3(length_m,.14,width_m)

func _resize_workers(n: int) -> void:
    # Simple avatars, not articulated biomechanics or a calibrated workforce model.
    var target:=clampi(n,0,60) if not bool(profile.get("empty_factory",false)) else 0
    while people_nodes.size()>target:
        var person: Node3D=people_nodes.pop_back()
        person.queue_free()
    var assignments: Array=["trim","optical_sort","bagger","casepack","receiving","palletizer","wash","peeler","cutter","freezer"]
    while people_nodes.size()<target:
        var index:=people_nodes.size()
        var id: String=assignments[index%assignments.size()]
        var person:=_instantiate_model("human","Worker_%02d" % index)
        model_root.add_child(person)
        var pos: Vector3=station_nodes[id].position if station_nodes.has(id) else Vector3.ZERO
        person.position=pos+Vector3(2.15+floor(float(index)/10)*0.38,0,1.6+(index%4)*.42)
        people_nodes.append(person)
    visual_staff=target

func _add_physics() -> void:
    # Uses the real Godot RigidBody3D/StaticBody3D solver, but collision behavior
    # is demonstrative and has not been validated against industrial measurements.
    var floor_body:=StaticBody3D.new()
    floor_body.name="PhysicalFloor"
    model_root.add_child(floor_body)
    var floor_shape:=CollisionShape3D.new()
    var floor_box:=BoxShape3D.new()
    floor_box.size=Vector3(60,.2,32)
    floor_shape.shape=floor_box
    floor_shape.position=Vector3(0,-.1,0)
    floor_body.add_child(floor_shape)
    for x in ([] if bool(profile.get("empty_factory",false)) else [-6.0,4.0]):
        var belt:=StaticBody3D.new()
        belt.name="MovingConveyorSurface"
        belt.position=Vector3(x,1.12,-12.0)
        belt.constant_linear_velocity=Vector3(.55,0,0)
        model_root.add_child(belt)
        var shape:=CollisionShape3D.new()
        var box:=BoxShape3D.new()
        box.size=Vector3(3.7,.12,1.25)
        shape.shape=box
        belt.add_child(shape)
        var material:=PhysicsMaterial.new()
        material.friction=1.0
        belt.physics_material_override=material
        _make_box(belt,Vector3(3.7,.14,1.25),Vector3.ZERO,Color("345f6d"),"BeltSurface")
        conveyor_bodies.append(belt)
    if not bool(profile.get("empty_factory",false)):_create_crate()

func _create_crate() -> void:
    var crate:=RigidBody3D.new()
    crate.name="PhysicalCarton_%02d" % crates.size()
    crate.mass=2.0
    crate.position=Vector3(-7.2,1.65,-12)
    var physical:=PhysicsMaterial.new()
    physical.friction=1.0
    crate.physics_material_override=physical
    model_root.add_child(crate)
    var shape:=CollisionShape3D.new()
    var box:=BoxShape3D.new()
    box.size=Vector3(.55,.36,.44)
    shape.shape=box
    crate.add_child(shape)
    _make_box(crate,Vector3(.55,.36,.44),Vector3.ZERO,Color("c69764"),"BoxMesh")
    crates.append(crate)

func _build_articulated_robot() -> void:
    # Separate animated articulated proxy next to the catalog model.
    var base := Node3D.new()
    base.name = "JointedRobotDemonstrator"
    base.position = Vector3(12,0,12)
    model_root.add_child(base)
    var parent := base
    var offset := Vector3(0,.38,0)
    for j in range(6):
        var pivot := Node3D.new()
        pivot.name = "J%d" % (j+1)
        parent.add_child(pivot)
        pivot.position = offset
        robot_joints.append(pivot)
        var material_color := Color("398fbf") if j % 2 == 0 else Color("e4a65a")
        var link_length := 0.30 if j < 3 else 0.18
        _make_box(pivot,Vector3(.13,link_length,.13),Vector3(0,link_length/2,0),material_color,"Link%d"%j)
        parent = pivot
        offset = Vector3(0,link_length,0)

func _build_virtual_cameras() -> void:
    for i in range(4):
        var mount := Node3D.new()
        mount.name = "VirtualCamera_%d" % i
        mount.position = Vector3(-22 + i*14,6.0,-14.5 if i%2 == 0 else 14.5)
        model_root.add_child(mount)
        _make_box(mount,Vector3(.45,.22,.22),Vector3.ZERO,Color("304251"),"CameraBody")
        _make_box(mount,Vector3(.14,.13,.05),Vector3(0,0,-.14),Color("65c2e3"),"Lens")
        var cctv:=Camera3D.new()
        cctv.name="Synthetic_CCTV_" + str(i+1)
        cctv.fov=68
        cctv.current=false
        mount.add_child(cctv)
        cctv.look_at(Vector3(-20+i*14,0,0),Vector3.UP)
        virtual_cameras.append(cctv)
    for i in range(2):
        var gate := Node3D.new()
        gate.name="VirtualRFIDPortal_%d" % i
        gate.position = Vector3(-17+i*34,0,10.5)
        model_root.add_child(gate)
        for x in [-1,1]:
            _make_box(gate,Vector3(.13,2.7,.18),Vector3(x,1.35,0),Color("4db8cd"),"RFIDPost")
        _make_box(gate,Vector3(2.13,.14,.19),Vector3(0,2.67,0),Color("4db8cd"),"RFIDHeader")

func _process(delta: float) -> void:
    if not simulation_running:
        return
    var step := delta * speed_multiplier
    time_s += step
    if factory_motion_player!=null:
        factory_motion_player.call("set_time",time_s)
    for i in range(forklift_nodes.size()):
        var vehicle := forklift_nodes[i]
        var t := fposmod(time_s*float(profile.get("config",{}).get("forklift_speed_mps",.9))/105.0 + i*.43,1.0)
        # Virtual transport is kinematic and does not implement real pedestrian safety.
        var routes: Array=profile.get("fleet_paths_world", [])
        if i < routes.size() and routes[i].size()>1:
            var path: Array=routes[i]
            var count: int=path.size()
            var speed := float(profile.get("config",{}).get("forklift_speed_mps",.9))
            var total: float=float((count-1)*2)
            var u: float=fposmod(time_s*speed+float(i)*8.0,total)
            var ascending := u<=float(count-1)
            var index_f: float=u if ascending else total-u
            var j: int=clampi(int(floor(index_f)),0,count-2)
            var frac: float=clampf(index_f-float(j),0,1)
            var a:=Vector3(float(path[j][0]),0,float(path[j][1]))
            var b:=Vector3(float(path[j+1][0]),0,float(path[j+1][1]))
            vehicle.position=a.lerp(b,frac)
            var direction: Vector3=b-a if ascending else a-b
            vehicle.rotation.y=atan2(-direction.z,direction.x)
        else:
            vehicle.position=Vector3(-26 + i*3 + sin(time_s*.1)*2,0,12)

    if material_flow_locations.size()>1:
        var intervals: int=material_flow_locations.size()-1
        for i in range(material_flow_nodes.size()):
            var along:float=fposmod(time_s*float(profile.get("config",{}).get("conveyor_speed_mps",.55))*.2+float(i)*.61,float(intervals))
            var seg:int=clampi(int(floor(along)),0,intervals-1)
            var blend:float=along-float(seg)
            material_flow_nodes[i].position=material_flow_locations[seg].lerp(material_flow_locations[seg+1],blend)
            material_flow_nodes[i].visible=seg<16
            material_flow_nodes[i].scale=Vector3(.8,.8,.8) if seg<9 else Vector3(1.2,.42,.42)
    for i in range(people_nodes.size()):
        people_nodes[i].position.y = abs(sin(time_s*2.0 + i))*.025
    for i in range(forklift_nodes.size()):
        var v: Node3D=forklift_nodes[i]
        for gate_x in [-17.0,17.0]:
            var key: String=str(i)+":"+str(gate_x)
            if abs(v.position.x-gate_x)<0.5 and abs(v.position.z-10.5)<2.2:
                var last: float=float(rfid_last_seen.get(key,-1000.0))
                if time_s-last>12:
                    rfid_last_seen[key]=time_s
                    rfid_event_total+=1
                    if inspector_label!=null:
                        inspector_label.text="SYNTHETIC RFID: virtual FL-%02d at gate X %.0fm (event %d)" % [i+1,gate_x,rfid_event_total]
    for i in range(robot_joints.size()):
        if i%2 == 0:
            robot_joints[i].rotation.z = sin(time_s*.27+i)*.4
        else:
            robot_joints[i].rotation.x = sin(time_s*.2+i)*.3
    for belt in conveyor_bodies:
        belt.constant_linear_velocity=Vector3(float(profile.get("config",{}).get("conveyor_speed_mps",.55)),0,0)
    crate_timer+=step
    if not bool(profile.get("empty_factory",false)) and crate_timer>9.0 and crates.size()<12:
        crate_timer=0.0
        _create_crate()
    for crate in crates.duplicate():
        if crate.global_position.y < -2 or crate.global_position.x > 27:
            crates.erase(crate)
            crate.queue_free()
    # Virtual thermal response is an uncalibrated lumped-control illustration.
    var target := float(profile.get("config",{}).get("fryer_target_c",173.0))
    var error := target-thermal_current
    thermal_integral=clampf(thermal_integral+error*step,-400,400)
    var command := clampf(1.9*error+.026*thermal_integral,0,100)
    thermal_current += (command*.1+(20-thermal_current)*.012-.01)*step
    if status_label != null:
        if bool(profile.get("empty_factory",false)):
            status_label.text="EMPTY MODULAR HALL  |  %d placed blocks  |  synthetic geometry only" % station_nodes.size()
        else:
            status_label.text = "SYNTHETIC 3D  |  t %.0fs  |  Fryer %.1f°C / %.1f°C  |  %d staff  |  %d AGVs" % [time_s,thermal_current,target,people_nodes.size(),forklift_nodes.size()]
    if fps_label != null:
        fps_label.text = "%d FPS · Godot viewport" % Engine.get_frames_per_second()

func _update_camera() -> void:
    if camera == null: return
    var horizontal := cos(angle_elevation)
    var ray := Vector3(cos(angle_azimuth)*horizontal,sin(angle_elevation),sin(angle_azimuth)*horizontal)
    camera.position=camera_target+ray*camera_distance
    camera.look_at(camera_target,Vector3.UP)

func _unhandled_input(event: InputEvent) -> void:
    if event is InputEventKey and event.pressed and event.keycode == KEY_F6:
        _save()
        get_tree().change_scene_to_file("res://scenes/BlockCatalog.tscn")
        return
    if event is InputEventKey and event.pressed and event.keycode == KEY_F7:
        get_tree().change_scene_to_file("res://scenes/ReferenceCell.tscn")
        return
    if event is InputEventKey and event.pressed and event.keycode == KEY_F4:
        get_tree().change_scene_to_file("res://scenes/EquipmentShowroom.tscn")
        return
    if event is InputEventMouseButton:
        if event.button_index == MOUSE_BUTTON_WHEEL_UP and event.pressed:
            camera_distance=clampf(camera_distance*.9,5,125)
            _update_camera()
        elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN and event.pressed:
            camera_distance=clampf(camera_distance*1.1,5,125)
            _update_camera()
        elif event.button_index == MOUSE_BUTTON_LEFT and event.pressed:
            if edit_enabled and selected_id != "":
                dragging=true
            else:
                _pick_at(event.position)
        elif event.button_index == MOUSE_BUTTON_LEFT and not event.pressed:
            dragging=false
    elif event is InputEventMouseMotion:
        if dragging and edit_enabled and selected_id != "":
            _drag_to(event.position)
        elif Input.is_mouse_button_pressed(MOUSE_BUTTON_RIGHT):
            angle_azimuth -= event.relative.x*.007
            angle_elevation=clampf(angle_elevation-event.relative.y*.005,.08,1.42)
            _update_camera()
        elif Input.is_mouse_button_pressed(MOUSE_BUTTON_MIDDLE):
            var side := camera.global_transform.basis.x
            var up := camera.global_transform.basis.y
            camera_target+=(-side*event.relative.x+up*event.relative.y)*camera_distance*.0009
            _update_camera()
    elif event is InputEventKey and event.pressed and not event.echo:
        if event.keycode == KEY_SPACE:
            simulation_running = not simulation_running
        elif event.keycode == KEY_E:
            edit_enabled=not edit_enabled
        elif event.keycode == KEY_F and selected_id != "":
            camera_target=station_nodes[selected_id].position
            camera_distance=12
            _update_camera()
        elif event.keycode == KEY_R and selected_id != "":
            _rotate_selected()
        elif event.keycode == KEY_DELETE and selected_id != "":
            _remove_selected()
        elif event.keycode == KEY_D and event.shift_pressed and selected_id != "":
            _duplicate_selected()
        elif event.keycode == KEY_ESCAPE:
            dragging=false
            edit_enabled=false

func _pick_at(screen_pos: Vector2) -> void:
    var nearest := 45.0
    var nearest_id := ""
    for id in station_nodes.keys():
        var target: Vector3=station_nodes[id].global_position + Vector3(0,1.35,0)
        if camera.is_position_behind(target): continue
        var d: float=camera.unproject_position(target).distance_to(screen_pos)
        if d < nearest:
            nearest=d
            nearest_id=str(id)
    if nearest_id != "":
        _select(nearest_id)

func _drag_to(screen_pos: Vector2) -> void:
    if not station_nodes.has(selected_id):return
    var origin := camera.project_ray_origin(screen_pos)
    var direction := camera.project_ray_normal(screen_pos)
    var intersection = Plane(Vector3.UP,0).intersects_ray(origin,direction)
    if intersection == null:return
    var pt: Vector3=intersection
    var bounds:Vector2=_model_footprint(selected_id)
    var nx := snappedf(clampf(pt.x,-HALL_X/2+bounds.x/2+.3,HALL_X/2-bounds.x/2-.3),GRID_M)
    var nz := snappedf(clampf(pt.z,-HALL_Z/2+bounds.y/2+.3,HALL_Z/2-bounds.y/2-.3),GRID_M)
    var moving_size := _model_footprint(selected_id)
    for id in station_nodes.keys():
        if id==selected_id:continue
        if _is_worker(selected_id) or _is_worker(str(id)):
            continue
        var other: Vector3=station_nodes[id].position
        var other_size := _model_footprint(str(id))
        if abs(nx-other.x)<(moving_size.x+other_size.x)*.5+.12 and abs(nz-other.z)<(moving_size.y+other_size.y)*.5+.12:
            return
    station_nodes[selected_id].position=Vector3(nx,0,nz)
    station_info[selected_id]["position_m"]=[nx,nz]
    if selection_marker!=null:selection_marker.position=station_nodes[selected_id].position
    _refresh_inspector()
    _update_ergo_overlay()

func _select(id: String) -> void:
    if not station_nodes.has(id):return
    selected_id=id
    if selection_marker!=null:
        selection_marker.position=station_nodes[id].position
        var size:Vector2=_model_footprint(id)
        selection_marker.scale=Vector3(size.x/5.0,1,size.y/3.38)
        selection_marker.visible=true
    _refresh_inspector()
    _update_ergo_overlay()

func _refresh_inspector() -> void:
    if selected_label==null or not station_info.has(selected_id):return
    var info: Dictionary=station_info[selected_id]
    var pos: Vector3=station_nodes[selected_id].position
    selected_label.text="%s\nID: %s\nPose: X %.1fm / Z %.1fm\nEquipment: %s" % [info.get("label", selected_id),selected_id,pos.x,pos.z,info.get("kind",selected_id)]
    editing_fields=true
    var settings: Dictionary=profile.get("config",{})
    slider_speed.value=float(settings.get("forklift_speed_mps",.9))
    slider_belt.value=float(settings.get("conveyor_speed_mps",.55))
    slider_length.value=float(settings.get("belt_length_m",3.7))
    slider_width.value=float(settings.get("belt_width_m",1.25))
    slider_temp.value=float(settings.get("fryer_target_c",173))
    slider_staff.value=float(settings.get("workforce_total",23))
    editing_fields=false
    _refresh_values()
    _refresh_block_scale_tools()
    _show_ergo_tools()

func _refresh_values() -> void:
    if slider_values != null:
        slider_values.text="Vehicle %.2f m/s   |   Belt %.2f m/s\nBelt %.1fm × %.1fm | Fryer %.0f °C\nPlanned staff %.0f" % [slider_speed.value,slider_belt.value,slider_length.value,slider_width.value,slider_temp.value,slider_staff.value]

func _set_parameter(_value: float) -> void:
    if editing_fields:return
    if not profile.has("config"):profile["config"]={}
    profile["config"]["forklift_speed_mps"]=slider_speed.value
    profile["config"]["conveyor_speed_mps"]=slider_belt.value
    profile["config"]["belt_length_m"]=slider_length.value
    profile["config"]["belt_width_m"]=slider_width.value
    profile["config"]["fryer_target_c"]=slider_temp.value
    profile["config"]["workforce_total"]=int(slider_staff.value)
    _resize_workers(int(slider_staff.value))
    _apply_belt_geometry()
    _refresh_values()

func _save() -> void:
    var records: Array=[]
    for id in station_info.keys():
        var item: Dictionary=station_info[id].duplicate(true)
        if station_nodes.has(id):
            item["position_m"]=[station_nodes[id].position.x,station_nodes[id].position.z]
            item["yaw_deg"]=station_nodes[id].rotation_degrees.y
        records.append(item)
    profile["stages"]=records
    var file:=FileAccess.open(SAVE_FILE, FileAccess.WRITE)
    if file!=null:
        file.store_string(JSON.stringify(profile,"  "))
        file.close()
        if inspector_label!=null:inspector_label.text="Saved editable layout to user://forge_factory_layout.json"

func _backup_user_layout() -> void:
    if FileAccess.file_exists(SAVE_FILE):
        var current:String=ProjectSettings.globalize_path(SAVE_FILE)
        var backup:String=ProjectSettings.globalize_path("user://forge_factory_backup_"+str(int(Time.get_unix_time_from_system()))+".json")
        DirAccess.copy_absolute(current,backup)

func _new_blank_hall() -> void:
    _backup_user_layout()
    var empty:Dictionary={"schema_version":"forgetwin-godot-factory-v1","origin":"SIMULATED","plant":"Blank Modular Factory","units":"metres, kg, s, C","stages":[],"config":{"workforce_total":0,"conveyor_speed_mps":.55,"forklift_speed_mps":.8,"belt_length_m":3.7,"belt_width_m":1.25,"fryer_target_c":173},"fleet_paths_world":[],"ergonomic_sample_initialized":true,"empty_factory":true}
    var f:=FileAccess.open(SAVE_FILE,FileAccess.WRITE)
    if f!=null:
        f.store_string(JSON.stringify(empty,"  "));f.close()
        get_tree().reload_current_scene()

func _restore_example_factory() -> void:
    _backup_user_layout()
    DirAccess.remove_absolute(ProjectSettings.globalize_path(SAVE_FILE))
    get_tree().reload_current_scene()

func _confirm_factory_reset(blank:bool) -> void:
    var dialog:=ConfirmationDialog.new()
    dialog.title="Replace current factory layout?"
    dialog.dialog_text="A timestamped backup of the current saved layout will be written before switching. Unsaved edits may be lost."
    add_child(dialog)
    dialog.confirmed.connect(func():
        if blank:_new_blank_hall()
        else:_restore_example_factory()
    )
    dialog.canceled.connect(func():dialog.queue_free())
    dialog.popup_centered()

func _load_pending_library_block() -> void:
    var path := "user://forge_pending_block.json"
    if not FileAccess.file_exists(path):return
    var f:=FileAccess.open(path, FileAccess.READ)
    if f==null:return
    var selection=JSON.parse_string(f.get_as_text())
    f.close()
    DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
    if typeof(selection) == TYPE_DICTIONARY:
        var key:String=str(selection.get("id",""))
        if catalog_assets.has(key):
            current_asset_kind=key
            _add_equipment()
            if inspector_label!=null:inspector_label.text="Added from 3D block gallery: " + str(catalog_assets[key].get("name",key))

func _find_available_placement(kind:String) -> Vector3:
    var dims: Array=catalog_assets.get(kind, {}).get("footprint_m",[2.4,1.8])
    var w:float=float(dims[0]);var d:float=float(dims[1])
    for ring in range(17):
        for i in range(24):
            var a:float=float(i)*TAU/24.0
            var x:float=snappedf(camera_target.x+ring*1.6*cos(a),GRID_M)
            var z:float=snappedf(camera_target.z+ring*1.6*sin(a),GRID_M)
            if abs(x)+w*.5>HALL_X*.5-.4 or abs(z)+d*.5>HALL_Z*.5-.4:continue
            var free:=true
            for id in station_nodes.keys():
                if kind.begins_with("worker_") or _is_worker(str(id)):continue
                var at:Vector3=station_nodes[id].position
                var other_size:Vector2=_model_footprint(str(id))
                if abs(x-at.x)<(w+other_size.x)*.5+.15 and abs(z-at.z)<(d+other_size.y)*.5+.15:
                    free=false;break
            if free:return Vector3(x,0,z)
    return Vector3(0,0,-13.0)

func _add_equipment() -> void:
    var kind := current_asset_kind
    if kind == "":return
    var newid := "custom_%s_%04d" % [kind.replace("/","_"),station_nodes.size()]
    while station_nodes.has(newid):newid += "x"
    var model := _instantiate_model(kind,newid)
    model.position = _find_available_placement(kind)
    model_root.add_child(model)
    station_nodes[newid] = model
    var label: String = str(catalog_assets.get(kind, {}).get("name", "Custom " + kind))
    station_info[newid] = {"id":newid,"label":label,"kind":kind,"position_m":[model.position.x,model.position.z],"yaw_deg":0,"capacity_kg_h":0,"workers":0,"user_added":true,"visual_scale":[1.0,1.0,1.0],
      "height_m":1.72,"work_height_m":.95,"task_distance_m":.38,"load_kg":1.0}
    edit_enabled = true
    _select(newid)
    if inspector_label != null:inspector_label.text = "Added " + label + " — drag in edit mode, [R] rotate, [Shift+D] duplicate"

func _remove_selected() -> void:
    if selected_id == "" or not station_nodes.has(selected_id):return
    if not station_info.get(selected_id, {}).get("user_added", false):
        if inspector_label!=null:inspector_label.text="Baseline production assets cannot be removed in this editor"
        return
    var old_id := selected_id
    station_nodes[old_id].queue_free()
    station_nodes.erase(old_id)
    station_info.erase(old_id)
    selected_id=""
    if selection_marker!=null:selection_marker.visible=false
    if ergo_overlay!=null:ergo_overlay.visible=false
    if selected_label!=null:selected_label.text="Removed " + old_id

func _rotate_selected() -> void:
    if station_nodes.has(selected_id):
        station_nodes[selected_id].rotation_degrees.y = fposmod(station_nodes[selected_id].rotation_degrees.y+90,360)
        station_info[selected_id]["yaw_deg"]=station_nodes[selected_id].rotation_degrees.y
        _refresh_inspector()

func _duplicate_selected() -> void:
    if not station_nodes.has(selected_id):return
    var old: Dictionary=station_info[selected_id]
    current_asset_kind=str(old.get("kind","conveyor"))
    _add_equipment()
    station_nodes[selected_id].position = _find_available_placement(current_asset_kind)
    station_info[selected_id]["position_m"]=[station_nodes[selected_id].position.x,station_nodes[selected_id].position.z]
    _refresh_inspector()

func _filter_catalog(_unused="") -> void:
    if picker==null:return
    var text_query := catalog_search.text.strip_edges().to_lower() if catalog_search!=null else ""
    var requested := selected_family
    picker.clear()
    picker_asset_ids.clear()
    # Older generic assets remain available alongside 36 new modular machines.
    if requested=="All categories" and text_query=="":
        for key in ["conveyor","cobot","cnc","forklift","rack","bagger","wash"]:
            picker.add_item("Legacy / " + key)
            picker_asset_ids.append(key)
    for key in catalog_assets.keys():
        var info: Dictionary=catalog_assets[key]
        var category: String=str(info.get("category",""))
        var title: String=str(info.get("name",key))
        if requested!="All categories" and category!=requested:continue
        if text_query!="" and not (title.to_lower().contains(text_query) or key.contains(text_query)):continue
        picker.add_item(title)
        picker_asset_ids.append(str(key))
    for file_name in DirAccess.get_files_at("res://assets/custom"):
        if file_name.to_lower().ends_with(".glb"):
            var entry: String="custom/" + file_name.trim_suffix(".glb")
            if (requested=="All categories") and (text_query=="" or entry.contains(text_query)):
                picker.add_item("Imported / " + entry)
                picker_asset_ids.append(entry)
    if picker_asset_ids.size()>0:
        current_asset_kind=str(picker_asset_ids[0])
        picker.select(0)
    else:
        current_asset_kind=""

func _on_catalog_choice(index:int) -> void:
    if index>=0 and index<picker_asset_ids.size():
        current_asset_kind=str(picker_asset_ids[index])

func _scale_slider(parent:Node,title:String,minimum:float,maximum:float,increment:float) -> HSlider:
    var label:=Label.new();label.text=title;parent.add_child(label)
    var slider:=HSlider.new();slider.min_value=minimum;slider.max_value=maximum;slider.step=increment
    slider.custom_minimum_size=Vector2(290,22);parent.add_child(slider)
    return slider

func _refresh_block_scale_tools() -> void:
    if block_scale_group==null:return
    var info:Dictionary=station_info.get(selected_id,{})
    var active:bool=catalog_assets.has(str(info.get("kind","")))
    block_scale_group.visible=active
    if not active:return
    var scales:Array=info.get("visual_scale",[1.0,1.0,1.0])
    block_scale_editing=true
    block_scale_length.value=float(scales[0])
    block_scale_height.value=float(scales[1])
    block_scale_width.value=float(scales[2])
    block_scale_editing=false
    _apply_block_scale(false)

func _apply_block_scale(_changed=true) -> void:
    if block_scale_editing or not station_nodes.has(selected_id):return
    var factor:=Vector3(block_scale_length.value,block_scale_height.value,block_scale_width.value)
    station_nodes[selected_id].scale=factor
    station_info[selected_id]["visual_scale"]=[factor.x,factor.y,factor.z]
    if block_scale_values!=null:
        var dims:Vector2=_model_footprint(selected_id)
        block_scale_values.text="Visual scale %.2f × %.2f × %.2f; footprint ≈ %.2f × %.2f m\nVISUAL RESIZING ONLY — not machine redesign" % [factor.x,factor.y,factor.z,dims.x,dims.y]
    if selection_marker!=null:
        var d:Vector2=_model_footprint(selected_id)
        selection_marker.scale=Vector3(d.x/5.0,1,d.y/3.38)
    _update_ergo_overlay()

func _show_ergo_tools() -> void:
    if ergo_group==null:return
    var active := _is_worker(selected_id) or _is_workbench(selected_id)
    ergo_group.visible=active
    if not active:return
    var e: Dictionary=station_info[selected_id]
    ergo_editing=true
    ergo_height_slider.value=float(e.get("height_m",1.72))
    ergo_bench_slider.value=float(e.get("work_height_m",.95))
    ergo_target_slider.value=float(e.get("task_distance_m",.38))
    ergo_load_slider.value=float(e.get("load_kg",1.0))
    ergo_editing=false
    _refresh_ergo_status()

func _ergo_slider(parent:Node, title:String, lower:float, upper:float, tick:float) -> HSlider:
    var t:=Label.new();t.text=title;parent.add_child(t)
    var s:=HSlider.new()
    s.min_value=lower;s.max_value=upper;s.step=tick;s.custom_minimum_size=Vector2(290,22)
    s.value_changed.connect(_change_ergo)
    parent.add_child(s)
    return s

func _change_ergo(_v:float) -> void:
    if ergo_editing or not station_info.has(selected_id):return
    var e: Dictionary=station_info[selected_id]
    e["height_m"]=ergo_height_slider.value
    e["work_height_m"]=ergo_bench_slider.value
    e["task_distance_m"]=ergo_target_slider.value
    e["load_kg"]=ergo_load_slider.value
    _refresh_ergo_status()
    if _is_worker(selected_id):
        var target_h:float=float(station_info[selected_id].get("height_m",1.72))
        var nominal:float=1.28 if str(station_info[selected_id].get("kind",""))=="worker_seated" else 1.80
        station_nodes[selected_id].scale.y=target_h/nominal
        station_info[selected_id]["visual_scale"]=[station_nodes[selected_id].scale.x,station_nodes[selected_id].scale.y,station_nodes[selected_id].scale.z]
    elif _is_workbench(selected_id):
        station_nodes[selected_id].scale.y=ergo_bench_slider.value/.94
        station_info[selected_id]["visual_scale"]=[station_nodes[selected_id].scale.x,station_nodes[selected_id].scale.y,station_nodes[selected_id].scale.z]
    _update_ergo_overlay()

func _refresh_ergo_status() -> void:
    if ergo_status==null or not station_info.has(selected_id):return
    if _is_workbench(selected_id):
        ergo_status.text="Conceptual workstation: adjustable working surface %.2f m.
Set worker properties on an adjacent worker avatar." % [ergo_bench_slider.value]
        return
    var h: float=ergo_height_slider.value
    var neutral:float=h*.23
    var maximum:float=h*.36
    var reach:float=ergo_target_slider.value
    var elbow:float=h*.62 if str(station_info[selected_id].get("kind",""))!="worker_seated" else .45+h*.17
    var deviation:float=abs(ergo_bench_slider.value-elbow)
    var load:float=ergo_load_slider.value
    var warnings: Array=[]
    if reach>maximum:warnings.append("Target outside illustrative reach envelope")
    elif reach>neutral:warnings.append("Extended reach: move materials closer")
    if deviation>.20:warnings.append("Large work-height deviation from estimated elbow height")
    elif deviation>.10:warnings.append("Consider adjusting workstation height")
    if load>10:warnings.append("Heavy manual task: request a formal handling assessment")
    elif load>5:warnings.append("Manual load deserves review")
    var summary: String="REVIEW" if warnings.size()>0 else "WITHIN ILLUSTRATIVE LIMITS"
    ergo_status.text="%s
Estimated elbow %.2fm · preferred reach ≤ %.2fm · nominal limit %.2fm
%s
Screening only — not RULA, REBA, ISO 11228 or certification" % [summary,elbow,neutral,maximum,"; ".join(warnings) if warnings.size()>0 else "No screening flags for this simplified task"]

func _update_ergo_overlay() -> void:
    if ergo_overlay==null:return
    if not _is_worker(selected_id):
        ergo_overlay.visible=false
        return
    ergo_overlay.visible=true
    var info:Dictionary=station_info[selected_id]
    var h:float=float(info.get("height_m",1.72))
    var neutral:float=h*.23
    var maxreach:float=h*.36
    var task:float=float(info.get("task_distance_m",.38))
    var bench:float=float(info.get("work_height_m",.95))
    ergo_overlay.position=station_nodes[selected_id].position
    for child in ergo_overlay.get_children():child.queue_free()
    for entry in [[neutral,Color(0.27,0.82,0.48,.20)],[maxreach,Color(0.95,0.72,0.27,.11)]]:
        var ring:=MeshInstance3D.new()
        var disc:=CylinderMesh.new()
        disc.top_radius=entry[0];disc.bottom_radius=entry[0];disc.height=.012
        ring.mesh=disc
        var mat:=StandardMaterial3D.new()
        mat.transparency=BaseMaterial3D.TRANSPARENCY_ALPHA
        mat.albedo_color=entry[1]
        mat.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED
        ring.material_override=mat
        ring.position=Vector3(0,bench,.0)
        ergo_overlay.add_child(ring)
    var marker:=MeshInstance3D.new()
    var sphere:=SphereMesh.new();sphere.radius=.075;sphere.height=.15
    marker.mesh=sphere
    var m:=StandardMaterial3D.new()
    m.albedo_color=Color("e94c53") if task>maxreach else Color("45b48a")
    marker.material_override=m
    marker.position=Vector3(0,bench,-task)
    ergo_overlay.add_child(marker)

func _assign_nearest_station() -> void:
    if not _is_worker(selected_id):return
    var origin:Vector3=station_nodes[selected_id].position
    var best:float=INF;var nearest:String=""
    for id in station_nodes.keys():
        if id==selected_id or _is_worker(str(id)):continue
        var d:float=origin.distance_to(station_nodes[id].position)
        if d<best:best=d;nearest=str(id)
    if nearest!="":
        station_info[selected_id]["assigned_to"]=nearest
        if inspector_label!=null:inspector_label.text="Worker assigned to " + nearest + " (distance %.2fm; NOT automatically safe)" % best

func _make_button(parent: Node, title:String, callback:Callable) -> Button:
    var button:=Button.new()
    button.text=title
    button.pressed.connect(callback)
    parent.add_child(button)
    return button

func _slider(parent:Node, title:String, a:float,b:float,step_value:float) -> HSlider:
    var label:=Label.new()
    label.text=title
    parent.add_child(label)
    var item:=HSlider.new()
    item.min_value=a
    item.max_value=b
    item.step=step_value
    item.custom_minimum_size=Vector2(290,22)
    parent.add_child(item)
    item.value_changed.connect(_set_parameter)
    return item

func _build_ui() -> void:
    var ui:=CanvasLayer.new()
    ui.name="OperatorInterface"
    add_child(ui)
    var root:=Control.new()
    root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    ui.add_child(root)
    root.mouse_filter=Control.MOUSE_FILTER_IGNORE
    var sidebar:=PanelContainer.new()
    sidebar.anchor_left=0
    sidebar.anchor_top=0
    sidebar.anchor_right=0
    sidebar.anchor_bottom=1
    sidebar.offset_left=18
    sidebar.offset_top=18
    sidebar.offset_right=354
    sidebar.offset_bottom=-18
    root.add_child(sidebar)
    var padding:=MarginContainer.new()
    padding.add_theme_constant_override("margin_left",16)
    padding.add_theme_constant_override("margin_right",16)
    padding.add_theme_constant_override("margin_top",15)
    padding.add_theme_constant_override("margin_bottom",15)
    sidebar.add_child(padding)
    var scroll := ScrollContainer.new()
    scroll.size_flags_vertical=Control.SIZE_EXPAND_FILL
    scroll.horizontal_scroll_mode=ScrollContainer.SCROLL_MODE_DISABLED
    padding.add_child(scroll)
    var column:=VBoxContainer.new()
    column.add_theme_constant_override("separation",9)
    column.custom_minimum_size=Vector2(306,0)
    scroll.add_child(column)
    var heading:=Label.new()
    heading.text="FORGETWIN /  INTEGRATED FACTORY 0.12"
    heading.add_theme_font_size_override("font_size",19)
    column.add_child(heading)
    var subheading:=Label.new()
    subheading.text="Detailed CNC · Cobot · Conveyor · 36 modular blocks\nRobotics Lab path replay | synthetic"
    column.add_child(subheading)
    column.add_child(HSeparator.new())
    selected_label=Label.new()
    selected_label.text="Click an asset in the 3D scene"
    column.add_child(selected_label)
    _make_button(column,"Focus selection [F]",func():
        if selected_id!="":
            camera_target=station_nodes[selected_id].position
            camera_distance=11
            _update_camera()
    )
    _make_button(column,"Edit / orbit mode [E]",func():edit_enabled=not edit_enabled)
    _make_button(column,"Save layout & parameters",_save)
    _make_button(column,"New blank modular hall",func():_confirm_factory_reset(true))
    _make_button(column,"Restore original fries demo",func():_confirm_factory_reset(false))
    var view_label:=Label.new()
    view_label.text="CAMERA PRESETS"
    column.add_child(view_label)
    var views:=GridContainer.new()
    views.columns=2
    column.add_child(views)
    for item in [["Overview",0],["Intake",1],["Fry line",2],["Packaging",3],["Warehouse",4]]:
        var view_id:int=int(item[1])
        _make_button(views,str(item[0]),func():_set_camera_preset(view_id))
    _make_button(column,"Cycle virtual CCTV viewpoints",_next_camera)
    _make_button(column,"Pause / resume [Space]",func():simulation_running=not simulation_running)
    column.add_child(HSeparator.new())
    var time_label:=Label.new()
    time_label.text="TIME SCALE"
    column.add_child(time_label)
    var time_opts:=HBoxContainer.new()
    column.add_child(time_opts)
    for rate in [.25,1.0,2.0,5.0]:
        var sim_rate:float=rate
        _make_button(time_opts,"%.2gx" % sim_rate,func():speed_multiplier=sim_rate)
    slider_speed=_slider(column,"Forklift travel speed",.1,2.0,.05)
    slider_belt=_slider(column,"Conveyor belt speed",.05,2.0,.05)
    slider_length=_slider(column,"Conveyor length (m)",2,8,.25)
    slider_width=_slider(column,"Conveyor width (m)",.5,2,.1)
    slider_temp=_slider(column,"Illustrative fryer setpoint",120,210,1)
    slider_staff=_slider(column,"Planned workers",0,80,1)
    slider_values=Label.new()
    column.add_child(slider_values)
    column.add_child(HSeparator.new())
    var choose:=Label.new()
    choose.text="MODULAR MACHINE LIBRARY — 36 blocks"
    column.add_child(choose)
    family_picker=OptionButton.new()
    family_picker.add_item("All categories")
    for cat in catalog_categories:family_picker.add_item(str(cat))
    family_picker.item_selected.connect(func(index:int):
        selected_family=family_picker.get_item_text(index)
        _filter_catalog()
    )
    column.add_child(family_picker)
    catalog_search=LineEdit.new()
    catalog_search.placeholder_text="Search 36 machines + people..."
    catalog_search.text_changed.connect(_filter_catalog)
    column.add_child(catalog_search)
    picker=OptionButton.new()
    picker.item_selected.connect(_on_catalog_choice)
    column.add_child(picker)
    _filter_catalog()
    _make_button(column,"Add selected block to factory",_add_equipment)
    block_scale_group=VBoxContainer.new();column.add_child(block_scale_group)
    var title_scale:=Label.new();title_scale.text="SELECTED BLOCK / VISUAL DIMENSIONS";block_scale_group.add_child(title_scale)
    block_scale_length=_scale_slider(block_scale_group,"X length scale",.6,1.7,.05)
    block_scale_height=_scale_slider(block_scale_group,"Y height scale",.6,1.7,.05)
    block_scale_width=_scale_slider(block_scale_group,"Z width scale",.6,1.7,.05)
    # Slider helper binds the ergonomic callback; also bind block-specific scaling.
    for slider in [block_scale_length,block_scale_height,block_scale_width]:slider.value_changed.connect(func(_v:float):_apply_block_scale())
    block_scale_values=Label.new();block_scale_values.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    block_scale_group.add_child(block_scale_values)
    block_scale_group.visible=false
    _make_button(column,"Detailed reference CNC / Cobot / Conveyor [F7]",func():
        _save()
        get_tree().change_scene_to_file("res://scenes/ReferenceCell.tscn")
    )
    _make_button(column,"36-machine gallery [F6]",func():
        _save()
        get_tree().change_scene_to_file("res://scenes/BlockCatalog.tscn")
    )
    var edit_tools:=HBoxContainer.new();column.add_child(edit_tools)
    _make_button(edit_tools,"Rotate [R]",_rotate_selected)
    _make_button(edit_tools,"Copy",_duplicate_selected)
    _make_button(edit_tools,"Remove",_remove_selected)
    var ergo_title:=Label.new();ergo_title.text="HUMANS & ERGONOMIC STATION";column.add_child(ergo_title)
    ergo_group=VBoxContainer.new();column.add_child(ergo_group)
    ergo_height_slider=_ergo_slider(ergo_group,"Worker height (m)",1.48,2.02,.01)
    ergo_bench_slider=_ergo_slider(ergo_group,"Work surface / target height (m)",.55,1.42,.01)
    ergo_target_slider=_ergo_slider(ergo_group,"Horizontal task reach (m)",.10,1.10,.01)
    ergo_load_slider=_ergo_slider(ergo_group,"Task load (kg)",0,25,.5)
    _make_button(ergo_group,"Assign worker to nearest machine",_assign_nearest_station)
    ergo_status=Label.new();ergo_status.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    ergo_group.add_child(ergo_status)
    ergo_group.visible=false
    var path_header:=Label.new();path_header.text="ROBOTICS LAB / FACTORY PATH PLAYBACK";column.add_child(path_header)
    _make_button(column,"Open Python optimizer for Godot cobot",func():
        OS.shell_open("http://127.0.0.1:8765/robotpaths?workspace=godot&asset_id=godot%3Ademo_cobot")
    )
    _make_button(column,"Refresh saved optimized trajectory",func():_robot_playback_operation("refresh"))
    _make_button(column,"Refresh browser factory motion v0.47",func():_refresh_factory_motion())
    _make_button(column,"Restart global factory clock",func():
        time_s=0.0
        if factory_motion_player!=null:factory_motion_player.call("set_time",time_s)
    )
    var path_controls:=HBoxContainer.new();column.add_child(path_controls)
    _make_button(path_controls,"▶ Play / Pause",func():_robot_playback_operation("play"))
    _make_button(path_controls,"Next path",func():_robot_playback_operation("next"))
    _make_button(column,"Restart robot trajectory",func():_robot_playback_operation("restart"))
    robot_path_status=Label.new()
    robot_path_status.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    robot_path_status.text=str(robot_path_player.get("state_text")) if robot_path_player!=null else "Path player unavailable"
    column.add_child(robot_path_status)
    var path_warning:=Label.new()
    path_warning.text="CAD machine housings are static visual references.
Animated robot linkage follows DH samples, not rigged OEM geometry.
No physical robot / PLC output."
    path_warning.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    path_warning.add_theme_color_override("font_color",Color("eabb77"))
    column.add_child(path_warning)
    _make_button(column,"Next generic CNC head",func():
        var heads=["cnc_head_vertical","cnc_head_horizontal","cnc_head_laser"]
        var j: int=heads.find(cnc_head_kind)
        _swap_cnc_head(heads[(j+1)%heads.size()])
    )
    inspector_label=Label.new()
    inspector_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    inspector_label.text="Orbit RMB · Zoom scroll · Select LMB\nEdit [E], drag, rotate [R], copy [Shift+D]\nDelete user block [Delete] · gallery [F6]\nGreen/yellow reach zones are illustrative"
    column.add_child(inspector_label)
    var footer:=Label.new()
    footer.text="GENERIC SIMULATION · NO HARDWARE CONTROL\nNo biometrics, real PLC or safety validation"
    footer.add_theme_color_override("font_color",Color("eabb77"))
    column.add_child(footer)
    var bottom:=PanelContainer.new()
    bottom.anchor_left=.35
    bottom.anchor_top=1
    bottom.anchor_right=1
    bottom.anchor_bottom=1
    bottom.offset_top=-65
    bottom.offset_bottom=-18
    bottom.offset_right=-20
    root.add_child(bottom)
    status_label=Label.new()
    status_label.text="SIMULATED | Virtual factory ready"
    status_label.horizontal_alignment=HORIZONTAL_ALIGNMENT_CENTER
    status_label.vertical_alignment=VERTICAL_ALIGNMENT_CENTER
    bottom.add_child(status_label)
    var top_strip:=PanelContainer.new()
    top_strip.anchor_left=.35
    top_strip.anchor_right=1.0
    top_strip.offset_top=16
    top_strip.offset_bottom=60
    top_strip.offset_right=-20
    root.add_child(top_strip)
    var header_row:=HBoxContainer.new()
    header_row.alignment=BoxContainer.ALIGNMENT_CENTER
    header_row.add_theme_constant_override("separation",20)
    top_strip.add_child(header_row)
    var product_title:=Label.new()
    product_title.text="FORGETWIN  /  INTEGRATED 3D FACTORY v0.12"
    product_title.add_theme_font_size_override("font_size",17)
    header_row.add_child(product_title)
    fps_label=Label.new()
    fps_label.text="Godot scene · initializing"
    header_row.add_child(fps_label)
    _style_workspace()

func _style_workspace() -> void:
    # Dedicated local UI styling. No external fonts or cloud resources.
    var ui_root:=get_node_or_null("OperatorInterface")
    if ui_root==null:return
    var style:=StyleBoxFlat.new()
    style.bg_color=Color("132432ed")
    style.border_color=Color("497083")
    style.set_border_width_all(1)
    style.set_corner_radius_all(10)
    style.content_margin_left=15
    style.content_margin_right=15
    style.content_margin_top=11
    style.content_margin_bottom=11
    for item in ui_root.get_children():
        _apply_styles_recursive(item,style)

func _apply_styles_recursive(n: Node, panel_style:StyleBoxFlat) -> void:
    if n is PanelContainer:
        n.add_theme_stylebox_override("panel",panel_style)
    if n is Button:
        n.custom_minimum_size.y=29
        var normal:=StyleBoxFlat.new()
        normal.bg_color=Color("294253")
        normal.border_color=Color("57798b")
        normal.set_border_width_all(1)
        normal.set_corner_radius_all(5)
        normal.content_margin_left=10
        normal.content_margin_right=10
        var hover:StyleBoxFlat=normal.duplicate() as StyleBoxFlat
        hover.bg_color=Color("365e72")
        n.add_theme_stylebox_override("normal",normal)
        n.add_theme_stylebox_override("hover",hover)
    for child in n.get_children():
        _apply_styles_recursive(child,panel_style)
