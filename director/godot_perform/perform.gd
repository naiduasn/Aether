extends SceneTree
# Aether performance solver (opt-in, local only). See director/cartoon_perform.md.
# Reads a data-only request written by director.cartoon_perform and writes solved joint values for every frame.
# It never draws: run with --headless. Godot owns the motion here. A Skeleton2D of Bone2D parts carries the rig,
# SkeletonModification2DTwoBoneIK plants the feet and places the paw, SkeletonModification2DJiggle drives the tail
# and ear follow-through, Tween.interpolate_value supplies the easing and Curve2D supplies the paw paths.
# Frames run in order from a settled pre-roll, so the output is a pure function of the request.

var req
var bones = {}          # part -> Bone2D
var sk: Skeleton2D
var stack: SkeletonModificationStack2D
var targets = {}        # name -> Node2D IK or jiggle target
var arm_ik: SkeletonModification2DTwoBoneIK
var arm_r_ik = null     # the optional second arm, only when the request carries arm_r
var jiggles = []        # SkeletonModification2DJiggle per chain
var fk_state = {}       # "part.channel" -> {"i": active key index, "start": value, "prev": value}
var done = false

func _process(_delta):
	if done:
		return true
	done = true
	var args = OS.get_cmdline_user_args()
	var text = FileAccess.get_file_as_string(args[0])
	req = JSON.parse_string(text)
	if req == null:
		push_error("unreadable request")
		quit(2)
		return true
	var out = solve()
	var f = FileAccess.open(args[1], FileAccess.WRITE)
	f.store_string(JSON.stringify(out))
	f.close()
	quit(0)
	return true

func v2(a):
	return Vector2(a[0], a[1])

func trans_of(name):
	return {"linear": Tween.TRANS_LINEAR, "sine": Tween.TRANS_SINE, "quad": Tween.TRANS_QUAD, "cubic": Tween.TRANS_CUBIC,
		"back": Tween.TRANS_BACK, "elastic": Tween.TRANS_ELASTIC, "expo": Tween.TRANS_EXPO, "circ": Tween.TRANS_CIRC}[name]

func ease_of(name):
	return {"in": Tween.EASE_IN, "out": Tween.EASE_OUT, "in_out": Tween.EASE_IN_OUT, "out_in": Tween.EASE_OUT_IN}[name]

func eased(from, to, elapsed, duration, trans, ease_name):
	# Godot's own easing equations; elapsed == duration returns exactly `to`.
	if elapsed >= duration:
		return to
	return Tween.interpolate_value(from, to - from, float(elapsed), float(duration), trans_of(trans), ease_of(ease_name))

func build():
	sk = Skeleton2D.new()
	sk.name = "rig"
	root.add_child(sk)
	for b in req["bones"]:
		var bone = Bone2D.new()
		bone.name = b["name"]
		var parent = sk if b["parent"] == null else bones[b["parent"]]
		parent.add_child(bone)
		bone.set_autocalculate_length_and_angle(false)
		bone.rest = Transform2D(0.0, v2(b["at"]))
		bone.position = v2(b["at"])
		bone.set_length(b.get("length", 1.0))
		bone.set_bone_angle(deg_to_rad(b.get("bone_angle", 90.0)))
		bones[b["name"]] = bone
	stack = SkeletonModificationStack2D.new()
	var mods = []
	for leg in req["walk"]["legs"]:
		mods.append(two_bone(leg["thigh"], leg["shin"], "ik_" + leg["thigh"], leg["flip"]))
	var arm = req["arm"]
	mods.append(two_bone(arm["upper"], arm["fore"], "ik_" + arm["upper"], arm["flip"]))
	arm_ik = mods[-1][0]
	if req.has("arm_r"):
		var right = req["arm_r"]
		mods.append(two_bone(right["upper"], right["fore"], "ik_" + right["upper"], right["flip"]))
		arm_r_ik = mods[-1][0]
	for j in req["jiggle"]:
		var t = Node2D.new()
		t.name = "aim_" + j["chain"][0]
		bones[j["parent"]].add_child(t)
		targets[t.name] = t
		var m = SkeletonModification2DJiggle.new()
		m.jiggle_data_chain_length = j["chain"].size()
		m.stiffness = j["stiffness"]
		m.mass = j["mass"]
		m.damping = j["damping"]
		m.use_gravity = true
		jiggles.append(m)
		mods.append([m, t, j["chain"]])
	stack.modification_count = 0
	for m in mods:
		stack.add_modification(m[0])
	sk.set_modification_stack(stack)
	stack.enabled = true
	for m in mods:
		var mod = m[0]
		mod.target_nodepath = sk.get_path_to(m[1])
		if mod is SkeletonModification2DTwoBoneIK:
			mod.joint_one_bone2d_node = sk.get_path_to(bones[m[2]])
			mod.joint_one_bone_idx = bones[m[2]].get_index_in_skeleton()
			mod.joint_two_bone2d_node = sk.get_path_to(bones[m[3]])
			mod.joint_two_bone_idx = bones[m[3]].get_index_in_skeleton()
			mod.flip_bend_direction = m[4]
		else:
			for i in m[2].size():
				mod.set_jiggle_joint_bone2d_node(i, sk.get_path_to(bones[m[2][i]]))
				mod.set_jiggle_joint_bone_index(i, bones[m[2][i]].get_index_in_skeleton())
	stack.setup()

func two_bone(one, two, target_name, flip):
	var t = Node2D.new()
	t.name = target_name
	sk.add_child(t)
	targets[target_name] = t
	return [SkeletonModification2DTwoBoneIK.new(), t, one, two, flip]

# Director's key rule with Godot easing: a key at A over N frames starts from the value at A - 1 and reaches its
# target at A + N - 1. Frames run in order, so the start is the previous frame's value.
func fk(channel, frame, default):
	var keys = req["fk"].get(channel, [])
	var st = fk_state.get(channel, {"i": -1, "start": default, "prev": default})
	var i = st["i"]
	while i + 1 < keys.size() and keys[i + 1][0] <= frame:
		i += 1
		st["start"] = st["prev"]
	st["i"] = i
	var v = default
	if i >= 0:
		var k = keys[i]
		v = eased(st["start"], k[2], frame - k[0] + 1, k[1], k[3], k[4])
	st["prev"] = v
	fk_state[channel] = st
	return v

func stepped(rows, frame, default):
	var v = default
	for r in rows:
		if r[0] > frame:
			break
		v = r[1]
	return v

# The walk segment that moves the root at time t: a later walk (walk.then) takes over the frame before it starts,
# where the one before it has already stopped on its last contact.
func walk_seg(t):
	var s = req["walk"]
	for n in req["walk"].get("then", []):
		if t >= n["start"] - 1:
			s = n
	return s

func walking_at(f):
	for s in [req["walk"]] + req["walk"].get("then", []):
		if f >= s["start"] and f <= s["contacts"][-1]:
			return true
	return false

# Root travel for the walk: sine ramps in and out around a constant cruise, ending exactly on the last contact.
func walk_x(t):
	var w = walk_seg(t)
	var c = w["contacts"]
	var t0 = float(w["start"] - 1)
	var x0 = float(w["from_x"])
	var d = float(w["to_x"]) - x0
	var t1 = c[0] - t0
	var t3 = float(c[-1] - c[-2])
	var t2 = float(c[-2] - c[0])
	var v = d / (t1 / 2.0 + t2 + t3 / 2.0)
	var tau = t - t0
	if tau <= 0:
		return x0
	if tau < t1:
		return x0 + v * (tau / 2.0 - t1 / (2.0 * PI) * sin(PI * tau / t1))
	if tau < t1 + t2:
		return x0 + v * t1 / 2.0 + v * (tau - t1)
	if tau < t1 + t2 + t3:
		var u = tau - t1 - t2
		return x0 + v * t1 / 2.0 + v * t2 + v * (u / 2.0 + t3 / (2.0 * PI) * sin(PI * u / t3))
	return x0 + d

func walk_speed(t):
	return (walk_x(t + 0.5) - walk_x(t - 0.5))

# Each foot's planted spots and swings. Feet alternate from the lead; the last two contacts set the feet at their
# rest offsets under the final root position, so the walk ends with both feet planted.
func foot_plan():
	var w = req["walk"]
	var plans = {}
	for li in w["legs"].size():
		var leg = w["legs"][li]
		var hip = float(leg["hip"][0])
		var stances = [{"from": 0, "to": null, "x": float(w["from_x"]) + hip}]
		var swings = []
		for s in [w] + w.get("then", []):
			var c = s["contacts"]
			var n = c.size()
			var mine = []
			for k in n:
				if (k % 2 == 0) == (leg["thigh"] == w["lead"]):
					mine.append(k)
			for k in mine:
				var lift = s["start"] if k == 0 else c[k - 1]
				var x
				if k >= n - 2:
					x = float(s["to_x"]) + hip
				else:
					x = walk_x((c[k] + c[k + 1]) / 2.0) + hip
				stances[-1]["to"] = lift
				swings.append({"from": lift, "to": c[k], "x0": stances[-1]["x"], "x1": x})
				stances.append({"from": c[k], "to": null, "x": x})
		plans[leg["thigh"]] = {"stances": stances, "swings": swings}
	return plans

func foot_at(plan, frame):
	# Returns [position, planted, swing progress]
	var w = req["walk"]
	for s in plan["swings"]:
		if frame > s["from"] and frame < s["to"]:
			var u = float(frame - s["from"]) / float(s["to"] - s["from"])
			var e = eased(0.0, 1.0, u, 1.0, "sine", "in_out")
			var x = lerp(s["x0"], s["x1"], e)
			var y = w["ankle_y"] - w["lift"] * sin(PI * u)
			return [Vector2(x, y), false, u]
	var x = plan["stances"][0]["x"]
	for s in plan["stances"]:
		if s["from"] <= frame:
			x = s["x"]
	return [Vector2(x, w["ankle_y"]), true, 0.0]

func paw_path(action, start):
	var c = Curve2D.new()
	c.bake_interval = 0.5
	var pts = [start]
	for p in action["points"]:
		pts.append(v2(p))
	for i in pts.size():
		var prev = pts[max(i - 1, 0)]
		var next = pts[min(i + 1, pts.size() - 1)]
		var tangent = (next - prev) / 6.0
		var tin = Vector2.ZERO if i == 0 else -tangent
		var tout = Vector2.ZERO if i == pts.size() - 1 else tangent
		c.add_point(pts[i], tin, tout)
	return c

func refine_arm(pose, target, godot_upper, godot_fore, arm = null):
	# Godot's TwoBoneIK runs in float32 and its answer drifts by ~1e-4 degree with the skeleton's history. Re-derive
	# the same two-bone solution in double precision on the configuration Godot chose, so an edit to one beat
	# cannot flip a rounded angle in another. Returns [upper, fore, paw] local degrees and the correction.
	if arm == null:
		arm = req["arm"]
	var lengths = [bones[arm["upper"]].get_length(), bones[arm["fore"]].get_length()]
	var body_rot = deg_to_rad(pose["body"][0])
	var body_at = v2(req_bone("body")["at"]) + Vector2(pose["body"][1], pose["body"][2])
	var sh = v2(req_bone(arm["upper"])["at"]) + Vector2(pose[arm["upper"]][1], pose[arm["upper"]][2])
	var s = Vector2(body_at.x + sh.x * cos(body_rot) - sh.y * sin(body_rot), body_at.y + sh.x * sin(body_rot) + sh.y * cos(body_rot))
	var dx = target.x - s.x
	var dy = target.y - s.y
	var d = clamp(sqrt(dx * dx + dy * dy), abs(lengths[0] - lengths[1]) + 1e-9, lengths[0] + lengths[1])
	var base = atan2(dy, dx)
	var a = acos(clamp((lengths[0] * lengths[0] + d * d - lengths[1] * lengths[1]) / (2.0 * lengths[0] * d), -1.0, 1.0))
	var best = null
	for sign in [-1.0, 1.0]:
		var up = base + sign * a
		var ex = s.x + lengths[0] * cos(up)
		var ey = s.y + lengths[0] * sin(up)
		var fore_dir = atan2(target.y - ey, target.x - ex) if d < lengths[0] + lengths[1] else up
		var upper = rad_to_deg(up - PI / 2.0 - body_rot)
		var fore = rad_to_deg(fore_dir - up)
		var err = max(abs(rad_to_deg(angle_difference(deg_to_rad(upper), godot_upper))), abs(rad_to_deg(angle_difference(deg_to_rad(fore), godot_fore))))
		if best == null or err < best[3]:
			best = [upper, fore, -(rad_to_deg(body_rot) + upper + fore), err]
	return best

func req_bone(name):
	for b in req["bones"]:
		if b["name"] == name:
			return b

func shape_has(shape, p):
	if shape.has("ellipse"):
		var e = shape["ellipse"]
		var dx = (p.x - e[0]) / e[2]
		var dy = (p.y - e[1]) / e[3]
		return dx * dx + dy * dy <= 1.0
	return Geometry2D.is_point_in_polygon(p, PackedVector2Array(shape["poly"].map(func(q): return v2(q))))

func samples(shapes, xf):
	# World points on a 1-unit grid inside some shapes, for occlusion counts.
	var out = []
	for s in shapes:
		var lo = Vector2(INF, INF)
		var hi = Vector2(-INF, -INF)
		if s.has("ellipse"):
			var e = s["ellipse"]
			lo = Vector2(e[0] - e[2], e[1] - e[3])
			hi = Vector2(e[0] + e[2], e[1] + e[3])
		else:
			for q in s["poly"]:
				lo = lo.min(v2(q))
				hi = hi.max(v2(q))
		var y = floor(lo.y) + 0.5
		while y < hi.y:
			var x = floor(lo.x) + 0.5
			while x < hi.x:
				if shape_has(s, Vector2(x, y)):
					out.append(xf * Vector2(x, y))
				x += 1.0
			y += 1.0
	return out

func covered(p, occluders, drawing):
	# Is world point p painted by one of these layers at this frame?
	for part in occluders:
		if drawing[part] == null:
			continue
		var local = bones[part].global_transform.affine_inverse() * p
		for s in req["drawings"][drawing[part]]:
			if shape_has(s, local):
				return true
	return false

func solve():
	build()
	var frames = int(req["frames"])
	var dt = 1.0 / float(req["fps"])
	var w = req["walk"]
	var plans = foot_plan()
	var arm = req["arm"]
	var facing = float(req.get("facing", 1.0))  # -1 for a rig drawn facing left: lean and toe mirror
	var defaults = {}
	for b in req["bones"]:
		defaults[b["name"]] = b
	# Hip lowering: what each frame needs for both legs to reach their targets, then widened and smoothed.
	var need = []
	for f in frames:
		var x = walk_x(f)
		var b = 0.0
		var walking = walking_at(f)
		for leg in w["legs"]:
			var ft = foot_at(plans[leg["thigh"]], f)[0]
			var hip = Vector2(x + leg["hip"][0], w["root_y"] + leg["hip"][1])
			var dx = ft.x - hip.x
			var reach = w["reach"] if walking else w["full"]
			var dy_max = sqrt(max(reach * reach - dx * dx, 0.0))
			b = max(b, dy_max * -1.0 + (ft.y - hip.y))
		if walking:
			b = max(b, w["crouch"])
		need.append(b)
	var widened = []
	for f in frames:
		var m = 0.0
		for g in range(max(f - 2, 0), min(f + 3, frames)):
			m = max(m, need[g])
		widened.append(m)
	var bob = []
	for f in frames:
		var s = 0.0
		var n = 0
		for g in range(f - 2, f + 3):
			s += widened[clamp(g, 0, frames - 1)]
			n += 1
		bob.append(s / n)
	var out_frames = []
	var diag = {"ik_arm_error": [], "foot": {}, "overlap": {}, "visible": {}, "bob": bob, "ik_refine_max_deg": 0.0}
	var active_ik = null
	var ik_index = -1
	var path = null
	var paw_hold = null
	var last_socket = null
	var right = req.get("arm_r")
	var r_active = null
	var r_index = -1
	var r_path = null
	var r_last = null
	if right != null:
		diag["ik_arm_r_error"] = []
	var z = {}
	var drawing = {}
	for part in req["layers"]:
		z[part] = defaults[part]["z"]
		drawing[part] = defaults[part]["drawing"]
	var preroll = int(req["preroll"])
	var crouched = [0.0, 0.0]  # the crouch at the two previous frames
	for step in range(-preroll, frames):
		var f = max(step, 0)
		# 1. Forward kinematics from authored keys, Godot-eased.
		var pose = {}
		for b in req["bones"]:
			var name = b["name"]
			pose[name] = [fk(name + ".angle", f, 0.0), fk(name + ".x", f, 0.0), fk(name + ".y", f, 0.0)]
		if step < 0:
			fk_state.clear()
		# 2. Walk: root travel, hip lowering, lean and arm swing.
		var ws = walk_seg(f)
		var speed = abs(walk_speed(f)) / max(abs(walk_speed((ws["contacts"][0] + ws["contacts"][-2]) / 2.0)), 0.001)
		# The skeleton solves in the root's frame: Godot's Jiggle leans into steady translation, so the root
		# stays put and its acceleration enters the springs as gravity, the inertial force a moving frame feels.
		var r = Vector2(walk_x(f), w["root_y"] + bob[f])
		var r_prev = Vector2(walk_x(f - 1), w["root_y"] + bob[max(f - 1, 0)])
		var r_next = Vector2(walk_x(f + 1), w["root_y"] + bob[min(f + 1, frames - 1)])
		# An authored root.y key after the walk crouches: the root drops and the leg IK keeps both feet planted.
		# Keys are read in frame order, so the crouch's acceleration is a backward difference.
		var crouch = pose["root"][2] - w["root_y"]
		var sag = Vector2(0.0, crouch - 2.0 * crouched[0] + crouched[1])
		if step >= 0:
			crouched = [crouch, crouched[0]]
		r.y += crouch
		for m in jiggles:
			m.gravity = -(r_next - 2.0 * (r - Vector2(0.0, crouch)) + r_prev + sag) * req["inertia"]
		pose["root"][1] = 0.0
		pose["root"][2] = 0.0
		pose["body"][0] += w["lean"] * speed * facing
		var breath = req["breath"]  # on twos, so a held pose still holds every other frame
		var breathing = breath["angle"] * sin(TAU * (f - f % 2) / breath["every"])
		pose["body"][0] += breathing
		pose["head"][0] -= breathing  # the head stays level while the chest breathes
		var lead = w["legs"][0]
		var lead_ft = foot_at(plans[lead["thigh"]], f)[0]
		var lead_hip_x = walk_x(f) + lead["hip"][0]
		var swing = rad_to_deg(atan2(lead_ft.x - lead_hip_x, w["full"])) * w["arm_swing"] * min(speed, 1.0)
		pose["arm_l"][0] += swing
		pose["arm_r"][0] -= swing
		pose["fore_l"][0] -= abs(swing) * 0.35
		pose["fore_r"][0] -= abs(swing) * 0.35
		for name in pose:
			var b = bones[name]
			b.position = v2(defaults[name]["at"]) + Vector2(pose[name][1], pose[name][2])
			b.rotation = deg_to_rad(pose[name][0])
		# 3. Targets: planted or swinging ankles, the paw path, and jiggle aims at the authored tips.
		var feet = {}
		for leg in w["legs"]:
			var fa = foot_at(plans[leg["thigh"]], f)
			feet[leg["thigh"]] = fa
			targets["ik_" + leg["thigh"]].position = fa[0] - r
		while ik_index + 1 < req["ik"].size() and req["ik"][ik_index + 1]["at"] <= f and step >= 0:
			ik_index += 1
			active_ik = req["ik"][ik_index]
			# A path continues from the previous path's last authored point, so float error in a solve never
			# carries forward; the first starts where forward kinematics left the paw.
			path = paw_path(active_ik, last_socket if ik_index == 0 else v2(req["ik"][ik_index - 1]["points"][-1]))
			arm_ik.flip_bend_direction = active_ik["flip"]
		var weight = 0.0
		var goal = null
		if active_ik != null:
			var e = eased(0.0, 1.0, f - active_ik["at"] + 1, active_ik["frames"], active_ik["trans"], active_ik["ease"])
			goal = path.sample_baked(e * path.get_baked_length())
			weight = 1.0
			targets["ik_" + arm["upper"]].position = goal - r - v2(arm["socket"])
		for j in req["jiggle"]:
			var parent = bones[j["parent"]]
			var first = bones[j["chain"][0]]
			var tip = first.position + v2(j["tip"]).rotated(first.rotation)
			targets["aim_" + j["chain"][0]].position = tip
		var r_goal = null
		if right != null:
			while r_index + 1 < req["ik_r"].size() and req["ik_r"][r_index + 1]["at"] <= f and step >= 0:
				r_index += 1
				r_active = req["ik_r"][r_index]
				r_path = paw_path(r_active, r_last if r_index == 0 else v2(req["ik_r"][r_index - 1]["points"][-1]))
				arm_r_ik.flip_bend_direction = r_active["flip"]
			if r_active != null:
				var er = eased(0.0, 1.0, f - r_active["at"] + 1, r_active["frames"], r_active["trans"], r_active["ease"])
				r_goal = r_path.sample_baked(er * r_path.get_baked_length())
				targets["ik_" + right["upper"]].position = r_goal - r
		var fk_arm_r = null
		if right != null:
			fk_arm_r = [bones[right["upper"]].rotation, bones[right["fore"]].rotation]
		var fk_arm = [bones[arm["upper"]].rotation, bones[arm["fore"]].rotation]
		var refined = null
		var refined_r = null
		# 4. Godot solves: two-bone IK for both legs and the arm, then jiggle follow-through.
		sk.execute_modifications(dt, 0)
		# A spring that has settled on its authored pose is re-seeded there, so it holds exactly and carries no
		# history into the next beat: an earlier edit cannot ripple into later shots through a residual wobble.
		for ji in jiggles.size():
			var chain = req["jiggle"][ji]["chain"]
			if jiggles[ji].gravity.length() > 0.0:
				continue
			var dev = 0.0
			for name in chain:
				dev = max(dev, abs(angle_difference(bones[name].rotation, deg_to_rad(pose[name][0]))))
			if dev < deg_to_rad(req["settle"]):
				jiggles[ji].reset()
				for name in chain:
					bones[name].rotation = deg_to_rad(pose[name][0])
		if weight == 0.0:
			bones[arm["upper"]].rotation = fk_arm[0]
			bones[arm["fore"]].rotation = fk_arm[1]
		else:
			bones[arm["paw"]].global_rotation = 0.0
			refined = refine_arm(pose, targets["ik_" + arm["upper"]].position, bones[arm["upper"]].rotation, bones[arm["fore"]].rotation)
			diag["ik_refine_max_deg"] = max(diag["ik_refine_max_deg"], refined[3])
		if right != null:
			if r_goal == null:
				bones[right["upper"]].rotation = fk_arm_r[0]
				bones[right["fore"]].rotation = fk_arm_r[1]
			else:
				refined_r = refine_arm(pose, targets["ik_" + right["upper"]].position, bones[right["upper"]].rotation, bones[right["fore"]].rotation, right)
				diag["ik_refine_max_deg"] = max(diag["ik_refine_max_deg"], refined_r[3])
		for leg in w["legs"]:
			var foot = bones[leg["foot"]]
			var fa = feet[leg["thigh"]]
			foot.global_rotation = deg_to_rad(-w["toe"] * facing * sin(PI * fa[2])) if not fa[1] else 0.0
		var socket = bones[arm["paw"]].global_transform * v2(arm["socket"]) + r
		last_socket = socket
		var r_socket = null
		if right != null:
			r_socket = bones[right["fore"]].global_transform * Vector2(0.0, bones[right["fore"]].get_length()) + r
			r_last = r_socket
		if step < 0:
			continue
		# 5. Drawings and depth: authored steps, blinks over the eyes.
		for part in req["layers"]:
			drawing[part] = stepped(req["steps"].get(part + ".drawing", []), f, defaults[part]["drawing"])
			z[part] = stepped(req["steps"].get(part + ".z", []), f, defaults[part]["z"])
		for bl in req["blinks"]:
			if f >= bl[0] and f < bl[0] + bl[1]:
				var lid = "eyes_half" if f == bl[0] or f == bl[0] + bl[1] - 1 else "eyes_closed"
				drawing[req["eyes"]] = lid
		if goal != null:
			diag["ik_arm_error"].append([f, socket.distance_to(goal)])
		if r_goal != null:
			diag["ik_arm_r_error"].append([f, r_socket.distance_to(r_goal)])
		for leg in w["legs"]:
			var ankle = bones[leg["foot"]].global_position + r
			diag["foot"][leg["thigh"] + "@" + str(f)] = [ankle.x, ankle.y, feet[leg["thigh"]][1]]
		var row = {}
		for name in bones:
			var b = bones[name]
			var at = v2(defaults[name]["at"])
			row[name] = [rad_to_deg(b.rotation), b.position.x - at.x, b.position.y - at.y]
		row["root"] = [0.0, r.x, r.y]
		if refined != null:
			for i in 3:
				var name = [arm["upper"], arm["fore"], arm["paw"]][i]
				row[name][0] = refined[i]
		if refined_r != null:
			row[right["upper"]][0] = refined_r[0]
			row[right["fore"]][0] = refined_r[1]
		out_frames.append({"joints": row, "drawing": drawing.duplicate(), "z": z.duplicate(), "socket": [socket.x, socket.y]})
		# Occlusion: how much of the forearm, paw and held prop a depth swap would cover at this frame.
		if active_ik != null and active_ik.get("behind") != null:
			var moving = samples(req["drawings"][drawing[arm["fore"]]], bones[arm["fore"]].global_transform)
			moving += samples(req["drawings"][drawing[arm["paw"]]], bones[arm["paw"]].global_transform)
			moving += samples(req["held"], Transform2D(0.0, socket - r))
			var hit = 0
			for p in moving:
				if covered(p, active_ik["behind"]["occluders"], drawing):
					hit += 1
			diag["overlap"][str(f)] = [hit, moving.size()]
	return {"frames": out_frames, "diagnostics": diag, "plans": plans}
