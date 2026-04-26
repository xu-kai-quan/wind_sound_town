extends Node

signal dialogue_received(npc_id: String, payload: Dictionary)
signal dialogue_failed(npc_id: String, error: String)
signal eavesdrop_received(npc_id: String, payload: Dictionary)
signal eavesdrop_failed(npc_id: String, error: String)

signal generic_received(tag: String, payload: Variant)
signal generic_failed(tag: String, error: String)
signal card_unlocked(card: Dictionary)

func http_get(tag: String, path: String) -> void:
	var http := HTTPRequest.new()
	add_child(http)
	http.request_completed.connect(_on_generic_done.bind(tag, http))
	var url := "%s%s" % [Config.BACKEND_BASE_URL, path]
	var err := http.request(url)
	if err != OK:
		generic_failed.emit(tag, "request error: %s" % err)
		http.queue_free()

func http_post(tag: String, path: String, body: Dictionary) -> void:
	var http := HTTPRequest.new()
	add_child(http)
	http.request_completed.connect(_on_generic_done.bind(tag, http))
	var url := "%s%s" % [Config.BACKEND_BASE_URL, path]
	var headers := PackedStringArray(["Content-Type: application/json"])
	var err := http.request(url, headers, HTTPClient.METHOD_POST, JSON.stringify(body))
	if err != OK:
		generic_failed.emit(tag, "request error: %s" % err)
		http.queue_free()

func _on_generic_done(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray, tag: String, http: HTTPRequest) -> void:
	http.queue_free()
	if result != HTTPRequest.RESULT_SUCCESS or code >= 400:
		var msg: String = body.get_string_from_utf8() if body.size() > 0 else ""
		generic_failed.emit(tag, "http %d: %s" % [code, msg])
		return
	var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
	generic_received.emit(tag, parsed)
	# auto-fan-out card_unlocked for any payload that contains it
	if typeof(parsed) == TYPE_DICTIONARY:
		var c: Variant = parsed.get("unlocked_card")
		if typeof(c) == TYPE_DICTIONARY:
			card_unlocked.emit(c)
		var cs: Variant = parsed.get("unlocked_cards")
		if typeof(cs) == TYPE_ARRAY:
			for item in cs:
				if typeof(item) == TYPE_DICTIONARY:
					card_unlocked.emit(item)

func send_dialogue(npc_id: String, message: String) -> void:
	var http := HTTPRequest.new()
	add_child(http)
	http.request_completed.connect(_on_dialogue_done.bind(npc_id, http))

	var url := "%s/dialogue" % Config.BACKEND_BASE_URL
	var headers := PackedStringArray(["Content-Type: application/json"])
	var body := JSON.stringify({
		"npc_id": npc_id,
		"player_id": Config.PLAYER_ID,
		"message": message,
	})
	var err := http.request(url, headers, HTTPClient.METHOD_POST, body)
	if err != OK:
		dialogue_failed.emit(npc_id, "request error: %s" % err)
		http.queue_free()

func _on_dialogue_done(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray, npc_id: String, http: HTTPRequest) -> void:
	http.queue_free()
	if result != HTTPRequest.RESULT_SUCCESS or code >= 400:
		dialogue_failed.emit(npc_id, "http %d / result %d" % [code, result])
		return
	var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
	if typeof(parsed) != TYPE_DICTIONARY:
		dialogue_failed.emit(npc_id, "invalid json")
		return
	dialogue_received.emit(npc_id, parsed)

func send_eavesdrop(npc_id: String) -> void:
	var http := HTTPRequest.new()
	add_child(http)
	http.request_completed.connect(_on_eavesdrop_done.bind(npc_id, http))

	var url := "%s/eavesdrop" % Config.BACKEND_BASE_URL
	var headers := PackedStringArray(["Content-Type: application/json"])
	var body := JSON.stringify({
		"npc_id": npc_id,
		"player_id": Config.PLAYER_ID,
	})
	var err := http.request(url, headers, HTTPClient.METHOD_POST, body)
	if err != OK:
		eavesdrop_failed.emit(npc_id, "request error: %s" % err)
		http.queue_free()

func _on_eavesdrop_done(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray, npc_id: String, http: HTTPRequest) -> void:
	http.queue_free()
	if result != HTTPRequest.RESULT_SUCCESS or code >= 400:
		eavesdrop_failed.emit(npc_id, "http %d / result %d" % [code, result])
		return
	var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
	if typeof(parsed) != TYPE_DICTIONARY:
		eavesdrop_failed.emit(npc_id, "invalid json")
		return
	eavesdrop_received.emit(npc_id, parsed)
