extends SceneTree
# Aether release solver (opt-in, local only). See director/cartoon_perform.md, 1.3B.
# Reads a data-only request written by director.cartoon_perform: a released prop's shape, its world pose and
# inherited velocity at the release frame, a floor and material. Godot Physics 2D integrates one RigidBody2D
# against a WorldBoundaryShape2D at fixed substeps and writes the pose at every film frame plus each impact and
# its contact pose.
# It never draws: run with --headless. Steps are counted, not timed, so the output is a pure function of the request.

var req
var body: RigidBody2D
var steps = 0
var sub = 1
var frames = []
var impacts = []
var last_v = Vector2.ZERO
var gravity = 0.0

func _initialize():
	var args = OS.get_cmdline_user_args()
	req = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	if req == null:
		push_error("unreadable request")
		quit(2)
		return
	sub = int(req["substeps"])
	gravity = float(req["gravity"])
	Engine.physics_ticks_per_second = int(req["fps"]) * sub
	PhysicsServer2D.set_active(true)  # --script mode leaves the 2D physics server idle
	var space = root.get_world_2d().space
	PhysicsServer2D.area_set_param(space, PhysicsServer2D.AREA_PARAM_GRAVITY, gravity)
	PhysicsServer2D.area_set_param(space, PhysicsServer2D.AREA_PARAM_GRAVITY_VECTOR, Vector2(0, 1))
	var floor = StaticBody2D.new()
	var plane = WorldBoundaryShape2D.new()
	plane.normal = Vector2(0, -1)
	plane.distance = -float(req["floor"])
	var fs = CollisionShape2D.new()
	fs.shape = plane
	floor.add_child(fs)
	var ground = PhysicsMaterial.new()
	ground.bounce = 0.0
	ground.friction = float(req["friction"])
	floor.physics_material_override = ground
	root.add_child(floor)
	body = RigidBody2D.new()
	var hull = ConvexPolygonShape2D.new()
	hull.set_point_cloud(PackedVector2Array(req["shape"].map(func(p): return Vector2(p[0], p[1]))))  # Godot takes the hull
	var cs = CollisionShape2D.new()
	cs.shape = hull
	body.add_child(cs)
	var m = PhysicsMaterial.new()
	m.bounce = float(req["bounce"])
	m.friction = float(req["friction"])
	body.physics_material_override = m
	body.mass = 1.0
	body.angular_damp = float(req["angular_damp"])
	body.linear_damp = 0.0
	var s = req["start"]
	body.position = Vector2(s[0], s[1])
	body.rotation = deg_to_rad(s[2])
	body.linear_velocity = Vector2(req["velocity"][0], req["velocity"][1])
	body.angular_velocity = deg_to_rad(float(req["spin"]))
	last_v = body.linear_velocity
	root.add_child(body)

# Called once before each physics step: the state seen here is the result of `steps` steps.
func _physics_process(_dt):
	var v = body.linear_velocity
	if steps > 0:
		# The floor removed this much downward speed in the last step: an impact, beyond resting contact.
		var hit = last_v.y + gravity / float(req["fps"] * sub) - v.y
		if hit > float(req["min_impact"]):
			if impacts.size() and impacts[-1][0] == steps - 1:
				impacts[-1] = [steps, max(impacts[-1][1], hit), impacts[-1][2], impacts[-1][3]]
			else:
				# The pose at first contact, so the film can show the touch that falls between two frames.
				impacts.append([steps, hit, steps, [body.position.x, body.position.y, rad_to_deg(body.rotation)]])
	last_v = v
	if steps % sub == 0:
		frames.append([body.position.x, body.position.y, rad_to_deg(body.rotation), body.sleeping])
		if frames.size() >= int(req["frames"]):
			var out = {"frames": frames, "impacts": impacts.map(func(i): return {"step": i[2], "speed": i[1], "pose": i[3]})}
			var f = FileAccess.open(OS.get_cmdline_user_args()[1], FileAccess.WRITE)
			f.store_string(JSON.stringify(out))
			f.close()
			quit(0)
			return true
	steps += 1
	return false
