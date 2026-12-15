extends SceneTree
# Acting beats as a native AnimationLibrary, data only (director/cartoon_acting.md). No scene, viewport or playback.
#   author IN.json OUT.tres FPS   integer-frame clips -> AnimationLibrary text resource
#   import IN.tres OUT.json FPS   AnimationLibrary -> keys, markers and per-frame samples, for Director to check

func _init() -> void:
	var args := OS.get_cmdline_user_args()
	var code := 2
	if args.size() == 4 and args[0] == "author":
		code = author(args[1], args[2], float(args[3]))
	elif args.size() == 4 and args[0] == "import":
		code = read(args[1], args[2], float(args[3]))
	else:
		push_error("usage: author|import IN OUT FPS")
	quit(code)


func author(src: String, dst: String, fps: float) -> int:
	var data = JSON.parse_string(FileAccess.get_file_as_string(src))
	var lib := AnimationLibrary.new()
	var names: Array = data["clips"].keys()
	names.sort()
	for name in names:
		var clip: Dictionary = data["clips"][name]
		var anim := Animation.new()
		anim.resource_scene_unique_id = name  # a stable sub-resource id, so the saved bytes repeat
		anim.length = clip["length"] / fps
		anim.step = 1.0 / fps
		anim.loop_mode = Animation.LOOP_NONE
		anim.set_meta("intent", clip["intent"])
		var marks: Array = clip["markers"].keys()
		marks.sort()
		for m in marks:
			anim.add_marker(m, clip["markers"][m] / fps)
		var channels: Array = clip["tracks"].keys()
		channels.sort()
		for ch in channels:
			var parts: PackedStringArray = ch.split(".")
			var t := anim.add_track(Animation.TYPE_VALUE)
			anim.track_set_path(t, NodePath(parts[0] + ":" + parts[1]))
			anim.track_set_interpolation_loop_wrap(t, false)
			var drawn: bool = parts[1] == "drawing"
			anim.value_track_set_update_mode(t, Animation.UPDATE_DISCRETE if drawn else Animation.UPDATE_CONTINUOUS)
			anim.track_set_interpolation_type(t, Animation.INTERPOLATION_NEAREST if drawn else Animation.INTERPOLATION_LINEAR)
			for k in clip["tracks"][ch]:
				anim.track_insert_key(t, k[0] / fps, String(k[1]) if drawn else float(k[1]))
		lib.add_animation(name, anim)
	return ResourceSaver.save(lib, dst)


func read(src: String, dst: String, fps: float) -> int:
	var lib = ResourceLoader.load(src, "AnimationLibrary", ResourceLoader.CACHE_MODE_IGNORE)
	if not lib is AnimationLibrary:
		push_error("not an AnimationLibrary")
		return 2
	var out := {}
	for name in lib.get_animation_list():
		var a: Animation = lib.get_animation(name)
		var marks := {}
		for m in a.get_marker_names():
			marks[String(m)] = a.get_marker_time(m)
		var last := int(round(a.length * fps))
		var tracks := []
		for t in a.get_track_count():
			var row := {"path": String(a.track_get_path(t)), "type": a.track_get_type(t),
						"interp": a.track_get_interpolation_type(t), "enabled": a.track_is_enabled(t)}
			if a.track_get_type(t) == Animation.TYPE_VALUE:
				row["update"] = a.value_track_get_update_mode(t)
				var keys := []
				for k in a.track_get_key_count(t):
					keys.append([a.track_get_key_time(t, k), a.track_get_key_value(t, k), a.track_get_key_transition(t, k)])
				row["keys"] = keys
				var samples := []
				for f in range(last + 1):  # forward lookup at each whole frame, as Director evaluates
					samples.append(a.value_track_interpolate(t, f / fps))
				row["samples"] = samples
			tracks.append(row)
		out[String(name)] = {"length": a.length, "loop": a.loop_mode, "markers": marks,
							 "intent": a.get_meta("intent", ""), "tracks": tracks}
	var file := FileAccess.open(dst, FileAccess.WRITE)
	file.store_string(JSON.stringify(out, "", true, true))
	file.close()
	return 0
