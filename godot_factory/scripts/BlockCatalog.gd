extends Node3D
## 36 independently generated machine block studies; not OEM-accurate geometry.
const LIBRARY_PATH := "res://data/modular_catalog.json"
const EXTRA_MACHINING_FILE := "res://data/machining_additions_v011.json"
const HEAVY_V017 := "res://data/heavy_robots_v017.json"
const OEM_COBOTS := "res://data/oem_cobots_v019.json"
var records: Array = []
var actors: Dictionary = {}
var camera: Camera3D
var center := Vector3(0.0,0.7,0.0)
var yaw := -0.90
var pitch := 0.77
var distance := 78.0
var selected_id := "roller_conveyor"
var search: LineEdit
var category: OptionButton
var item_list: ItemList
var status: Label
var details: Label
var selected_category := "All categories"
var visible_records: Array = []
var world: Node3D

func _ready() -> void:
    var f:=FileAccess.open(LIBRARY_PATH,FileAccess.READ)
    if f!=null:
        var parsed=JSON.parse_string(f.get_as_text())
        f.close()
        if typeof(parsed)==TYPE_DICTIONARY:
            records=parsed.get("assets",[])
    var extra_file:=FileAccess.open(EXTRA_MACHINING_FILE,FileAccess.READ)
    if extra_file!=null:
        var extra=JSON.parse_string(extra_file.get_as_text())
        extra_file.close()
        if typeof(extra)==TYPE_DICTIONARY:
            records.append_array(extra.get("assets",[]))
    var f017:=FileAccess.open(HEAVY_V017,FileAccess.READ)
    if f017!=null:
        var item=JSON.parse_string(f017.get_as_text())
        f017.close()
        if typeof(item)==TYPE_DICTIONARY:
            records.append_array(item.get('assets',[]))
    var imported_oem_file:=FileAccess.open(OEM_COBOTS,FileAccess.READ)
    if imported_oem_file!=null:
        var imported=JSON.parse_string(imported_oem_file.get_as_text())
        imported_oem_file.close()
        if typeof(imported)==TYPE_DICTIONARY:
            records.append_array(imported.get("assets",[]))
    _create_gallery()
    _create_interface()
    _rebuild_list()
    _focus_selected(false)

func _box(parent:Node3D, size:Vector3, pos:Vector3, color:Color, name_value:String) -> MeshInstance3D:
    var node:=MeshInstance3D.new()
    node.name=name_value
    var m:=BoxMesh.new();m.size=size;node.mesh=m
    var mat:=StandardMaterial3D.new()
    mat.albedo_color=color;mat.metallic=.24;mat.roughness=.65
    node.material_override=mat
    node.position=pos
    parent.add_child(node)
    return node

func _create_gallery() -> void:
    var environment:=WorldEnvironment.new()
    var e:=Environment.new()
    e.background_mode=Environment.BG_COLOR;e.background_color=Color("bdcad5")
    e.ambient_light_source=Environment.AMBIENT_SOURCE_COLOR
    e.ambient_light_color=Color("eaf3fc");e.ambient_light_energy=.78
    e.tonemap_mode=Environment.TONE_MAPPER_ACES
    e.ssao_enabled=true
    environment.environment=e
    add_child(environment)
    var sun:=DirectionalLight3D.new()
    sun.rotation_degrees=Vector3(-56,30,0);sun.light_energy=1.25;sun.shadow_enabled=true
    add_child(sun)
    world=Node3D.new();add_child(world)
    _box(world,Vector3(65,.19,102),Vector3(0,-.11,0),Color("9babaf"),"IndustrialGalleryFloor")
    for i in range(10):
        _box(world,Vector3(50,.025,.07),Vector3(0,.01,-30.0+i*6.6),Color("e8b44b"),"GallerySafetyGridLine")
    for i in range(36):
        if i<6:
            _box(world,Vector3(.055,.025,51),Vector3(-21+i*8.4,.012,0),Color("e8e8d9"),"GalleryBayDivider")
    for idx in range(records.size()):
        var item:Dictionary=records[idx]
        var kind:String=str(item.get("id",""))
        var row:int=int(idx/6)
        var col:int=idx%6
        var instance_root:=Node3D.new()
        instance_root.name="Item_"+kind
        instance_root.position=Vector3(-26+col*10.2,0,-38+row*9.0)
        world.add_child(instance_root)
        actors[kind]=instance_root
        var footprint: Array=item.get("footprint_m",[2,1.5])
        var footprint_x:float=float(footprint[0]);var footprint_z:float=float(footprint[1])
        var color:=Color("d3e5e8") if idx<36 else Color("dcecd9")
        _box(instance_root,Vector3(maxf(footprint_x+.6,2.7),.08,maxf(footprint_z+.5,2.4)),Vector3(0,.035,0),color,"AssetPreviewPlatform")
        var path:String=str(item.get("model_path",""))
        var packed=load(path)
        if packed is PackedScene:
            var model:Node=packed.instantiate()
            instance_root.add_child(model)
        var nameplate:=Label3D.new()
        nameplate.text=str(item.get("name",kind)).to_upper()
        nameplate.position=Vector3(0,1.4+minf(3.4,float(item.get("nominal_height_m",1.5)))*.5,0)
        nameplate.pixel_size=.0043
        nameplate.font_size=48
        nameplate.billboard=BaseMaterial3D.BILLBOARD_ENABLED
        nameplate.modulate=Color("f5ffff")
        nameplate.outline_modulate=Color("173647")
        nameplate.outline_size=12
        instance_root.add_child(nameplate)
    camera=Camera3D.new();camera.current=true;camera.fov=53;camera.far=250
    add_child(camera)
    _update_camera()

func _ui_button(parent:Node,label:String,callback:Callable) -> void:
    var b:=Button.new();b.text=label;b.custom_minimum_size.y=35
    b.pressed.connect(callback);parent.add_child(b)

func _create_interface() -> void:
    var layer:=CanvasLayer.new();add_child(layer)
    var panel:=PanelContainer.new();panel.position=Vector2(16,16)
    panel.custom_minimum_size=Vector2(365,0)
    layer.add_child(panel)
    var margin:=MarginContainer.new();margin.add_theme_constant_override("margin_left",14)
    margin.add_theme_constant_override("margin_right",14)
    margin.add_theme_constant_override("margin_top",13)
    margin.add_theme_constant_override("margin_bottom",13)
    panel.add_child(margin)
    var v:=VBoxContainer.new();v.add_theme_constant_override("separation",8);margin.add_child(v)
    var head:=Label.new();head.text="FORGETWIN  /  MACHINE BLOCK LIBRARY";head.add_theme_font_size_override("font_size",18);v.add_child(head)
    var sub:=Label.new();sub.text="36 original machine types + 2 detailed references; worker and ergonomics models
Synthetic generic geometry · dimensioned concepts"
    v.add_child(sub)
    category=OptionButton.new();category.add_item("All categories")
    for key in ["Material handling","Machining","Assembly & packaging","Food & quality","Warehouse & utilities","People & ergonomics","OEM Cobots"]:
        category.add_item(key)
    category.item_selected.connect(func(i:int):selected_category=category.get_item_text(i);_rebuild_list())
    v.add_child(category)
    search=LineEdit.new();search.placeholder_text="Filter machine or worker"
    search.text_changed.connect(func(_q:String):_rebuild_list())
    v.add_child(search)
    item_list=ItemList.new();item_list.custom_minimum_size=Vector2(331,355)
    item_list.item_selected.connect(func(i:int):
        if i>=0 and i<visible_records.size():
            selected_id=str(visible_records[i].get("id",""))
            _focus_selected(true)
    )
    v.add_child(item_list)
    details=Label.new();details.custom_minimum_size=Vector2(320,110)
    details.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    v.add_child(details)
    _ui_button(v,"Focus selected machine",func():_focus_selected(true))
    _ui_button(v,"Add selected block to factory",_send_to_factory)
    _ui_button(v,"All blocks overview",func():center=Vector3(0,0.7,0);distance=78;pitch=.77;_update_camera())
    _ui_button(v,"Return to factory [F6]",func():get_tree().change_scene_to_file("res://scenes/Main.tscn"))
    status=Label.new()
    status.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
    status.text="RMB orbit · Wheel zoom · F6 factory
All assets conceptual: not OEM, safety or as-built CAD"
    v.add_child(status)

func _rebuild_list() -> void:
    if item_list==null:return
    item_list.clear();visible_records=[]
    var query:String=search.text.strip_edges().to_lower() if search!=null else ""
    for data in records:
        var row:Dictionary=data
        var title:String=str(row.get("name",row.get("id","")))
        var family:String=str(row.get("category",""))
        if selected_category!="All categories" and selected_category!=family:continue
        if query!="" and not (title.to_lower().contains(query) or str(row.get("id","")).contains(query)):continue
        item_list.add_item(title);visible_records.append(row)
    for j in range(visible_records.size()):
        if str(visible_records[j].get("id",""))==selected_id:item_list.select(j)

func _focus_selected(closeup:bool) -> void:
    if not actors.has(selected_id):return
    center=actors[selected_id].position+Vector3(0,1.10,0)
    if closeup:distance=10.0;pitch=.48
    _update_camera()
    for item in records:
        if str(item.get("id",""))==selected_id:
            details.text="%s
Category: %s
Footprint: %.2fm × %.2fm  Height: %.2fm
Original GLB + editable simplified STEP. Visual and size assumptions are not verified industrial drawings." % [str(item.get("name")),str(item.get("category")),float(item.get("footprint_m")[0]),float(item.get("footprint_m")[1]),float(item.get("nominal_height_m"))]
            break

func _send_to_factory() -> void:
    if not actors.has(selected_id):return
    var file:=FileAccess.open("user://forge_pending_block.json",FileAccess.WRITE)
    if file!=null:
        file.store_string(JSON.stringify({"id":selected_id}));file.close()
        get_tree().change_scene_to_file("res://scenes/Main.tscn")

func _update_camera() -> void:
    if camera==null:return
    pitch=clampf(pitch,.10,1.40);distance=clampf(distance,4,125)
    var direction:=Vector3(cosf(pitch)*sinf(yaw),sinf(pitch),cosf(pitch)*cosf(yaw))
    camera.position=center+direction*distance;camera.look_at(center,Vector3.UP)

func _unhandled_input(event:InputEvent) -> void:
    if event is InputEventKey and event.pressed and event.keycode==KEY_F6:
        get_tree().change_scene_to_file("res://scenes/Main.tscn")
    if event is InputEventMouseMotion and Input.is_mouse_button_pressed(MOUSE_BUTTON_RIGHT):
        yaw-=event.relative.x*.006;pitch+=event.relative.y*.005;_update_camera()
    if event is InputEventMouseButton and event.pressed:
        if event.button_index==MOUSE_BUTTON_WHEEL_UP:distance*=.91;_update_camera()
        if event.button_index==MOUSE_BUTTON_WHEEL_DOWN:distance*=1.1;_update_camera()
