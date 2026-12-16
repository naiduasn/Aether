extends Node2D
## Aether cutout adapter, run by director/cartoon_godot.py under Movie Maker at a fixed frame rate.
## Reads one data-only JSON scene (no code, no resources) and draws its frames in order: Skeleton2D/Bone2D rigs,
## one AnimationPlayer pose clip seeked to each absolute frame, and Director's per-frame drawings, draw order,
## prop owners and camera. Seeking skips intervening events, so nothing discrete comes from the clip.

var scene: Dictionary
var bones := {}      # layer id -> Bone2D
var arts := {}       # layer id -> {drawing name -> Node2D}
var sockets := {}    # socket id -> Node2D on its part
var grips := {}      # prop instance -> Node2D holding the prop's skeleton
var player: AnimationPlayer
var index := 0      # frames applied
var drawn := 0      # frames the renderer confirmed drawn
var failed := false


func fail(message: String) -> void:
	if not failed:
		printerr("invalid: " + message)
	failed = true
	get_tree().quit(3)


func vec(p) -> Vector2:
	return Vector2(p[0], p[1])


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 1:
		return fail("expected one scene path after --")
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	if typeof(parsed) != TYPE_DICTIONARY or parsed.get("cartoon_godot_scene") != 1.0:
		return fail("not a cartoon_godot_scene 1 file")
	scene = parsed
	var size := get_viewport().get_visible_rect().size
	if Vector2i(size) != Vector2i(int(scene.size[0]), int(scene.size[1])):
		return fail("viewport is %s, expected %s" % [size, scene.size])
	var bg: Array = scene.background
	RenderingServer.set_default_clear_color(Color8(int(bg[0]), int(bg[1]), int(bg[2])))
	for figure in scene.figures:
		var skeleton := Skeleton2D.new()
		skeleton.name = String(figure.id).validate_node_name()
		if figure.prop:
			var grip := Node2D.new()
			grip.name = "grip_" + skeleton.name
			grip.add_child(skeleton)
			add_child(grip)
			grips[figure.id] = grip
		else:
			add_child(skeleton)
		for layer in figure.layers:
			var bone := Bone2D.new()
			bone.name = String(layer.id).validate_node_name()
			bone.set_autocalculate_length_and_angle(false)
			bone.rest = Transform2D(0.0, vec(layer.at))
			bone.position = vec(layer.at)
			bones[layer.id] = bone
			arts[layer.id] = {}
			for drawing in layer.drawings:
				var art := Node2D.new()
				art.name = String(drawing).validate_node_name()
				art.z_as_relative = false
				art.visible = false
				for shape in scene.drawings[drawing]:
					var points := PackedVector2Array()
					for p in shape[0]:
						points.append(vec(p))
					if Geometry2D.triangulate_polygon(points).is_empty():
						return fail("drawing %s has a shape Godot cannot triangulate" % drawing)
					var polygon := Polygon2D.new()
					polygon.polygon = points
					polygon.antialiased = false
					var c: Array = shape[1]
					polygon.color = Color8(int(c[0]), int(c[1]), int(c[2]), int(c[3]))
					art.add_child(polygon)
				bone.add_child(art)
				arts[layer.id][drawing] = art
		for layer in figure.layers:
			if layer.parent == null:
				skeleton.add_child(bones[layer.id])
			else:
				bones[layer.parent].add_child(bones[layer.id])
		for s in figure.sockets:
			var node := Node2D.new()
			node.name = "socket_" + String(s.id).validate_node_name()
			node.position = vec(s.at)
			bones[s.part].add_child(node)
			sockets[s.id] = node

	# The pose clip: one linear track per blended channel, keyed at Director's breakpoints in seconds.
	var clip := Animation.new()
	clip.length = scene.length_s
	clip.loop_mode = Animation.LOOP_NONE
	for lid in scene.clip:
		for channel in scene.clip[lid]:
			var track := clip.add_track(Animation.TYPE_VALUE)
			var prop: String = {"angle": "rotation", "x": "position:x", "y": "position:y"}[channel]
			clip.track_set_path(track, NodePath(String(get_path_to(bones[lid])) + ":" + prop))
			clip.value_track_set_update_mode(track, Animation.UPDATE_CONTINUOUS)
			clip.track_set_interpolation_type(track, Animation.INTERPOLATION_LINEAR)
			for k in scene.clip[lid][channel]:
				clip.track_insert_key(track, k[0], k[1])
	var library := AnimationLibrary.new()
	library.add_animation("performance", clip)
	player = AnimationPlayer.new()
	add_child(player)
	player.root_node = player.get_path_to(self)
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	player.add_animation_library("", library)
	player.assigned_animation = "performance"
	RenderingServer.frame_post_draw.connect(_drawn)


func show_frame(f: Dictionary) -> void:
	player.seek(f.time_s, true)
	for prop in f.owners:
		var hold: Array = f.owners[prop]
		var grip: Node2D = grips[prop]
		if grip.get_parent() != sockets[hold[0]]:
			if grip.get_parent():
				grip.get_parent().remove_child(grip)
			sockets[hold[0]].add_child(grip)
		var g: Array = hold[1]
		grip.transform = Transform2D(Vector2(g[0], g[1]), Vector2(g[2], g[3]), Vector2(g[4], g[5]))
	# Conjugate the stage correction into the drawing's local coordinates. The skeleton and sockets
	# keep their physical transforms, and a flat frame resets any correction from the previous draw.
	var projection: Dictionary = f.get("projection", {})
	var rank := 0
	for lid in f.order:
		for drawing in arts[lid]:
			var art: Node2D = arts[lid][drawing]
			art.z_index = rank
			art.visible = f.drawings.get(lid) == drawing
			if not art.visible:
				continue
			if projection.has(lid):
				var p: Array = projection[lid]
				var correction := Transform2D(Vector2(p[0], p[1]), Vector2(p[2], p[3]), Vector2(p[4], p[5]))
				var world: Transform2D = bones[lid].global_transform
				art.transform = world.affine_inverse() * correction * world
			elif art.transform != Transform2D.IDENTITY:
				art.transform = Transform2D.IDENTITY
		rank += 1
	var v: Array = f.view
	get_viewport().canvas_transform = Transform2D(Vector2(v[0], v[1]), Vector2(v[2], v[3]), Vector2(v[4], v[5]))


# Movie Maker records every iteration, drawn or not. macOS stops drawing a hidden or occluded window, so each
# applied frame must be confirmed drawn before the next one; a skipped draw fails the whole render.
func _drawn() -> void:
	drawn += 1
	if failed or drawn != index:
		return fail("Godot drew %d frames after %d were applied; is the window hidden or occluded?" % [drawn, index])
	print("frame %d" % int(scene.frames[index - 1].frame))


func _process(_delta: float) -> void:
	if failed:
		return
	if drawn != index:
		return fail("Godot skipped the draw of frame %d; is the window hidden or occluded?" % int(scene.frames[index - 1].frame))
	if index < scene.frames.size():
		show_frame(scene.frames[index])
		index += 1
		if index == scene.frames.size():
			get_tree().quit(0)  # this iteration still draws, confirms and records the last frame, then exits
