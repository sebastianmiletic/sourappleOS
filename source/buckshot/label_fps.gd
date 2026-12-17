extends Label

@onready var label_version: Label = $Label_Version

func _ready() -> void:
    label_version.hide()
    mouse_filter = Control.MOUSE_FILTER_IGNORE
    set_anchors_and_offsets_preset(Control.PRESET_TOP_LEFT)
    position = Vector2(12, 10)
    label_settings.font_size = 20
    label_settings.font_color = Color(0.94, 0.94, 0.96, 0.72)
    _on_timer_fps_timeout()

func _on_timer_fps_timeout() -> void:
    text = "%d FPS" % Engine.get_frames_per_second()
