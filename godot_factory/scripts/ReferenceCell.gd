extends Node3D
## Reference-informed original CAD studies. NOT manufacturer assemblies, not a physics/kinematics validator.
const SOURCE := "res://assets/models/"
const ITEMS := [
    ["cnc_vertical_reference", "Vertical CNC — detailed reference", "169 named components | Published VF-2 axis travels 762/406/508 mm; independent enclosure"],
    ["cobot_ur10e_reference", "6-axis cobot — rest pose", "125 components | UR10e published DH parameters; original visual link shells"],
    ["cobot_ur10e_pose_reaching", "6-axis cobot — reaching pose", "Kinematic pose generated using published UR10e DH transforms"],
    ["cobot_ur10e_pose_folded", "6-axis cobot — folded pose", "Alternative nonvalidated pose; no collision safety assurance"],
    ["conveyor_pallet_reference", "Modular transfer conveyor", "140 components | 3.4 m original layout; profile, belts, rollers, motor, sensors"],
    ["press_brake_reference", "Press brake / Biegemaschine", "197 named components | 3100 mm bending length, 1000 kN published reference; approximate exterior"],
    ["column_drill_reference", "Column drilling machine / Bohrmaschine", "76 named components | ALZSTAR 30/S class, 30 mm capacity, 140 mm spindle stroke"]
]
var current_index := 0
var root_model: Node3D
var camera: Camera3D
var yaw := -0.9
var pitch := 0.36
var distance := 5.0
var target := Vector3(0, 1, 0)
var title_text: Label
var detail_text: Label
var chooser: OptionButton

func _ready() -> void:
    var env := WorldEnvironment.new()
    var world := Environment.new()
    world.background_mode=Environment.BG_COLOR
    world.background_color=Color("bac7cd")
    world.ambient_light_source=Environment.AMBIENT_SOURCE_COLOR
    world.ambient_light_color=Color("e8edf0")
    world.ambient_light_energy=0.7
    world.tonemap_mode=Environment.TONE_MAPPER_ACES
    env.environment=world
    add_child(env)
    var light := DirectionalLight3D.new()
    light.rotation_degrees=Vector3(-48,35,0)
    light.light_energy=1.45
    light.shadow_enabled=true
    add_child(light)
    root_model=Node3D.new()
    add_child(root_model)
    var pedestal := MeshInstance3D.new()
    var geom := BoxMesh.new()
    geom.size=Vector3(11,.16,9)
    pedestal.mesh=geom
    pedestal.position.y=-.12
    var mat:=StandardMaterial3D.new()
    mat.albedo_color=Color("87959b")
    mat.roughness=.83
    pedestal.material_override=mat
    add_child(pedestal)
    camera=Camera3D.new()
    camera.current=true
    camera.fov=42
    add_child(camera)
    var layer:=CanvasLayer.new()
    add_child(layer)
    var panel:=PanelContainer.new()
    panel.position=Vector2(25,28)
    panel.custom_minimum_size=Vector2(455,0)
    layer.add_child(panel)
    var v:=VBoxContainer.new()
    v.add_theme_constant_override("separation",13)
    panel.add_child(v)
    title_text=Label.new()
    title_text.add_theme_font_size_override("font_size",24)
    v.add_child(title_text)
    detail_text=Label.new()
    detail_text.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    detail_text.custom_minimum_size=Vector2(432,115)
    v.add_child(detail_text)
    chooser=OptionButton.new()
    for item in ITEMS: chooser.add_item(str(item[1]))
    chooser.item_selected.connect(_choose)
    v.add_child(chooser)
    var next:=Button.new()
    next.text="Next reference assembly  →"
    next.pressed.connect(func(): _choose((current_index+1)%ITEMS.size()))
    v.add_child(next)
    var reset:=Button.new()
    reset.text="Reset camera"
    reset.pressed.connect(func(): yaw=-.9; pitch=.32; _choose(current_index))
    v.add_child(reset)
    var back:=Button.new()
    back.text="← Return to factory"
    back.pressed.connect(func(): get_tree().change_scene_to_file("res://scenes/Main.tscn"))
    v.add_child(back)
    var note:=Label.new()
    note.text="Drag RMB: orbit · Scroll: zoom · F7: factory\nSeven view poses, five distinct reference assemblies.\nOriginal geometry. NOT OEM CAD or collision-validated mechanics."
    note.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    v.add_child(note)
    _choose(0)

func _choose(index: int) -> void:
    current_index=index
    chooser.select(index)
    for n in root_model.get_children(): n.queue_free()
    var path=SOURCE+str(ITEMS[index][0])+".glb"
    var loaded=load(path)
    if not (loaded is PackedScene):
        push_warning("CAD preview could not load: "+path)
        return
    var instance=loaded.instantiate()
    root_model.add_child(instance)
    var aabb:=AABB()
    var first:=true
    for node in instance.find_children("*", "MeshInstance3D", true, false):
        var mn=node as MeshInstance3D
        if mn.mesh==null: continue
        var local_box=mn.get_aabb()
        var t=instance.global_transform.affine_inverse()*mn.global_transform
        var box=t*local_box
        if first: aabb=box;first=false
        else: aabb=aabb.merge(box)
    if not first:
        target=aabb.get_center()
        distance=maxf(3.3,aabb.size.length()*1.6)
    title_text.text=str(ITEMS[index][1])
    detail_text.text=str(ITEMS[index][2])+"\nSeparate named STEP assembly + GLB parts.\nDimensions/limits documented; fine exterior details approximated."
    _camera_update()

func _camera_update() -> void:
    pitch=clampf(pitch,-.2,1.2)
    distance=clampf(distance,1.2,38.0)
    var dir=Vector3(cosf(pitch)*sinf(yaw),sinf(pitch),cosf(pitch)*cosf(yaw))
    camera.position=target+dir*distance
    camera.look_at(target,Vector3.UP)

func _unhandled_input(event:InputEvent) -> void:
    if event is InputEventMouseMotion and Input.is_mouse_button_pressed(MOUSE_BUTTON_RIGHT):
        yaw-=event.relative.x*.006
        pitch+=event.relative.y*.006
        _camera_update()
    if event is InputEventMouseButton and event.pressed:
        if event.button_index==MOUSE_BUTTON_WHEEL_UP:distance*=.9;_camera_update()
        if event.button_index==MOUSE_BUTTON_WHEEL_DOWN:distance*=1.1;_camera_update()
    if event is InputEventKey and event.pressed and event.keycode==KEY_F7:
        get_tree().change_scene_to_file("res://scenes/Main.tscn")
