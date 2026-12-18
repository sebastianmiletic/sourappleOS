#include <dlfcn.h>
#include <errno.h>
#include <linux/input.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include <SDL2/SDL_mixer.h>
#include "muxshare.h"
#include <common/ui/orientation.h>
#include <lvgl/src/extra/libs/tiny_ttf/lv_tiny_ttf.h>
#include "ui/ui_muxlaunch.h"

static mux_dialogue confirm_dlg;
static mux_dialogue update_dlg;
static struct theme_config update_theme;
#define UPDATE_SEGMENTS 12
static lv_obj_t *update_progress_row;
static lv_obj_t *update_segments[UPDATE_SEGMENTS];
static uint32_t update_accent = 0xA9BBDD;
static uint32_t update_track = 0x414A60;

static char offered_update[96];
static pid_t update_task;
static enum { UPDATE_OFFER, UPDATE_DOWNLOADING, UPDATE_READY, UPDATE_ERROR } update_phase;
static const char *const update_queue_tag = "/opt/sourapple/updater/queued/tag";


static mux_dialogue tour_dlg;
static int pending_power_action = 0;

static mux_dialogue *home_dialogue(void) {
    if (dialogue_active(&tour_dlg)) return &tour_dlg;
    if (dialogue_active(&update_dlg)) return &update_dlg;
    if (dialogue_active(&confirm_dlg)) return &confirm_dlg;
    return NULL;
}
static struct theme_config *home_dialogue_theme(void) {
    return dialogue_active(&update_dlg) ? &update_theme : &theme;
}
static uint32_t arc_hold_started = 0;
static int arc_hold_fired = 0;

static void show_confirm_dialog(const char *title) {
    lv_label_set_text(confirm_dlg.title_label, title);
    dialogue_open(&confirm_dlg, &theme);
}

static void show_tour_offer(void) {
    tour_dlg.active = 1;
    dialogue_open(&tour_dlg, &theme);
}

static void answer_tour_offer(const int accepted) {
    dialogue_dismiss(&tour_dlg);

    if (accepted) {
        orientation_accept();
        orientation_introduce(mux_module, lang.muxlaunch.title, lang.muxlaunch.overview);
        return;
    }

    orientation_decline();
}

#define SOUR_PINS(X) X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11)
#define PIN_INDEX(N) tile_pin##N,
#define LAUNCH(NAME, UDATA) 1,
enum {
    tile_explore, tile_favourites, tile_history, tile_apps,
    tile_info, tile_settings, tile_restart, tile_shutdown,
    tile_balatro, tile_terminal, tile_search, tile_fishy, tile_chlamydia, tile_opencloud, tile_music, tile_photos,
    SOUR_PINS(PIN_INDEX)
    ui_count_dynamic,
};

#undef PIN_INDEX
#define HOME_FIRST_PIN 12
#define HOME_LAYOUT_VERSION 4
static void home_save_editor_focus(void);
static void home_read_pins(void);
static struct home_pin {
    char kind[8], path[512], title[128];
} home_pins[ui_count_dynamic - tile_pin0];
static lv_obj_t *ui_pnl_music_launch, *ui_lbl_music_launch, *ui_ico_music_launch;
static lv_obj_t *ui_pnl_photos_launch, *ui_lbl_photos_launch, *ui_ico_photos_launch;
#define PIN_WIDGETS(N) static lv_obj_t *ui_pnl_pin##N##_launch, *ui_lbl_pin##N##_launch, *ui_ico_pin##N##_launch;
SOUR_PINS(PIN_WIDGETS)
#undef PIN_WIDGETS
static const char balatro_path[] = "/mnt/mmc/ROMS/Ports/Balatro.sh";
static lv_obj_t *ui_pnl_balatro_launch, *ui_lbl_balatro_launch, *ui_ico_balatro_launch;
static lv_obj_t *ui_pnl_terminal_launch, *ui_lbl_terminal_launch, *ui_ico_terminal_launch;
static lv_obj_t *ui_pnl_search_launch, *ui_lbl_search_launch, *ui_ico_search_launch;
static lv_obj_t *ui_pnl_fishy_launch, *ui_lbl_fishy_launch, *ui_ico_fishy_launch;
static lv_obj_t *ui_pnl_chlamydia_launch, *ui_lbl_chlamydia_launch, *ui_ico_chlamydia_launch;
static lv_obj_t *ui_pnl_opencloud_launch, *ui_lbl_opencloud_launch, *ui_ico_opencloud_launch;
#undef LAUNCH

static void list_nav_move(int steps, int direction);
static void mugar_focus(int target);

static void show_help(void) {
    const struct help_msg help_messages[] = {
#define LAUNCH(NAME, UDATA) {UDATA, lang.muxlaunch.help.NAME},
        LAUNCH_ELEMENTS
#undef LAUNCH
        {"balatro", "Play Balatro for Game Boy Advance."},
        {"terminal", "Open Mustard Terminal."},
        {"search", "Search installed games and apps."},
    };

    gen_help(current_item_index, help_messages, A_SIZE(help_messages), ui_group, items);
}

static void init_navigation_group(void) {
    static lv_obj_t *ui_objects[ui_count_dynamic];
    static lv_obj_t *ui_objects_glyph[ui_count_dynamic];
    static lv_obj_t *ui_objects_panel[ui_count_dynamic];

    char *item_labels[ui_count_dynamic] = {lang.muxlaunch.explore, lang.muxlaunch.collection, lang.muxlaunch.history,
                           lang.muxlaunch.apps,    "Customize",       lang.muxlaunch.config,
                           lang.muxlaunch.reboot,  lang.muxlaunch.shutdown, "Balatro", "Mustard Terminal", "Search", "Icarus", "Clamidia", "OpenCloud", "SourApple Music", "Photos"};

    char *item_labels_short[ui_count_dynamic] = {lang.muxlaunch.abbr.explore, lang.muxlaunch.abbr.collection,
                                 lang.muxlaunch.abbr.history, lang.muxlaunch.abbr.app,
                                 "Customize",    lang.muxlaunch.abbr.config,
                                 lang.muxlaunch.abbr.reboot,  lang.muxlaunch.abbr.shutdown, "Balatro", "Terminal", "Search", "Icarus", "Clamidia", "OpenCloud", "SourApple Music", "Photos"};

    char *glyph_names[ui_count_dynamic] = {"explore", "collection", "history", "apps", "info", "config", "reboot", "shutdown", "balatro", "terminal", "search", "fishy", "chlamydia", "opencloud", "music", "photos"};

    for (int i = tile_pin0; i < ui_count_dynamic; i++) {
        struct home_pin *pin = &home_pins[i - tile_pin0];
        item_labels[i] = *pin->title ? pin->title : "Pinned item";
        item_labels_short[i] = item_labels[i];
        glyph_names[i] = "apps";
    }
    reset_ui_groups();

    if (theme.grid.enabled) {
        list_nav_move(init_grid_static(ui_count_dynamic, item_labels, item_labels_short, glyph_names), +1);
    } else {
        INIT_STATIC_ITEM(-1, launch, explore, item_labels[0], glyph_names[0], 0);
        INIT_STATIC_ITEM(-1, launch, collection, item_labels[1], glyph_names[1], 0);
        INIT_STATIC_ITEM(-1, launch, history, item_labels[2], glyph_names[2], 0);
        INIT_STATIC_ITEM(-1, launch, apps, item_labels[3], glyph_names[3], 0);
        INIT_STATIC_ITEM(-1, launch, info, item_labels[4], glyph_names[4], 0);
        INIT_STATIC_ITEM(-1, launch, config, item_labels[5], glyph_names[5], 0);
        INIT_STATIC_ITEM(-1, launch, reboot, item_labels[6], glyph_names[6], 0);
        INIT_STATIC_ITEM(-1, launch, shutdown, item_labels[7], glyph_names[7], 0);
        INIT_STATIC_ITEM(-1, launch, balatro, item_labels[tile_balatro], glyph_names[tile_balatro], 0);
        INIT_STATIC_ITEM(-1, launch, terminal, item_labels[tile_terminal], glyph_names[tile_terminal], 0);
        INIT_STATIC_ITEM(-1, launch, search, item_labels[tile_search], glyph_names[tile_search], 0);
        INIT_STATIC_ITEM(-1, launch, fishy, item_labels[tile_fishy], glyph_names[tile_fishy], 0);
        INIT_STATIC_ITEM(-1, launch, chlamydia, item_labels[tile_chlamydia], glyph_names[tile_chlamydia], 0);

        INIT_STATIC_ITEM(-1, launch, opencloud, item_labels[tile_opencloud], glyph_names[tile_opencloud], 0);
        INIT_STATIC_ITEM(-1, launch, music, item_labels[tile_music], glyph_names[tile_music], 0);
        INIT_STATIC_ITEM(-1, launch, photos, item_labels[tile_photos], glyph_names[tile_photos], 0);
#define PIN_INIT(N) INIT_STATIC_ITEM(-1, launch, pin##N, item_labels[tile_pin##N], glyph_names[tile_pin##N], 0);
        SOUR_PINS(PIN_INIT)
#undef PIN_INIT

        add_ui_groups(ui_objects, NULL, ui_objects_glyph, ui_objects_panel, 0);
        list_nav_move(direct_to_previous(ui_objects, ui_count_dynamic, &nav_moved), +1);
    }
}

static void list_nav_move(const int steps, const int direction) {
    if (first_open) {
        first_open = 0;
    } else {
        nav_unsuppress_shake();
        play_sound(snd_navigate);
    }

    for (int step = 0; step < steps; ++step) {
        if (!grid_mode_enabled) apply_text_long_dot(&theme, lv_group_get_focused(ui_group));

        if (direction < 0) {
            current_item_index = current_item_index == 0 ? ui_count_dynamic - 1 : current_item_index - 1;
        } else {
            current_item_index = current_item_index == ui_count_dynamic - 1 ? 0 : current_item_index + 1;
        }

        if (!is_carousel_grid_mode()) {
            nav_move(ui_group, direction);
            nav_move(ui_group_glyph, direction);
            nav_move(ui_group_panel, direction);
        }

        if (grid_mode_enabled) update_grid(direction);
    }

    if (!grid_mode_enabled) {
        update_scroll_position(
            theme.mux.item.count, theme.mux.item.panel, ui_count_dynamic, current_item_index, ui_pnl_content
        );
        set_label_long_mode(&theme, lv_group_get_focused(ui_group), config.visual.name_scroll);
    } else {
        lv_label_set_text(ui_lbl_grid_current_item, items[current_item_index].name);
    }

    nav_moved = 1;
}

static void list_nav_prev(const int steps) {
    list_nav_move(steps, -1);
}

static void list_nav_next(const int steps) {
    list_nav_move(steps, +1);
}

#define HOME_DOUBLE_PRESS_MS 600

static lv_obj_t *status_panel;
static lv_obj_t *quick_value[13];
static lv_obj_t *quick_action_cards[6], *quick_music_buttons[3];
static lv_obj_t *quick_sliders[2];
static lv_obj_t *quick_gauges[8];
static lv_obj_t *quick_page, *quick_clock, *quick_battery, *quick_battery_icon, *quick_track;
static lv_obj_t *quick_play, *quick_pause, *quick_progress, *quick_elapsed, *quick_duration, *quick_hint;
static lv_obj_t *vpn_page, *vpn_title, *vpn_detail, *vpn_toggle, *vpn_rows[2], *quick_tabs[2];
static int vpn_visible, vpn_choice;
static pid_t vpn_task;
static void vpn_refresh(void);
static void vpn_run(const char *action);
static lv_obj_t *quick_picker, *quick_choice_card[6], *quick_choice_label[6], *quick_choice_detail[6];
static lv_obj_t *quick_choice_bar[6];
static int quick_choice, quick_choice_count;
static const char *quick_picker_kind;
static pid_t quick_picker_task;
static char quick_choice_key[32][96], quick_choice_name[32][96], quick_choice_status[32][48];
static void quick_picker_render(void);
static void quick_picker_open(const char *kind);
static void quick_picker_close(void);
static void quick_picker_select(void);
static void quick_picker_run(const char *action, const char *key);
static char quick_text[13][96];
static uint32_t quick_color[13];
static int quick_selection, quick_music_focus;
static pid_t quick_task, quick_network_task;
static unsigned quick_network_counter;
static lv_timer_t *status_timer;
static lv_timer_t *home_tap_timer;
static int home_event_fd = -1;
static int home_button_down;
static int home_button_combo;
static unsigned long long cpu_prev_total;
static unsigned long long cpu_prev_idle;

static int status_read(const char *path, char *value, const size_t capacity) {
    FILE *file = fopen(path, "r");
    if (!file) return 0;
    const int ok = fgets(value, (int) capacity, file) != NULL;
    fclose(file);
    if (ok) value[strcspn(value, "\r\n")] = '\0';
    return ok;
}

static long status_number(const char *path) {
    char value[48];
    if (!status_read(path, value, sizeof(value))) return -1;
    char *end;
    const long number = strtol(value, &end, 10);
    return end != value && !*end ? number : -1;
}

static int charging_now(void) {
    const long online = status_number("/sys/class/power_supply/axp2202-usb/online");
    char state[24];
    const int have_status = status_read("/sys/class/power_supply/axp2202-battery/status", state, sizeof(state));
    if (online >= 0) return online == 1 && (!have_status || strcmp(state, "Full") != 0);
    return have_status && strcmp(state, "Charging") == 0;
}

static void battery_glyph(lv_obj_t *image, int charging) {
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "M:%s/quick-icons/battery%s.png", theme_base, charging ? "-charge" : "");
    const char *old = lv_img_get_src(image);
    if (!old || strcmp(old, path)) lv_img_set_src(image, path);
}

static long status_temp(const char *name) {
    char path[96];
    char type[48];
    for (int zone = 0; zone < 12; zone++) {
        snprintf(path, sizeof(path), "/sys/class/thermal/thermal_zone%d/type", zone);
        if (!status_read(path, type, sizeof(type)) || strcmp(type, name) != 0) continue;
        snprintf(path, sizeof(path), "/sys/class/thermal/thermal_zone%d/temp", zone);
        const long value = status_number(path);
        if (value >= 0) return (value + 500) / 1000;
    }
    return -1;
}

static long status_cpu(void) {
    char stats[256];
    unsigned long long times[8];
    if (!status_read("/proc/stat", stats, sizeof(stats)) ||
        sscanf(stats, "cpu %llu %llu %llu %llu %llu %llu %llu %llu",
               &times[0], &times[1], &times[2], &times[3], &times[4], &times[5], &times[6], &times[7]) != 8) return -1;
    unsigned long long total = 0;
    for (size_t i = 0; i < A_SIZE(times); i++) total += times[i];
    const unsigned long long idle = times[3] + times[4];
    const unsigned long long elapsed = total - cpu_prev_total;
    const unsigned long long idle_delta = idle - cpu_prev_idle;
    const long load = cpu_prev_total && elapsed && idle_delta <= elapsed ? (long) ((elapsed - idle_delta) * 100 / elapsed) : -1;
    cpu_prev_total = total;
    cpu_prev_idle = idle;
    return load;
}

static void status_memory(char *value, const size_t capacity) {
    FILE *file = fopen("/proc/meminfo", "r");
    if (!file) return;
    long total = 0, available = 0;
    char line[128];
    while (fgets(line, sizeof(line), file)) {
        if (sscanf(line, "MemTotal: %ld", &total) == 1) continue;
        if (sscanf(line, "MemAvailable: %ld", &available) == 1) break;
    }
    fclose(file);
    if (total > 0 && available > 0) snprintf(value, capacity, "%ld / %ld MB", (total - available) / 1024, total / 1024);
}

static void quick_value_set(int index, const char *text, uint32_t color) {
    if (!quick_value[index]) return;
    if (strcmp(quick_text[index], text)) {
        snprintf(quick_text[index], sizeof(quick_text[index]), "%s", text);
        lv_label_set_text(quick_value[index], quick_text[index]);
    }
    if (quick_color[index] != color) {
        quick_color[index] = color;
        lv_obj_set_style_text_color(quick_value[index], lv_color_hex(color), 0);
    }
}

static void quick_numeric(int index, long n, const char *suffix, uint32_t color) {
    char value[32] = "—";
    if (n >= 0) snprintf(value, sizeof(value), "%ld%s", n, suffix);
    quick_value_set(index, value, n < 0 ? 0x9caaba : color);
}

static uint32_t quick_load_color(long n) {
    return n >= 85 ? 0xff888e : n >= 65 ? 0xffcf80 : 0x79e1ba;
}

static void quick_update_music(void) {
    char track[96] = "No tracks", timing[64], elapsed_text[24], duration_text[24];
    int elapsed = 0, duration = 0, playing = 0;
    FILE *file = fopen("/run/waveos-now-playing", "r");
    if (file) {
        if (fgets(track, sizeof(track), file)) {
            track[strcspn(track, "\r\n")] = '\0';
            if (fgets(timing, sizeof(timing), file) &&
                sscanf(timing, "%d %d %d", &elapsed, &duration, &playing) != 3) {
                elapsed = duration = playing = 0;
            }
        }
        fclose(file);
    }
    if (strcmp(track, lv_label_get_text(quick_track))) lv_label_set_text(quick_track, track);
    if (playing) {
        lv_obj_add_flag(quick_play, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(quick_pause, LV_OBJ_FLAG_HIDDEN);
    } else {
        lv_obj_clear_flag(quick_play, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(quick_pause, LV_OBJ_FLAG_HIDDEN);
    }
    lv_bar_set_value(quick_progress, duration > 0 ? elapsed * 100 / duration : 0, LV_ANIM_OFF);
    snprintf(elapsed_text, sizeof(elapsed_text), "%d:%02d", elapsed / 60, elapsed % 60);
    snprintf(duration_text, sizeof(duration_text), "%d:%02d", duration / 60, duration % 60);
    if (strcmp(elapsed_text, lv_label_get_text(quick_elapsed))) lv_label_set_text(quick_elapsed, elapsed_text);
    if (strcmp(duration_text, lv_label_get_text(quick_duration))) lv_label_set_text(quick_duration, duration_text);
}

static void status_refresh(lv_timer_t *timer __attribute__((unused))) {
    if (vpn_visible) vpn_refresh();
    if (quick_picker_task > 0 && waitpid(quick_picker_task, NULL, WNOHANG) != 0) quick_picker_task = 0;
    if (quick_picker) quick_picker_render();
    if (quick_network_task > 0 && waitpid(quick_network_task, NULL, WNOHANG) != 0) quick_network_task = 0;
    if (!quick_network_task && quick_network_counter++ % 4 == 0) {
        char script[MAX_BUFFER_SIZE];
        snprintf(script, sizeof(script), "%s/explorer/quick-status.sh", theme_base);
        quick_network_task = fork();
        if (!quick_network_task) {
            unsetenv("LD_PRELOAD");
            execl("/bin/sh", "sh", script, (char *) NULL);
            _exit(127);
        }
    }
    if (quick_task > 0 && waitpid(quick_task, NULL, WNOHANG) != 0) quick_task = 0;
    char wifi[96] = "", bt[96] = "", ram[32] = "—", gpu[36] = "—";
    status_read("/run/sourapple-quick/wifi", wifi, sizeof(wifi));
    status_read("/run/sourapple-quick/bluetooth", bt, sizeof(bt));
    const int online = wifi[0] != 0;
    const long battery = status_number("/sys/class/power_supply/axp2202-battery/capacity");
    const long cpu = status_cpu(), gpu_hz = status_number("/sys/class/devfreq/gpu/cur_freq");
    const long gpu_load = status_number("/sys/class/devfreq/gpu/load");
    const long temp = status_temp("cpu_thermal_zone");
    const long gpu_temp = status_temp("gpu_thermal_zone");
    const long volume = status_number("/opt/muos/config/settings/general/volume");
    const long brightness_raw = status_number("/opt/muos/config/settings/general/brightness");
    const long brightness_max = status_number("/opt/muos/device/config/screen/bright");
    const long brightness = brightness_raw >= 0 && brightness_max > 0 ? brightness_raw * 100 / brightness_max : -1;
    const int low_power = file_exist("/run/waveos-power-cap");
    const uint32_t silver = 0xdce0eb;
    char state[64];
    quick_value_set(0, online ? wifi : "Offline", online ? 0xa5d4c1 : 0x959bad);
    quick_value_set(1, bt[0] ? bt : "Bluetooth", 0xa8b6dd);
    quick_numeric(2, battery, "%", battery <= 20 ? 0xff9a9f : silver);
    if (cpu >= 0 && temp >= 0) snprintf(state, sizeof(state), "%ld%% · %ld°", cpu, temp);
    else if (cpu >= 0) snprintf(state, sizeof(state), "%ld%%", cpu);
    else if (temp >= 0) snprintf(state, sizeof(state), "%ld°", temp);
    else snprintf(state, sizeof(state), "—");
    quick_value_set(3, state, temp >= 75 ? 0xff9a9f : silver);
    if (gpu_load >= 0 && gpu_load <= 100 && gpu_temp >= 0) {
        snprintf(gpu, sizeof(gpu), "%ld%% · %ld°", gpu_load, gpu_temp);
    } else if (gpu_temp >= 0) snprintf(gpu, sizeof(gpu), "%ld°", gpu_temp);
    else if (gpu_hz > 0) snprintf(gpu, sizeof(gpu), "%ld MHz", gpu_hz / 1000000);
    quick_value_set(4, gpu, gpu_temp >= 75 ? 0xff9a9f : silver);
    status_memory(ram, sizeof(ram));
    long used, total;
    const long memory = sscanf(ram, "%ld / %ld MB", &used, &total) == 2 && total > 0 ? used * 100 / total : -1;
    quick_numeric(5, memory, "%", quick_load_color(memory));
    quick_value_set(8, low_power ? "On" : "Off", low_power ? 0xa5d4c1 : 0x959bad);
    quick_numeric(9, volume, "%", silver);
    quick_numeric(10, brightness, "%", silver);
    quick_value_set(12, online ? "Choose network" : "Offline", silver);
    const long fractions[] = {0, 0, battery, cpu,
                             gpu_load >= 0 && gpu_load <= 100 ? gpu_load : gpu_temp,
                             memory};
    for (size_t i = 0; i < A_SIZE(fractions); ++i)
        if (quick_gauges[i]) lv_bar_set_value(quick_gauges[i], fractions[i] < 0 ? 0 : (int) fractions[i], LV_ANIM_OFF);
    lv_bar_set_value(quick_sliders[0], volume < 0 ? 0 : (int) volume, LV_ANIM_OFF);
    lv_bar_set_value(quick_sliders[1], brightness < 0 ? 0 : (int) brightness, LV_ANIM_OFF);
    const char *clock = get_datetime();
    if (clock && strcmp(clock, lv_label_get_text(quick_clock))) lv_label_set_text(quick_clock, clock);
    snprintf(state, sizeof(state), battery >= 0 ? "%ld%%" : "—", battery);
    if (strcmp(state, lv_label_get_text(quick_battery))) lv_label_set_text(quick_battery, state);
    const int charging = charging_now();
    battery_glyph(quick_battery_icon, charging);
    lv_obj_set_style_text_color(quick_battery, lv_color_hex(charging ? 0x60e49a : 0xc0c5d5), 0);
    quick_update_music();
}

static void status_close(void) {
    if (!status_panel) return;
    quick_picker_close();
    lv_timer_del(status_timer);
    status_timer = NULL;
    lv_obj_del(status_panel);
    status_panel = NULL;
}

static void quick_select(int delta) {
    if (quick_picker) {
        if (quick_choice_count) quick_choice = (quick_choice + delta + quick_choice_count) % quick_choice_count;
        quick_picker_render();
        return;
    }
    if (vpn_visible) {
        vpn_choice = (vpn_choice + delta + 2) % 2;
        vpn_refresh();
        return;
    }
    quick_selection = (quick_selection + delta + 6) % 6;
    lv_label_set_text(quick_hint, quick_selection == 0 ? "Left / Right Adjust    A Mixer    B Back"
                                : quick_selection == 3 ? "Left / Right Choose    A Select    B Back"
                                                       : "D-pad Adjust    A Select    B Back");
    for (int i = 0; i < 6; ++i) {
        const int active = i == quick_selection;
        lv_obj_set_style_bg_opa(quick_action_cards[i], active ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_opa(quick_action_cards[i], active ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
    }
    for (int i = 0; i < 3; ++i) {
        const int focused = quick_selection == 3 && i == quick_music_focus;
        lv_obj_set_style_bg_opa(quick_music_buttons[i], focused ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
    }
}

static void quick_apply(int delta) {
    if (quick_picker) {
        if (strcmp(quick_picker_kind, "volume") == 0) {
            if (delta && quick_choice_count) {
                quick_picker_run(delta < 0 ? "left" : "right", quick_choice_key[quick_choice]);
            }
        } else if (delta == 0) quick_picker_select();
        return;
    }
    if (vpn_visible) {
        if (!delta) vpn_run(vpn_choice == 0 ? "quick-toggle" : "quick-check");
        return;
    }
    const char *action = NULL;
    if (quick_selection == 0) {
        if (!delta) {
            quick_picker_open("volume");
            return;
        }
        action = delta < 0 ? "volume-down" : "volume-up";
    }
    else if (quick_selection == 1 && delta) action = delta < 0 ? "brightness-down" : "brightness-up";
    else if (quick_selection == 2 && delta == 0) action = "power";
    else if (quick_selection == 3) {
        static const char *const transport[] = {"previous", "music", "next"};
        if (delta) {
            int focus = quick_music_focus + delta;
            if (focus >= 0 && focus < 3) quick_music_focus = focus;
            quick_select(0);
            return;
        }
        action = transport[quick_music_focus];
    }
    else if (quick_selection >= 4 && delta == 0) {
        quick_picker_open(quick_selection == 4 ? "wifi" : "bluetooth");
        return;
    }
    if (quick_task > 0 && waitpid(quick_task, NULL, WNOHANG) != 0) quick_task = 0;
    if (!action || quick_task > 0) return;
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "%s/explorer/wave-controls.sh", theme_base);
    quick_task = fork();
    if (!quick_task) {
        unsetenv("LD_PRELOAD");
        execl("/bin/sh", "sh", path, action, (char *) NULL);
        _exit(127);
    }
}

#define QUICK_WIDTH 376

static lv_obj_t *quick_box(lv_obj_t *parent, int x, int y, int w, int h) {
    lv_obj_t *box = lv_obj_create(parent);
    lv_obj_remove_style_all(box);
    lv_obj_clear_flag(box, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_pos(box, x, y);
    lv_obj_set_size(box, w, h);
    return box;
}

static lv_obj_t *quick_label(lv_obj_t *parent, int x, int y, const char *text) {
    lv_obj_t *label = lv_label_create(parent);
    lv_obj_set_style_text_color(label, lv_color_hex(0xc0c5d5), 0);
    lv_label_set_text(label, text);
    lv_obj_set_pos(label, x, y);
    return label;
}

static lv_obj_t *quick_icon(lv_obj_t *parent, int x, int y, const char *name, int scale) {
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "M:%s/quick-icons/%s.png", theme_base, name);
    lv_obj_t *image = lv_img_create(parent);
    lv_img_set_src(image, path);
    lv_img_set_pivot(image, 0, 0);
    lv_img_set_zoom(image, scale);
    lv_obj_set_pos(image, x, y);
    return image;
}

static void vpn_run(const char *action) {
    if (vpn_task > 0 && waitpid(vpn_task, NULL, WNOHANG) == 0) return;
    char script[MAX_BUFFER_SIZE];
    snprintf(script, sizeof(script), "%s/explorer/clamidia_client.py", theme_base);
    vpn_task = fork();
    if (vpn_task == 0) {
        unsetenv("LD_PRELOAD");
        execlp("python3", "python3", script, action, (char *) NULL);
        _exit(127);
    }
}

static void vpn_refresh(void) {
    char status[96] = "Checking…", toggle[48] = "Connect", detail[224] = "";
    FILE *state = fopen("/run/sourapple-clamidia/quick.txt", "r");
    if (state) {
        char *fields[] = {status, toggle, detail};
        const int sizes[] = {sizeof(status), sizeof(toggle), sizeof(detail)};
        for (size_t index = 0; index < A_SIZE(fields); ++index) {
            if (fgets(fields[index], sizes[index], state))
                fields[index][strcspn(fields[index], "\r\n")] = '\0';
        }
        fclose(state);
    }
    lv_label_set_text(vpn_title, status);
    lv_label_set_text(vpn_toggle, toggle);
    lv_label_set_text(vpn_detail, detail);
    for (int index = 0; index < 2; ++index)
        lv_obj_set_style_bg_color(vpn_rows[index], lv_color_hex(index == vpn_choice ? 0x303b54 : 0x202638), 0);
}

static lv_obj_t *quick_bar(lv_obj_t *parent, int x, int y, int w) {
    lv_obj_t *bar = lv_bar_create(parent);
    lv_obj_set_pos(bar, x, y);
    lv_obj_set_size(bar, w, 7);
    lv_obj_set_style_bg_color(bar, lv_color_hex(0x292d39), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(bar, LV_OPA_COVER, LV_PART_MAIN);
    lv_obj_set_style_radius(bar, 4, LV_PART_MAIN);
    lv_obj_set_style_bg_color(bar, lv_color_hex(0x9ba2b8), LV_PART_INDICATOR);
    lv_obj_set_style_bg_opa(bar, LV_OPA_COVER, LV_PART_INDICATOR);
    lv_obj_set_style_radius(bar, 4, LV_PART_INDICATOR);
    return bar;
}

static void quick_rule(lv_obj_t *page, int y) {
    lv_obj_t *rule = quick_box(page, 20, y, QUICK_WIDTH - 40, 1);
    lv_obj_set_style_bg_color(rule, lv_color_hex(0x424658), 0);
    lv_obj_set_style_bg_opa(rule, LV_OPA_COVER, 0);
}

static void quick_focus_style(lv_obj_t *obj) {
    lv_obj_set_style_radius(obj, 7, 0);
    lv_obj_set_style_bg_color(obj, lv_color_hex(0x2d3445), 0);
    lv_obj_set_style_border_color(obj, lv_color_hex(0x666f88), 0);
    lv_obj_set_style_border_width(obj, 1, 0);
}

static void quick_picker_run(const char *action, const char *key) {
    if (quick_picker_task > 0 && waitpid(quick_picker_task, NULL, WNOHANG) == 0) return;
    char script[MAX_BUFFER_SIZE];
    snprintf(script, sizeof(script), "%s/explorer/connectivity.py", theme_base);
    quick_picker_task = fork();
    if (!quick_picker_task) {
        unsetenv("LD_PRELOAD");
        execlp("python3", "python3", script, action, quick_picker_kind, key, (char *) NULL);
        _exit(127);
    }
}

static void quick_picker_render(void) {
    char path[96], line[264];
    snprintf(path, sizeof(path), "/run/sourapple-quick/%s.tsv", quick_picker_kind);
    FILE *rows = fopen(path, "r");
    quick_choice_count = 0;
    if (rows) {
        while (quick_choice_count < 32 && fgets(line, sizeof(line), rows)) {
            const int i = quick_choice_count;
            if (sscanf(line, "%95[^\t]\t%95[^\t]\t%47[^\n]", quick_choice_key[i],
                       quick_choice_name[i], quick_choice_status[i]) == 3) ++quick_choice_count;
        }
        fclose(rows);
    }
    const int mixer = strcmp(quick_picker_kind, "volume") == 0;
    if (quick_choice >= quick_choice_count) quick_choice = quick_choice_count ? quick_choice_count - 1 : 0;
    int first = quick_choice > 4 ? quick_choice - 4 : 0;
    for (int i = 0; i < 6; ++i) {
        const int row = i + first;
        const int valid = row < quick_choice_count;
        const char *name = valid ? quick_choice_name[row] :
            i == 0 ? (mixer ? "Loading levels…" : quick_picker_task > 0 ? "Checking…" : "No paired devices") : "";
        const char *detail = valid ? quick_choice_status[row] : "";
        if (strcmp(lv_label_get_text(quick_choice_label[i]), name)) lv_label_set_text(quick_choice_label[i], name);
        if (strcmp(lv_label_get_text(quick_choice_detail[i]), detail)) lv_label_set_text(quick_choice_detail[i], detail);
        if (mixer) {
            int volume;
            if (valid && sscanf(detail, "%d%%", &volume) == 1) {
                lv_obj_clear_flag(quick_choice_bar[i], LV_OBJ_FLAG_HIDDEN);
                lv_bar_set_value(quick_choice_bar[i], volume, LV_ANIM_OFF);
                if (strcmp(quick_choice_key[row], "effects") == 0) {
                    config.settings.general.soundvol = volume;
                    set_nav_volume(volume * MIX_MAX_VOLUME / 100);
                }
            } else {
                lv_obj_add_flag(quick_choice_bar[i], LV_OBJ_FLAG_HIDDEN);
            }
        }
        lv_obj_set_style_bg_opa(quick_choice_card[i], valid && row == quick_choice ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_opa(quick_choice_card[i], valid && row == quick_choice ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
    }
}

static void quick_picker_open(const char *kind) {
    quick_picker_kind = kind;
    quick_choice = 0;
    quick_picker = quick_box(status_panel, 16, 65, 340, 358);
    lv_obj_set_style_radius(quick_picker, 12, 0);
    lv_obj_set_style_bg_color(quick_picker, lv_color_hex(0x191e2b), 0);
    lv_obj_set_style_bg_opa(quick_picker, LV_OPA_COVER, 0);
    quick_icon(quick_picker, 14, 10, kind, 180);
    const int mixer = strcmp(kind, "volume") == 0;
    quick_label(quick_picker, 45, 12, mixer ? "Volume mixer" :
                strcmp(kind, "wifi") == 0 ? "Wi-Fi networks" : "Bluetooth devices");
    for (int i = 0; i < 6; ++i) {
        lv_obj_t *card = quick_choice_card[i] = quick_box(quick_picker, 10, 47 + i * 49, 320, 46);
        quick_focus_style(card);
        quick_choice_label[i] = quick_label(card, 10, mixer ? 4 : 3, "");
        lv_obj_set_width(quick_choice_label[i], 298);
        lv_label_set_long_mode(quick_choice_label[i], LV_LABEL_LONG_DOT);
        quick_choice_detail[i] = quick_label(card, mixer ? 201 : 10, mixer ? 13 : 24, "");
        lv_obj_set_style_text_color(quick_choice_detail[i], lv_color_hex(0x8e9ab5), 0);
        if (mixer) {
            quick_choice_bar[i] = quick_bar(card, 10, 31, 182);
            lv_obj_add_flag(quick_choice_bar[i], LV_OBJ_FLAG_HIDDEN);
        }
    }
    lv_label_set_text(quick_hint, mixer ? "Left / Right Adjust    B Back" : "D-pad Navigate    A Select    B Back");
    quick_picker_run("list", NULL);
    quick_picker_render();
}

static void quick_picker_close(void) {
    if (!quick_picker) return;
    lv_obj_del(quick_picker);
    quick_picker = NULL;
    quick_select(0);
}

static void quick_picker_select(void) {
    if (!quick_choice_count) return;
    const char *key = quick_choice_key[quick_choice];
    if (strcmp(key, "settings") == 0) {
        status_close();
        load_mux("net_profile");
        mux_input_stop();
        return;
    }
    quick_picker_run("select", key);
}

static void status_open(void) {
    static const char *const radios[] = {"wifi", "bluetooth"};
    static const char *const stats[] = {"CPU", "GPU", "RAM"};
    static const char *const stats_icons[] = {"cpu", "gpu", "ram"};
    static const char *const settings[] = {"Volume", "Brightness", "Low power"};
    static const char *const icons_settings[] = {"volume", "brightness", "power"};
    static const int setting_values[] = {9, 10, 8};
    memset(quick_value, 0, sizeof(quick_value));
    memset(quick_gauges, 0, sizeof(quick_gauges));
    memset(quick_text, 0, sizeof(quick_text));
    memset(quick_color, 0, sizeof(quick_color));
    status_panel = quick_box(ui_screen, 0, 0, QUICK_WIDTH, 480);
    lv_obj_set_style_bg_color(status_panel, lv_color_hex(0x11141d), 0);
    lv_obj_set_style_bg_opa(status_panel, LV_OPA_COVER, 0);
    lv_obj_set_style_border_color(status_panel, lv_color_hex(0x333747), 0);
    lv_obj_set_style_border_width(status_panel, 1, 0);
    lv_obj_set_style_radius(status_panel, 12, 0);
    quick_page = quick_box(status_panel, 0, 0, QUICK_WIDTH - 2, 478);
    for (int index = 0; index < 2; ++index) {
        quick_tabs[index] = quick_box(status_panel, 19 + index * 56, 12, 48, 34);
        lv_obj_set_style_radius(quick_tabs[index], 7, 0);
        lv_obj_set_style_bg_color(quick_tabs[index], lv_color_hex(0x303b54), 0);
        lv_obj_set_style_bg_opa(quick_tabs[index], index == 0 ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
        quick_icon(quick_tabs[index], 12, 5, index == 0 ? "settings" : "vpn", 192);
    }
    vpn_page = quick_box(status_panel, 0, 56, QUICK_WIDTH - 2, 374);
    quick_label(vpn_page, 22, 12, "Clamidia VPN");
    vpn_title = quick_label(vpn_page, 22, 51, "");
    for (int index = 0; index < 2; ++index) {
        vpn_rows[index] = quick_box(vpn_page, 18, 95 + index * 53, 340, 44);
        lv_obj_set_style_radius(vpn_rows[index], 8, 0);
        lv_obj_set_style_bg_opa(vpn_rows[index], LV_OPA_COVER, 0);
        lv_obj_t *label = quick_label(vpn_rows[index], 15, 0, index == 0 ? "Connect" : "Check connection");
        lv_obj_align(label, LV_ALIGN_LEFT_MID, 15, 0);
        if (index == 0) vpn_toggle = label;
    }
    vpn_detail = quick_label(vpn_page, 22, 212, "");
    lv_obj_set_width(vpn_detail, 325);
    lv_label_set_long_mode(vpn_detail, LV_LABEL_LONG_WRAP);
    lv_obj_add_flag(vpn_page, LV_OBJ_FLAG_HIDDEN);
    vpn_visible = vpn_choice = 0;
    quick_clock = quick_label(status_panel, 184, 18, "");
    quick_battery_icon = quick_icon(status_panel, 281, 15, "battery", 192);
    quick_battery = quick_label(status_panel, 310, 18, "");
    quick_rule(status_panel, 54);
    quick_rule(status_panel, 433);
    quick_hint = quick_label(status_panel, 20, 447, "D-pad Adjust    A Select    B Back");
    for (int i = 0; i < 2; ++i) {
        lv_obj_t *row = quick_action_cards[i + 4] = quick_box(quick_page, 18, 62 + i * 39, 340, 33);
        quick_focus_style(row);
        quick_icon(row, 8, 5, radios[i], 184);
        quick_value[i] = quick_label(row, 39, 0, "—");
        lv_obj_set_width(quick_value[i], 274);
        lv_label_set_long_mode(quick_value[i], LV_LABEL_LONG_DOT);
        lv_obj_align(quick_value[i], LV_ALIGN_LEFT_MID, 39, 0);
        quick_label(row, 319, 4, "›");
    }
    for (int i = 0; i < 3; ++i) {
        const int x = 22 + i * 112;
        quick_icon(quick_page, x + 1, 148, stats_icons[i], 148);
        quick_label(quick_page, x + 25, 145, stats[i]);
        quick_value[i + 3] = quick_label(quick_page, x + 2, 170, "—");
        quick_gauges[i + 3] = quick_bar(quick_page, x + 2, 194, 96);
    }
    quick_rule(quick_page, 208);
    for (int i = 0; i < 3; ++i) {
        lv_obj_t *row = quick_action_cards[i] = quick_box(quick_page, 18, 216 + i * 39, 340, 34);
        quick_focus_style(row);
        quick_icon(row, 8, 6, icons_settings[i], 176);
        lv_obj_align(quick_label(row, 0, 0, settings[i]), LV_ALIGN_LEFT_MID, 39, 0);
        quick_value[setting_values[i]] = quick_label(row, 0, 0, "—");
        lv_obj_align(quick_value[setting_values[i]], LV_ALIGN_RIGHT_MID, -13, 0);
        lv_obj_set_width(quick_value[setting_values[i]], 60);
        lv_obj_set_style_text_align(quick_value[setting_values[i]], LV_TEXT_ALIGN_RIGHT, 0);
        if (i < 2) quick_sliders[i] = quick_bar(row, 164, 13, 102);
    }
    quick_rule(quick_page, 336);
    lv_obj_t *music_row = quick_action_cards[3] = quick_box(quick_page, 18, 344, 340, 81);
    quick_focus_style(music_row);
    quick_icon(music_row, 10, 12, "music", 208);
    quick_track = quick_label(music_row, 48, 12, "No tracks");
    lv_obj_set_width(quick_track, 153);
    lv_label_set_long_mode(quick_track, LV_LABEL_LONG_DOT);
    for (int i = 0; i < 3; ++i) {
        quick_music_buttons[i] = quick_box(music_row, 206 + i * 41, 5, 32, 32);
        lv_obj_set_style_radius(quick_music_buttons[i], 7, 0);
        lv_obj_set_style_bg_color(quick_music_buttons[i], lv_color_hex(0x67718f), 0);
    }
    quick_icon(quick_music_buttons[0], 5, 5, "previous", 176);
    quick_play = quick_icon(quick_music_buttons[1], 5, 5, "play", 176);
    quick_pause = quick_icon(quick_music_buttons[1], 5, 5, "pause", 176);
    quick_icon(quick_music_buttons[2], 5, 5, "next", 176);
    quick_progress = quick_bar(music_row, 48, 48, 276);
    quick_elapsed = quick_label(music_row, 48, 56, "0:00");
    quick_duration = quick_label(music_row, 0, 0, "0:00");
    lv_obj_set_width(quick_duration, 70);
    lv_obj_set_style_text_align(quick_duration, LV_TEXT_ALIGN_RIGHT, 0);
    lv_obj_align(quick_duration, LV_ALIGN_TOP_RIGHT, -16, 56);
    quick_selection = 0;
    quick_music_focus = 1;
    quick_select(0);
    cpu_prev_total = 0;
    quick_network_counter = 0;
    status_refresh(NULL);
    status_timer = lv_timer_create(status_refresh, 1000, NULL);

}

static void update_fill_progress(unsigned percent) {
    for (unsigned i = 0; i < UPDATE_SEGMENTS; ++i) {
        const int level = (int) (percent * UPDATE_SEGMENTS) - (int) (i * 100);
        lv_obj_set_style_bg_color(update_segments[i], lv_color_hex(level > 0 ? update_accent : update_track), 0);
        lv_obj_set_style_bg_opa(update_segments[i], level > 0 && level < 100 ? 100 + level * 155 / 100 : LV_OPA_COVER, 0);
    }
}

static void update_read_progress(void) {
    FILE *file = fopen("/run/sourapple-update-progress", "r");
    if (!file) return;
    char tag[96], phase[16];
    unsigned long long received = 0, total = 0;
    const int fields = fgets(tag, sizeof(tag), file) && fscanf(file, "%15s %llu %llu", phase, &received, &total) == 3;
    fclose(file);
    if (!fields) return;
    tag[strcspn(tag, "\r\n")] = '\0';
    if (strcmp(tag, offered_update) || !total || received > total) return;
    const unsigned percent = (unsigned) (100 * received / total);
    char title[48];
    if (!strcmp(phase, "verify") || !strcmp(phase, "ready")) {
        lv_label_set_text(update_dlg.title_label, "Verifying update…");
    } else {
        snprintf(title, sizeof(title), "Downloading %u%%", percent);
        lv_label_set_text(update_dlg.title_label, title);
    }
    update_fill_progress(percent);
}

static void update_popup_state(int phase, const char *title, const char *description) {
    update_phase = phase;
    if (phase == UPDATE_DOWNLOADING || phase == UPDATE_READY) {
        lv_obj_clear_flag(update_progress_row, LV_OBJ_FLAG_HIDDEN);
        update_fill_progress(phase == UPDATE_READY ? 100 : 0);
    } else {
        lv_obj_add_flag(update_progress_row, LV_OBJ_FLAG_HIDDEN);
    }
    lv_label_set_text(update_dlg.title_label, title);
    dialogue_set_description(&update_dlg, description);
    lv_label_set_text(update_dlg.options[0], "Later");
    lv_label_set_text(update_dlg.options[1], phase == UPDATE_READY ? "Restart" : phase == UPDATE_ERROR ? "Retry" : "Update now");
    if (phase == UPDATE_DOWNLOADING) {
        lv_obj_add_flag(update_dlg.option_row, LV_OBJ_FLAG_HIDDEN);
    } else {
        lv_obj_clear_flag(update_dlg.option_row, LV_OBJ_FLAG_HIDDEN);
        update_dlg.selected = 0;
        dialogue_refresh(&update_dlg, &update_theme);
    }
    if (dialogue_active(&update_dlg)) {
        lv_obj_update_layout(update_dlg.panel);
        lv_obj_set_y(update_dlg.panel, (LV_VER_RES - lv_obj_get_height(update_dlg.panel)) / 2);
    }
}

static void update_remember(const char *path, const char *tag) {
    FILE *seen = fopen(path, "w");
    if (seen) {
        fprintf(seen, "%s\n", tag);
        fclose(seen);
    }
}

static void update_ready(void) {
    update_remember("/run/sourapple-update-ready-offered", offered_update);
    update_popup_state(UPDATE_READY, "Ready to install", "Restart to install the verified update.");
}

static void update_begin(void) {
    update_popup_state(UPDATE_DOWNLOADING, "Updating…", "Downloading and verifying the update.");
    update_task = fork();
    if (update_task == 0) {
        unsetenv("LD_PRELOAD");
        execlp("python3", "python3", "/opt/sourapple/update.py", "queue", offered_update, (char *) NULL);
        _exit(127);
    }
    if (update_task < 0) {
        update_task = 0;
        update_popup_state(UPDATE_ERROR, "Update failed", "Could not start the download. Try again.");
    }
}

static void update_offer_tick(lv_timer_t *timer) {
    (void) timer;
    char tag[96], dismissed[96], summary[144] = "System fixes and usability improvements.";
    if (update_task > 0) {
        update_read_progress();
        int result = 0;
        const pid_t done = waitpid(update_task, &result, WNOHANG);
        if (done == 0 || (done < 0 && errno == EINTR)) return;
        update_task = 0;
        if (status_read(update_queue_tag, tag, sizeof(tag)) && !strcmp(tag, offered_update)) {
            update_ready();
        } else {
            update_popup_state(UPDATE_ERROR, "Update failed", "Check your Wi-Fi connection and try again.");
        }
        return;
    }
    if (status_panel || msgbox_active || hold_call || home_dialogue() || progress_onscreen != -1) return;
    if (status_read(update_queue_tag, tag, sizeof(tag))) {
        if (status_read("/run/sourapple-update-ready-offered", dismissed, sizeof(dismissed)) && !strcmp(tag, dismissed)) return;
        snprintf(offered_update, sizeof(offered_update), "%s", tag);
        update_ready();
        dialogue_open(&update_dlg, &update_theme);
        return;
    }
    FILE *notice = fopen("/run/sourapple-update-available", "r");
    if (!notice) return;
    const int available = fgets(tag, sizeof(tag), notice) != NULL;
    if (available && fgets(summary, sizeof(summary), notice)) summary[strcspn(summary, "\r\n")] = '\0';
    fclose(notice);
    if (!available) return;
    tag[strcspn(tag, "\r\n")] = '\0';
    if (status_read("/run/sourapple-update-offered", dismissed, sizeof(dismissed)) && !strcmp(tag, dismissed)) return;
    update_remember("/run/sourapple-update-offered", tag);
    snprintf(offered_update, sizeof(offered_update), "%s", tag);
    const char *version = strstr(tag, "-v");
    char title[120];
    snprintf(title, sizeof(title), "SourAppleOS %s", version ? version + 1 : tag);
    update_popup_state(UPDATE_OFFER, title, summary);
    dialogue_open(&update_dlg, &update_theme);
}

static void handle_a(void) {
    if (status_panel) { quick_apply(0); return; }
    if (dialogue_active(&tour_dlg)) {
        play_sound(snd_confirm);
        answer_tour_offer(tour_dlg.selected == mux_confirm_yep);
        return;
    }

    if (msgbox_active || hold_call) return;

    if (dialogue_active(&update_dlg)) {
        if (update_phase == UPDATE_DOWNLOADING) return;
        if (update_dlg.selected == 0) {
            dialogue_dismiss(&update_dlg);
        } else if (update_phase == UPDATE_READY) {
            char tag[96];
            if (status_read(update_queue_tag, tag, sizeof(tag)) && !strcmp(tag, offered_update)) {
                dialogue_dismiss(&update_dlg);
                load_mux("reboot");
                safe_quit(0);
                mux_input_stop();
            } else {
                update_popup_state(UPDATE_ERROR, "Update unavailable", "Check for updates again.");
            }
        } else {
            update_begin();
        }
        return;
    }

    if (dialogue_active(&confirm_dlg)) {
        const mux_confirm_opt opt = (mux_confirm_opt) confirm_dlg.selected;
        dialogue_dismiss(&confirm_dlg);

        if (opt == mux_confirm_yep) {
            if (pending_power_action == 1) {
                toast_message(lang.generic.rebooting, tst_wait_f);
                load_mux("reboot");
            } else {
                toast_message(lang.generic.shutting_down, tst_wait_f);
                load_mux("shutdown");
            }

            mux_input_stop();
        }

        return;
    }

    const char *browser_action = NULL;
    if (current_item_index == tile_explore) browser_action = "mugar-explore";

    if (current_item_index == tile_info) {
        home_save_editor_focus();
        browser_action = "mugar-customize";
    }
    if (current_item_index == tile_fishy) browser_action = "mugar-sharky";
    if (current_item_index == tile_favourites) browser_action = "mugar-favourites";
    if (browser_action && file_exist("/mnt/mmc/MUOS/theme/sourapple/explorer/run.sh")
        && strcmp(passcode.code.setting, "000000") == 0) {
        play_sound(snd_confirm);
        load_mux(browser_action);
        safe_quit(0);
        mux_input_stop();
        return;
    }

    if (current_item_index == tile_balatro) {
        char path[sizeof(balatro_path)];
        memcpy(path, balatro_path, sizeof(path));
        play_sound(snd_confirm);
        if (load_content(0, path)) {
            if (!content_launch_is_integrated()) fade_out_screen();
            load_mux("launcher");
            safe_quit(0);
            mux_input_stop();
        }
        return;
    }

    if (current_item_index == tile_apps && strcmp(passcode.code.setting, "000000") == 0) {
        play_sound(snd_confirm);
        load_mux("sourapple-apps");
        safe_quit(0);
        mux_input_stop();
        return;
    }

    const char *app = NULL;
    if (current_item_index == tile_chlamydia) app = "/mnt/mmc/MUOS/application/Clamidia";
    if (current_item_index == tile_opencloud) app = "/mnt/mmc/MUOS/application/OpenCloud";
    if (current_item_index == tile_music) app = "/mnt/mmc/MUOS/application/SourApple Music";
    if (current_item_index == tile_photos) app = "/mnt/mmc/MUOS/application/Photos";
    if (current_item_index >= tile_pin0 && current_item_index < ui_count_dynamic) {
        struct home_pin *pin = &home_pins[current_item_index - tile_pin0];
        if (!strcmp(pin->kind, "app")) app = pin->path;
        if (!strcmp(pin->kind, "game") && file_exist(pin->path)) {
            play_sound(snd_confirm);
            if (load_content(0, pin->path)) {
                load_mux("launcher");
                safe_quit(0);
                mux_input_stop();
            }
            return;
        }
    }
    if (app) {
        char launcher[576];
        snprintf(launcher, sizeof(launcher), "%s/mux_launch.sh", app);
        if (file_exist(launcher)) {
            play_sound(snd_confirm);
            write_text_to_file(MUOS_APP_LOAD, "w", CHAR, app);
            load_mux("app");
            safe_quit(0);
            mux_input_stop();
        }
        return;
    }

    if (current_item_index == tile_terminal) {
        play_sound(snd_confirm);
        load_mux("terminal");
        safe_quit(0);
        mux_input_stop();
        return;
    }

    static int16_t kiosk_pass = 0;

    typedef enum {
        menu_general,
        menu_content,
        menu_reboot,
        menu_shutdown,
    } menu_action;

    typedef struct {
        const char *mux_name;
        int16_t *kiosk_flag;
        menu_action menu_action;
    } menu_entry;

    static const menu_entry entries[ui_count_dynamic] = {
        {"explore", &kiosk.launch.explore, menu_content},
        {"collection", &kiosk.launch.collection, menu_content},
        {"history", &kiosk.launch.history, menu_content},
        {"app", &kiosk.launch.application, menu_general},
        {"info", &kiosk.launch.information, menu_general},
        {"config", &kiosk.launch.configuration, menu_general},
        {"reboot", &kiosk_pass, menu_reboot},
        {"shutdown", &kiosk_pass, menu_shutdown},
    };

    if ((unsigned) current_item_index >= tile_balatro) return;
    const menu_entry *entry = &entries[current_item_index];

    if (is_ksk(*entry->kiosk_flag)) {
        kiosk_denied();
        return;
    }

    switch (entry->menu_action) {
        case menu_general:
            play_sound(snd_confirm);
            break;
        case menu_content:
            invalidate_catalogue_cache();
            play_sound(snd_confirm);
            break;
        case menu_reboot:
            if (!config.settings.advanced.trust_power) {
                pending_power_action = 1;
                show_confirm_dialog(lang.muxlaunch.confirm_reboot);
                return;
            }
            toast_message(lang.generic.rebooting, tst_wait_f);
            break;
        case menu_shutdown:
            if (!config.settings.advanced.trust_power) {
                pending_power_action = 2;
                show_confirm_dialog(lang.muxlaunch.confirm_shutdown);
                return;
            }
            toast_message(lang.generic.shutting_down, tst_wait_f);
            break;
        default:
            return;
    }

    load_mux(entry->mux_name);

    mux_input_stop();
}

static void handle_b(void) {
    if (status_panel) {
        if (quick_picker) { quick_picker_close(); return; }
        status_close();
        return;
    }
    if (dialogue_active(&tour_dlg)) return;
    if (hold_call) return;

    if (dialogue_active(&update_dlg)) {
        if (update_phase == UPDATE_DOWNLOADING) return;
        dialogue_mark_cancelled(&update_dlg);
        dialogue_dismiss(&update_dlg);
        return;
    }
    if (dialogue_active(&confirm_dlg)) {
        dialogue_mark_cancelled(&confirm_dlg);
        dialogue_dismiss(&confirm_dlg);
        return;
    }

    if (msgbox_active) {
        handle_msgbox_dismiss();
        return;
    }

    if (current_item_index != 0) list_nav_move(current_item_index, -1);
}

static void handle_x_press(void) {
    if (status_panel) {
        status_close();
        load_mux("tweakadv");
        mux_input_stop();
        return;
    }
    if (home_dialogue()) return;

    orientation_handle_skip();
}

static void handle_x(void) {
    if (status_panel || home_dialogue()) return;

    if (orientation_handle_skip()) return;

    if (msgbox_active || hold_call) return;

    if (current_item_index == 5) {
        play_sound(snd_confirm);

        load_mux("kiosk");
        mux_input_stop();
    }
}

static int arc_launch_allowed(void) {
    return current_item_index == 3 && !status_panel && !msgbox_active && !home_dialogue()
           && !hold_call;
}

static void handle_arc_press(void) {
    arc_hold_started = arc_launch_allowed() ? mux_input_tick() : 0;
    arc_hold_fired = 0;
}

static void handle_arc_hold(void) {
    if (!arc_hold_started || arc_hold_fired || !arc_launch_allowed()) return;
    if (mux_input_tick() - arc_hold_started < 1000) return;

    arc_hold_fired = 1;
    play_sound(snd_confirm);
    load_mux("arc");
    mux_input_stop();
}

static void handle_arc_release(void) {
    arc_hold_started = 0;
    arc_hold_fired = 0;
}

static void handle_help(void) {
    if (msgbox_active || progress_onscreen != -1 || hold_call || home_dialogue()) return;

    play_sound(snd_info_open);
    show_help();
}

static void home_single_press(lv_timer_t *timer __attribute__((unused))) {
    home_tap_timer = NULL;
    status_close();
    mugar_focus(tile_explore);
}

static void handle_home(void) {
    if (msgbox_active || hold_call || home_dialogue()
        || progress_onscreen != -1) return;
    if (home_tap_timer) {
        lv_timer_del(home_tap_timer);
        home_tap_timer = NULL;
        if (status_panel) status_close();
        else status_open();
        return;
    }
    home_tap_timer = lv_timer_create(home_single_press, HOME_DOUBLE_PRESS_MS, NULL);
    lv_timer_set_repeat_count(home_tap_timer, 1);
}

static int open_home_events(void) {
    char path[32], name[64];
    for (int index = 0; index < 24; index++) {
        snprintf(path, sizeof(path), "/dev/input/event%d", index);
        const int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0) continue;
        if (ioctl(fd, EVIOCGNAME(sizeof(name)), name) > 0 && strcmp(name, "muOS-Keys") == 0) return fd;
        close(fd);
    }
    return -1;
}

static void poll_home_events(lv_timer_t *timer __attribute__((unused))) {
    struct input_event event;
    while (read(home_event_fd, &event, sizeof(event)) == sizeof(event)) {
        if (event.type != EV_KEY) continue;
        if (event.code == BTN_MODE) {
            if (event.value == 1) {
                home_button_down = 1;
                home_button_combo = 0;
            } else if (event.value == 0 && home_button_down) {
                home_button_down = 0;
                if (!home_button_combo) handle_home();
            }
        } else if (home_button_down && event.value == 1) {
            home_button_combo = 1;
        }
    }
}

static void handle_home_fallback(void) {
    if (home_event_fd < 0) handle_home();
}

static int mugar_top_row(void) {
    return current_item_index < tile_info || current_item_index >= tile_balatro;
}

static const int home_tiles[] = {
    tile_explore, tile_favourites, tile_history, tile_apps, tile_search, tile_balatro, tile_terminal, tile_fishy, tile_chlamydia, tile_opencloud, tile_music, tile_photos,
#define PIN_TILE(N) tile_pin##N,
    SOUR_PINS(PIN_TILE)
#undef PIN_TILE
};
static const char *const home_cards[A_SIZE(home_tiles)] = {
    "explore", "collection", "history", "apps", "search", "balatro", "terminal", "fishy", "chlamydia", "opencloud", "music", "photos",
};
static lv_obj_t *home_strip;
static lv_obj_t *home_card_widgets[A_SIZE(home_cards)];
static lv_obj_t *home_pin_labels[A_SIZE(home_cards)];
static int home_card_focused[A_SIZE(home_cards)];
static lv_img_dsc_t home_images[A_SIZE(home_cards)][2];
static SDL_Surface *home_surfaces[A_SIZE(home_cards)][2];
static lv_obj_t *home_wallpaper;
static lv_obj_t *home_ribbon;
static lv_obj_t *home_bar_top;
static lv_obj_t *home_bar_bottom;
extern SDL_Surface *IMG_Load(const char *path);

static int home_image_load(const char *path, lv_img_dsc_t *image, SDL_Surface **surface) {
    SDL_Surface *loaded = IMG_Load(path);
    if (!loaded) return 0;
    *surface = SDL_ConvertSurfaceFormat(loaded, SDL_PIXELFORMAT_BGRA32, 0);
    SDL_FreeSurface(loaded);
    if (!*surface) return 0;
    const SDL_Surface *pixels = *surface;
    if (pixels->pitch != pixels->w * 4) return 0;
    image->header.cf = LV_IMG_CF_TRUE_COLOR_ALPHA;
    image->header.w = pixels->w;
    image->header.h = pixels->h;
    image->data_size = (uint32_t) (pixels->pitch * pixels->h);
    image->data = pixels->pixels;
    return 1;
}
static int32_t home_position;
static int home_order[A_SIZE(home_tiles)];
static int home_count;

static unsigned home_matte = 0x232323;
static int home_last_tile = tile_explore;
static unsigned home_style;
enum { HOME_STYLE_ICON_ONLY = 5 };
static const char *const home_looks[] = {"icon-only", "icon-corner", "icon-center"};
static unsigned home_font;
static unsigned home_font_size;
static char home_wall[96];
static int home_header[3][9];
static unsigned home_header_count[3];
static int home_header_custom;
static lv_obj_t *home_wifi_widgets[3];
static size_t home_wifi_count;
static lv_timer_t *home_wifi_timer;
static lv_timer_t *home_battery_timer;
static lv_obj_t *home_battery_images[12], *home_battery_labels[12];
static size_t home_battery_image_count, home_battery_label_count;

static void home_battery_refresh(lv_timer_t *timer __attribute__((unused))) {
    const long capacity = status_number("/sys/class/power_supply/axp2202-battery/capacity");
    const int charging = charging_now();
    char text[12];
    snprintf(text, sizeof(text), capacity >= 0 && capacity <= 100 ? "%ld%%" : "—", capacity);
    for (size_t i = 0; i < home_battery_image_count; ++i) battery_glyph(home_battery_images[i], charging);
    for (size_t i = 0; i < home_battery_label_count; ++i) {
        lv_obj_t *label = home_battery_labels[i];
        if (strcmp(lv_label_get_text(label), text)) lv_label_set_text(label, text);
        lv_obj_set_style_text_color(label, lv_color_hex(charging ? 0x60e49a : 0xe6eaf2), 0);
    }
}
static int home_wifi_current = -1;
static pid_t home_wifi_task;
static unsigned home_wifi_poll;
static lv_font_t *home_loaded_font;
static void *home_font_data;
static const lv_font_t *home_original_font;

static lv_obj_t *home_brand_icon;
static lv_timer_t *home_brand_timer;
static unsigned home_brand_frame;

static void home_brand_tick(lv_timer_t *timer) {
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "M:%s/wave-brand/wave-%u.png", theme_base, home_brand_frame % 8);
    lv_img_set_src(home_brand_icon, path);
    if (++home_brand_frame == 17) {
        lv_timer_del(timer);
        home_brand_timer = NULL;
    }
}

static void home_brand_start(void) {
    if (!home_brand_icon || config.visual.reduce_motion) return;
    home_brand_frame = 0;
    home_brand_timer = lv_timer_create(home_brand_tick, 105, NULL);
}

static int home_index(int tile) {
    for (int i = 0; i < home_count; ++i) {
        if (home_tiles[home_order[i]] == tile) return i;
    }
    return -1;
}

static void home_save_editor_focus(void) {
    const int index = home_index(home_last_tile);
    if (index >= 0)
        write_text_to_file(RUN_PATH "sourapple-editor-focus", "w", INT, home_order[index]);
}

static void home_header_read_slot(const int slot, char *values) {
    home_header_count[slot] = 0;
    char *save = NULL;
    for (char *value = strtok_r(values, " \t\r\n", &save); value; value = strtok_r(NULL, " \t\r\n", &save)) {
        char *end;
        const long item = strtol(value, &end, 10);
        if (end == value || *end || item < 1 || item > 8 || home_header_count[slot] >= 4) continue;
        int duplicate = 0;
        for (int region = 0; region < 3; ++region)
            for (unsigned index = 0; index < home_header_count[region]; ++index)
                if (home_header[region][index] == item) duplicate = 1;
        if (!duplicate) home_header[slot][home_header_count[slot]++] = (int) item;
    }
}

static void home_read_pins(void) {
    memset(home_pins, 0, sizeof(home_pins));
    for (size_t i = 0; i < A_SIZE(home_pins); i++) {
        char path[MAX_BUFFER_SIZE], line[640];
        snprintf(path, sizeof(path), "%s/home-slide/pins/%zu.txt", theme_base, i);
        FILE *file = fopen(path, "r");
        if (!file) continue;
        struct home_pin *pin = &home_pins[i];
        char *const values[] = {pin->kind, pin->path, pin->title};
        const size_t limits[] = {sizeof(pin->kind), sizeof(pin->path), sizeof(pin->title)};
        int valid = 1;
        for (size_t j = 0; j < A_SIZE(values); j++) {
            if (!fgets(line, sizeof(line), file)) { valid = 0; break; }
            const size_t len = strcspn(line, "\r\n");
            if (!len || len >= limits[j]) { valid = 0; break; }
            memcpy(values[j], line, len);
        }
        fclose(file);
        if (!valid || (strcmp(pin->kind, "app") && strcmp(pin->kind, "game")) || pin->path[0] != '/')
            memset(pin, 0, sizeof(*pin));
    }
}

static void home_add_layout_id(int id, int position) {
    if (home_count >= (int) A_SIZE(home_order) || home_index(home_tiles[id]) >= 0) return;
    if (position > home_count) position = home_count;
    memmove(home_order + position + 1, home_order + position, (size_t) (home_count - position) * sizeof(home_order[0]));
    home_order[position] = id;
    home_count++;
}

static void home_read_layout(void) {
    home_wall[0] = '\0';
    home_matte = 0x232323;
    home_style = home_font = home_font_size = 0;
    home_header_custom = 0;
    memset(home_header, 0, sizeof(home_header));
    memset(home_header_count, 0, sizeof(home_header_count));
    static const int defaults[] = {0, 1, 2, 3, 10, 9, 5, 6, 7, 8, 11};
    memcpy(home_order, defaults, sizeof(defaults));
    home_count = A_SIZE(defaults);
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "%s/home-slide/layout.txt", theme_base);
    FILE *layout = fopen(path, "r");
    if (!layout) return;
    int layout_version = 1;
    char line[192];
    while (fgets(line, sizeof(line), layout)) {
        if (strncmp(line, "order ", 6) == 0) {
            int order[A_SIZE(home_tiles)], count = 0;
            unsigned seen = 0;
            for (char *value = strtok(line + 6, " "); value; value = strtok(NULL, " ")) {
                char *end;
                const long n = strtol(value, &end, 10);
                if (end == value || (*end && *end != '\n') || n < 0 || n >= (long) A_SIZE(home_tiles) || n == 4
                    || (n >= HOME_FIRST_PIN && !*home_pins[n - HOME_FIRST_PIN].kind)
                    || (seen & (1U << n))) continue;
                order[count++] = (int) n;
                seen |= 1U << n;
            }
            if (count) {
                memcpy(home_order, order, (size_t) count * sizeof(order[0]));
                home_count = count;
            }
        } else if (sscanf(line, "version %d", &layout_version) == 1) {
        } else if (sscanf(line, "color %x", &home_matte) == 1) {
        } else if (sscanf(line, "style %u", &home_style) == 1) {
        } else if (sscanf(line, "font %u", &home_font) == 1) {
        } else if (sscanf(line, "font_size %u", &home_font_size) == 1) {
        } else if (strncmp(line, "header-left ", 12) == 0) {
            home_header_custom = 1;
            home_header_read_slot(0, line + 12);
        } else if (strncmp(line, "header-center ", 14) == 0) {
            home_header_custom = 1;
            home_header_read_slot(1, line + 14);
        } else if (strncmp(line, "header-right ", 13) == 0) {
            home_header_custom = 1;
            home_header_read_slot(2, line + 13);
        } else if (strncmp(line, "header ", 7) == 0) {
            int legacy[3];
            if (sscanf(line + 7, "%d %d %d", &legacy[0], &legacy[1], &legacy[2]) == 3
                && legacy[0] >= 0 && legacy[0] <= 8 && legacy[1] >= 0 && legacy[1] <= 8
                && legacy[2] >= 0 && legacy[2] <= 8) {
                home_header_custom = 1;
                for (int i = 0; i < 3; ++i)
                    if (legacy[i] > 0 && legacy[i] < 9) home_header[i][home_header_count[i]++] = legacy[i];
            }
        } else if (strncmp(line, "wall ", 5) == 0) {
            const size_t len = strcspn(line + 5, "\r\n");
            if (len < sizeof(home_wall) && !strchr(line + 5, '/') && !strncmp(line + 5, "wall-", 5)) {
                memcpy(home_wall, line + 5, len);
                home_wall[len] = '\0';
            }
        }
    }
    fclose(layout);
    if (layout_version < 2) home_add_layout_id(9, home_count);
    for (int i = 0; i < 4; i++) home_add_layout_id(i, i);
    if (layout_version < HOME_LAYOUT_VERSION) {
        home_add_layout_id(10, home_index(tile_apps) + 1);
        home_add_layout_id(11, home_count);
    }
}

static void home_wifi_refresh(lv_timer_t *timer __attribute__((unused))) {
    if (!home_wifi_count) return;
    char state[32] = "";
    char carrier[8] = "";
    int bars = 0;
    if (home_wifi_task > 0 && waitpid(home_wifi_task, NULL, WNOHANG) != 0) home_wifi_task = 0;
    status_read("/sys/class/net/wlan0/carrier", carrier, sizeof(carrier));
    status_read("/sys/class/net/wlan0/operstate", state, sizeof(state));
    if (!strcmp(carrier, "1") || (!*carrier && !strcmp(state, "up"))) {
        if (!home_wifi_task && home_wifi_poll++ % 4 == 0) {
            char script[MAX_BUFFER_SIZE];
            snprintf(script, sizeof(script), "%s/explorer/quick-status.sh", theme_base);
            home_wifi_task = fork();
            if (home_wifi_task == 0) {
                unsetenv("LD_PRELOAD");
                execl("/bin/sh", "sh", script, "signal", (char *) NULL);
                _exit(127);
            }
            if (home_wifi_task < 0) home_wifi_task = 0;
        }
        const long signal = status_number("/run/sourapple-quick/signal");
        bars = signal >= -60 && signal < -1 ? 3 : signal >= -75 && signal < -1 ? 2 : 1;
    } else {
        home_wifi_poll = 0;
    }
    if (bars == home_wifi_current) return;
    home_wifi_current = bars;
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "M:%s/quick-icons/wifi-%d.png", theme_base, bars);
    for (size_t i = 0; i < home_wifi_count; ++i) lv_img_set_src(home_wifi_widgets[i], path);
}

static lv_obj_t *home_header_widget(lv_obj_t *slot, const int icon) {
    extern lv_obj_t *ui_sta_capacity;
    extern lv_obj_t *ui_sta_bluetooth;
    lv_obj_t *widget = NULL;
    switch (icon) {
        case 1: widget = ui_lbl_datetime; break;
        case 2: {
            lv_obj_t *wifi = lv_img_create(slot);
            lv_obj_set_size(wifi, 23, 23);
            if (home_wifi_count < A_SIZE(home_wifi_widgets)) home_wifi_widgets[home_wifi_count++] = wifi;
            return wifi;
        }
        case 3: {
            widget = lv_img_create(slot);
            battery_glyph(widget, charging_now());
            if (home_battery_image_count < A_SIZE(home_battery_images))
                home_battery_images[home_battery_image_count++] = widget;
            return widget;
        }
        case 4: widget = ui_sta_bluetooth; break;
        case 5: widget = ui_lbl_title; break;
        case 6:
            widget = lv_label_create(slot);
            lv_obj_set_style_text_font(widget, lv_obj_get_style_text_font(ui_lbl_battery_percent, 0), 0);
            if (home_battery_label_count < A_SIZE(home_battery_labels))
                home_battery_labels[home_battery_label_count++] = widget;
            break;
        case 7: {
            widget = home_brand_icon = lv_img_create(slot);
            char path[MAX_BUFFER_SIZE];
            snprintf(path, sizeof(path), "M:%s/wave-brand/wave-7.png", theme_base);
            lv_img_set_src(widget, path);
            return widget;
        }
        default: break;
    }
    if (widget) {
        lv_obj_set_parent(widget, slot);
        lv_obj_set_width(widget, LV_SIZE_CONTENT);
        lv_obj_clear_flag(widget, LV_OBJ_FLAG_HIDDEN | LV_OBJ_FLAG_FLOATING);
        if (icon == 1 || icon == 5 || icon == 6) {
            lv_obj_set_style_pad_all(widget, 0, 0);
            lv_obj_set_style_text_align(widget, LV_TEXT_ALIGN_LEFT, 0);
            lv_label_set_long_mode(widget, LV_LABEL_LONG_CLIP);
        }
    }
    return widget;
}

static lv_font_t *home_font_load(const char *path, const unsigned size) {
    FILE *file = fopen(path, "rb");
    if (!file) return NULL;
    if (fseek(file, 0, SEEK_END) != 0) { fclose(file); return NULL; }
    const long length = ftell(file);
    if (length <= 0 || length > 16 * 1024 * 1024 || fseek(file, 0, SEEK_SET) != 0) { fclose(file); return NULL; }
    void *data = malloc((size_t) length);
    if (!data || fread(data, 1, (size_t) length, file) != (size_t) length) {
        free(data);
        fclose(file);
        return NULL;
    }
    fclose(file);
    lv_font_t *font = lv_tiny_ttf_create_data_ex(data, (size_t) length, (lv_coord_t) size, 2048);
    if (!font) { free(data); return NULL; }
    home_font_data = data;
    return font;
}

static void home_apply_header(void) {
    extern lv_obj_t *ui_sta_capacity;
    extern lv_obj_t *ui_sta_bluetooth;
    home_original_font = lv_obj_get_style_text_font(ui_lbl_datetime, 0);
    static const char *const font_paths[] = {
        NULL,
        "/opt/muos/share/font/internal/Noto Sans.ttf",
        "/opt/muos/share/font/internal/Departure Mono.ttf",
        "/opt/muos/share/font/internal/Micro Knight Plus.ttf",
        "/opt/muos/share/font/internal/Orbitron.ttf",
        "/opt/muos/share/font/internal/EB Garamond.ttf",
        "/opt/muos/share/font/internal/Comic Relief.ttf",
        "/opt/muos/share/font/internal/Atkinson Hyperlegible.ttf",
        "/opt/muos/share/font/internal/Inter.ttf",
        "/opt/muos/share/font/internal/Oswald.ttf",
        "/opt/muos/share/font/internal/Josefin Sans.ttf",
        "/opt/muos/share/font/internal/Raleway.ttf",
        "/opt/muos/share/font/internal/Topaz.ttf",
    };
    if (home_font < A_SIZE(font_paths) && font_paths[home_font]) {
        const unsigned size = home_font_size ? home_font_size : (unsigned) get_font_size();
        home_loaded_font = home_font_load(font_paths[home_font], size);
        if (home_loaded_font) home_original_font = lv_obj_get_style_text_font(ui_lbl_datetime, 0);
    } else if (home_font_size && home_font_size != (unsigned) get_font_size()) {
        home_loaded_font = home_font_load(font_paths[1], home_font_size);
    }
    const lv_font_t *font = home_loaded_font ? home_loaded_font : home_original_font;
    if (font) {
        lv_obj_set_style_text_font(ui_lbl_datetime, font, 0);
        lv_obj_set_style_text_font(ui_lbl_battery_percent, font, 0);
        lv_obj_set_style_text_font(ui_lbl_title, font, 0);
    }
    if (!home_header_custom) {
        const int defaults[] = {7, 1, 8};
        for (int region = 0; region < 3; ++region) {
            home_header[region][0] = defaults[region];
            home_header_count[region] = 1;
        }
        home_header_custom = 1;
    }
    lv_obj_add_flag(ui_con_glyphs, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(ui_lbl_datetime, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(ui_lbl_title, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(ui_lbl_battery_percent, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(ui_sta_capacity, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(ui_sta_bluetooth, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(ui_sta_network, LV_OBJ_FLAG_HIDDEN);
    const lv_align_t anchors[] = {LV_ALIGN_LEFT_MID, LV_ALIGN_CENTER, LV_ALIGN_RIGHT_MID};
    const int margin[] = {14, 0, -14};
    for (int region = 0; region < 3; ++region) {
        lv_obj_t *slot = lv_obj_create(ui_pnl_header);
        lv_obj_remove_style_all(slot);
        lv_obj_clear_flag(slot, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
        lv_obj_add_flag(slot, LV_OBJ_FLAG_FLOATING);
        lv_obj_set_size(slot, 183, theme.header.height);
        lv_obj_set_flex_flow(slot, LV_FLEX_FLOW_ROW);
        lv_obj_set_flex_align(slot, region == 0 ? LV_FLEX_ALIGN_START : region == 1 ? LV_FLEX_ALIGN_CENTER : LV_FLEX_ALIGN_END,
                              LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
        lv_obj_set_style_pad_column(slot, 4, 0);
        lv_obj_align(slot, anchors[region], margin[region], 0);
        for (unsigned i = 0; i < home_header_count[region]; ++i) {
            const int icon = home_header[region][i];
            if (icon == 8) {
                home_header_widget(slot, 3);
                home_header_widget(slot, 6);
            } else {
                home_header_widget(slot, icon);
            }
        }
    }
    home_wifi_current = -1;
    if (home_wifi_count) {
        home_wifi_refresh(NULL);
        home_wifi_timer = lv_timer_create(home_wifi_refresh, 1000, NULL);
    }
    if (home_battery_image_count || home_battery_label_count) {
        home_battery_refresh(NULL);
        home_battery_timer = lv_timer_create(home_battery_refresh, 350, NULL);
    }
}


static int home_prepare_card(int index, int selected) {
    lv_img_dsc_t *image = &home_images[index][selected];
    if (image->data) return 1;
    const char *suffix = selected ? (home_style == 1 || home_style == 4 ? "-compact" : "")
                                  : (home_style == 2 || home_style == 4 ? "-bright" : "-side");
    char path[MAX_BUFFER_SIZE];
    const int tile = home_order[index];
    const char *name = tile < HOME_FIRST_PIN ? home_cards[tile] :
        (!strcmp(home_pins[tile - HOME_FIRST_PIN].kind, "game") ? "pin-game" :
        (!strcmp(home_pins[tile - HOME_FIRST_PIN].title, "YouTube") ? "pin-youtube" : "pin-app"));
    if (home_style >= HOME_STYLE_ICON_ONLY && home_style - HOME_STYLE_ICON_ONLY < A_SIZE(home_looks)) {
        snprintf(path, sizeof(path), "%s/home-slide/looks/%s/%s%s.png", theme_base,
                 home_looks[home_style - HOME_STYLE_ICON_ONLY], name, suffix);
        if (home_image_load(path, image, &home_surfaces[index][selected])) return 1;
    }
    snprintf(path, sizeof(path), "%s/home-slide/%s%s.png", theme_base, name, suffix);
    return home_image_load(path, image, &home_surfaces[index][selected]);
}

static void home_slide_frame(void *strip, int32_t position) {
    (void) strip;
    home_position = position;
    for (int i = 0; i < home_count; ++i) {
        const int32_t offset = i * 1000 - position;
        const int focused = i == (position + 500) / 1000;
        if (!home_card_widgets[i]) continue;
        if (abs(i - (position + 500) / 1000) > (home_style == 3 ? 0 : 2)) {
            lv_obj_add_flag(home_card_widgets[i], LV_OBJ_FLAG_HIDDEN);
            continue;
        }
        lv_obj_clear_flag(home_card_widgets[i], LV_OBJ_FLAG_HIDDEN);
        lv_obj_t *card = home_card_widgets[i];
        if (!home_prepare_card(i, focused)) continue;
        const lv_img_dsc_t *image = &home_images[i][focused];
        const int width = image->header.w, height = image->header.h;
        if (home_card_focused[i] != focused) {
            lv_img_set_src(card, image);
            home_card_focused[i] = focused;
            if (focused) lv_obj_move_foreground(card);
        }
        lv_obj_set_x(card, 320 - width / 2 + offset * (home_style == 1 || home_style == 4 ? 177 : home_style == 3 ? 250 : 206) / 1000);
        lv_obj_set_y(card, 170 - height / 2);
        lv_obj_t *title = home_pin_labels[i];
        if (title) {
            const int inset = width * 12 / 100;
            lv_obj_set_width(title, width - inset * 2);
            lv_obj_set_pos(title, inset, height * (home_style >= HOME_STYLE_ICON_ONLY ? 73 : 76) / 100);
        }
    }
}

static void home_slide(int from, int to) {
    if (!home_strip) {
        home_strip = lv_obj_create(ui_pnl_wall);
        lv_obj_remove_style_all(home_strip);
        lv_obj_clear_flag(home_strip, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_size(home_strip, 640, 344);
        lv_obj_set_pos(home_strip, 0, 53);
        lv_obj_set_style_bg_color(home_strip, lv_color_hex(home_matte), 0);
        lv_obj_set_style_bg_opa(home_strip, LV_OPA_COVER, 0);
        lv_obj_add_flag(home_strip, LV_OBJ_FLAG_HIDDEN);
        if (home_wallpaper) lv_obj_set_style_bg_opa(home_strip, LV_OPA_TRANSP, 0);
        for (int i = 0; i < home_count; ++i) {
            lv_obj_t *card = home_card_widgets[i] = lv_img_create(home_strip);
            home_card_focused[i] = -1;
            home_pin_labels[i] = NULL;
            if (home_style != HOME_STYLE_ICON_ONLY && home_order[i] >= HOME_FIRST_PIN &&
                !(strcmp(home_pins[home_order[i] - HOME_FIRST_PIN].kind, "app") == 0 &&
                  strcmp(home_pins[home_order[i] - HOME_FIRST_PIN].title, "YouTube") == 0)) {
                lv_obj_t *title = home_pin_labels[i] = lv_label_create(card);
                lv_obj_set_style_text_color(title, lv_color_hex(home_style >= HOME_STYLE_ICON_ONLY ? 0xe6eaf2 : 0x191a20), 0);
                if (home_style >= HOME_STYLE_ICON_ONLY) lv_obj_set_style_text_align(title, LV_TEXT_ALIGN_CENTER, 0);
                lv_label_set_text(title, home_pins[home_order[i] - HOME_FIRST_PIN].title);
                lv_label_set_long_mode(title, LV_LABEL_LONG_DOT);
            }
            lv_obj_clear_flag(card, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
        }
    }

    const int32_t start = lv_obj_has_flag(home_strip, LV_OBJ_FLAG_HIDDEN) ? from * 1000 : home_position;
    lv_anim_del(home_strip, home_slide_frame);
    lv_obj_clear_flag(home_strip, LV_OBJ_FLAG_HIDDEN);
    if (start == to * 1000) {
        home_slide_frame(home_strip, start);
        return;
    }
    lv_anim_t slide;
    lv_anim_init(&slide);
    lv_anim_set_var(&slide, home_strip);
    lv_anim_set_values(&slide, start, to * 1000);
    lv_anim_set_time(&slide, 230);
    lv_anim_set_exec_cb(&slide, home_slide_frame);
    lv_anim_set_path_cb(&slide, lv_anim_path_ease_out);
    lv_anim_start(&slide);
}

static void home_wave_move(void *ribbon, int32_t offset) {
    lv_obj_set_x(ribbon, offset);
}

static void home_wave_set(void) {
    if (strncmp(home_wall, "wall-Live-", 10) != 0) return;
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "M:%s/home-slide/live/%s", theme_base, home_wall + 10);
    home_ribbon = lv_img_create(ui_pnl_wall);
    lv_img_set_src(home_ribbon, path);
    lv_obj_set_pos(home_ribbon, -64, 160);
    if (config.visual.reduce_motion) return;
    lv_anim_t pan;
    lv_anim_init(&pan);
    lv_anim_set_var(&pan, home_ribbon);
    lv_anim_set_values(&pan, -112, -12);
    lv_anim_set_exec_cb(&pan, home_wave_move);
    lv_anim_set_time(&pan, 6800);
    lv_anim_set_playback_time(&pan, 6800);
    lv_anim_set_repeat_count(&pan, LV_ANIM_REPEAT_INFINITE);
    lv_anim_set_path_cb(&pan, lv_anim_path_ease_in_out);
    lv_anim_start(&pan);
}

static uint32_t mix_color(uint32_t a, uint32_t b, unsigned weight) {
    uint32_t result = 0;
    for (unsigned shift = 0; shift <= 16; shift += 8) {
        const unsigned first = (a >> shift) & 255, second = (b >> shift) & 255;
        result |= ((first * (100 - weight) + second * weight) / 100) << shift;
    }
    return result;
}

static uint32_t wallpaper_color(void) {
    const uint32_t fallback = home_matte;
    if (!home_wall[0]) return fallback;
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "%s/home-slide/wallpapers/%s", theme_base, home_wall);
    SDL_Surface *image = IMG_Load(path);
    if (!image) return fallback;
    SDL_Surface *rgba = SDL_ConvertSurfaceFormat(image, SDL_PIXELFORMAT_RGBA32, 0);
    SDL_FreeSurface(image);
    if (!rgba) return fallback;
    unsigned bins[512] = {0};
    if (SDL_LockSurface(rgba) != 0) { SDL_FreeSurface(rgba); return fallback; }
    for (int y = 0; y < rgba->h; y += 12) {
        const uint8_t *row = (const uint8_t *) rgba->pixels + y * rgba->pitch;
        for (int x = 0; x < rgba->w; x += 12) {
            const uint8_t *p = row + x * 4;
            if (p[3] < 128) continue;
            const unsigned key = ((p[0] >> 5) << 6) | ((p[1] >> 5) << 3) | (p[2] >> 5);
            bins[key]++;
        }
    }
    SDL_UnlockSurface(rgba);
    SDL_FreeSurface(rgba);
    unsigned winner = 0;
    for (unsigned i = 1; i < A_SIZE(bins); ++i) if (bins[i] > bins[winner]) winner = i;
    if (!bins[winner]) return fallback;
    return ((((winner >> 6) & 7) * 32 + 16) << 16) | ((((winner >> 3) & 7) * 32 + 16) << 8) | ((winner & 7) * 32 + 16);
}

static void update_wallpaper_palette(void) {
    const uint32_t main = wallpaper_color();
    update_theme = theme;
    update_theme.dialogue.background = mix_color(0x151922, main, 24);
    update_theme.dialogue.border = mix_color(0x404856, main, 45);
    update_theme.dialogue.content = mix_color(0xEDF0F8, main, 15);
    update_theme.dialogue.selection = mix_color(0xCDD8EB, main, 42);
    update_theme.dialogue.selection_alpha = LV_OPA_COVER;
    update_theme.dialogue.option = 0x11151C;
    update_accent = update_theme.dialogue.selection;
    update_track = mix_color(update_theme.dialogue.background, update_accent, 24);
    update_dlg.theme = &update_theme;
    lv_obj_set_style_bg_color(update_dlg.panel, lv_color_hex(update_theme.dialogue.background), 0);
    lv_obj_set_style_border_color(update_dlg.panel, lv_color_hex(update_theme.dialogue.border), 0);
    lv_obj_set_style_text_color(update_dlg.description_label, lv_color_hex(update_theme.dialogue.content), 0);
    update_fill_progress(0);
}

static void home_wallpaper_set(void) {
    char path[MAX_BUFFER_SIZE];
    if (home_wall[0]) {
        snprintf(path, sizeof(path), "M:%s/home-slide/wallpapers/%s", theme_base, home_wall);
        home_wallpaper = lv_img_create(ui_pnl_wall);
        lv_img_set_src(home_wallpaper, path);
    } else {
        home_wallpaper = lv_obj_create(ui_pnl_wall);
        lv_obj_remove_style_all(home_wallpaper);
        lv_obj_clear_flag(home_wallpaper, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_size(home_wallpaper, 640, 480);
        lv_obj_set_style_bg_color(home_wallpaper, lv_color_hex(home_matte), 0);
        lv_obj_set_style_bg_opa(home_wallpaper, LV_OPA_COVER, 0);
    }
    lv_obj_align(home_wallpaper, LV_ALIGN_CENTER, 0, 0);
    home_wave_set();
    if (!home_header_custom) {
        home_bar_top = lv_img_create(ui_pnl_wall);
        snprintf(path, sizeof(path), "M:%s/home-slide/chrome/top.png", theme_base);
        lv_img_set_src(home_bar_top, path);
        lv_obj_set_pos(home_bar_top, 0, 0);
    }
    home_bar_bottom = lv_img_create(ui_pnl_wall);
    lv_obj_set_pos(home_bar_bottom, 0, 397);
}

static void home_wallpaper_footer(void) {
    if (!home_bar_bottom) return;
    static const char *const variants[] = {"info", "config", "reboot", "shutdown"};
    const char *name = mugar_top_row() ? "top" : variants[current_item_index - tile_info];
    char path[MAX_BUFFER_SIZE];
    snprintf(path, sizeof(path), "M:%s/home-slide/chrome/%s-footer.png", theme_base, name);
    lv_img_set_src(home_bar_bottom, path);
}

static void mugar_focus(const int target) {
    const int next = target == tile_explore && home_count && home_index(tile_explore) < 0
                     ? home_tiles[home_order[0]] : target;
    const int delta = next - current_item_index;
    if (delta > 0) list_nav_next(delta);
    if (delta < 0) list_nav_prev(-delta);
    const int index = home_index(current_item_index);
    if (index >= 0) {
        home_last_tile = current_item_index;
        home_slide(index, index);
    }
    home_wallpaper_footer();
}

static void mugar_horizontal(const int direction) {
    if (mugar_top_row()) {
        for (int i = 0; i < home_count; ++i) {
            if (home_tiles[home_order[i]] != current_item_index) continue;
            const int next = i + direction;
            if (next >= 0 && next < home_count) {
                const int delta = home_tiles[home_order[next]] - current_item_index;
                if (delta > 0) list_nav_next(delta);
                if (delta < 0) list_nav_prev(-delta);
                home_last_tile = current_item_index;
                home_slide(i, next);
            }
            return;
        }
    } else {
        const int next = current_item_index + direction;
        if (next >= tile_info && next <= tile_shutdown) mugar_focus(next);
    }
}

static void handle_up(void) {
    if (status_panel) { quick_select(-1); return; }
    if (msgbox_active) return;
    if (home_dialogue()) {
        dialogue_handle_dpad(home_dialogue(), home_dialogue_theme(), -1, !dialogue_active(&update_dlg) || update_phase != UPDATE_DOWNLOADING);
        return;
    }
    if (!mugar_top_row()) {
        set_nav_input_dir(nav_dir_up);
        const int target = home_last_tile;
        mugar_focus(home_index(target) >= 0 ? target : home_tiles[home_order[0]]);
    }
}

static void handle_down(void) {
    if (status_panel) { quick_select(1); return; }
    if (msgbox_active) return;
    if (home_dialogue()) {
        dialogue_handle_dpad(home_dialogue(), home_dialogue_theme(), +1, !dialogue_active(&update_dlg) || update_phase != UPDATE_DOWNLOADING);
        return;
    }
    if (mugar_top_row()) {
        set_nav_input_dir(nav_dir_down);
        mugar_focus(tile_info);
    }
}

static void handle_left(void) {
    if (status_panel) { quick_apply(-1); return; }
    if (msgbox_active) return;
    if (home_dialogue()) {
        dialogue_handle_dpad(home_dialogue(), home_dialogue_theme(), -1, dialogue_active(&update_dlg) && update_phase != UPDATE_DOWNLOADING);
        return;
    }
    set_nav_input_dir(nav_dir_left);
    mugar_horizontal(-1);
}

static void handle_right(void) {
    if (status_panel) { quick_apply(1); return; }
    if (msgbox_active) return;
    if (home_dialogue()) {
        dialogue_handle_dpad(home_dialogue(), home_dialogue_theme(), +1, dialogue_active(&update_dlg) && update_phase != UPDATE_DOWNLOADING);
        return;
    }
    set_nav_input_dir(nav_dir_right);
    mugar_horizontal(+1);
}

static void quick_shoulder(int direction) {
    if (!status_panel) {
        if (direction < 0) handle_left();
        else handle_right();
        return;
    }
    quick_picker_close();
    vpn_visible = !vpn_visible;
    if (vpn_visible) {
        lv_obj_add_flag(quick_page, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(vpn_page, LV_OBJ_FLAG_HIDDEN);
        lv_label_set_text(quick_hint, "L/R Tabs     A Select     B Back");
        vpn_run("quick-status");
        vpn_refresh();
    } else {
        lv_obj_add_flag(vpn_page, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(quick_page, LV_OBJ_FLAG_HIDDEN);
        quick_select(0);
    }
    for (int index = 0; index < 2; ++index)
        lv_obj_set_style_bg_opa(quick_tabs[index], index == vpn_visible ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
}

static void quick_prev(void) { quick_shoulder(-1); }
static void quick_next(void) { quick_shoulder(1); }

static void init_elements(void) {
    header_and_footer_setup();

    setup_nav(
        (struct nav_bar[]) {{ui_lbl_nav_a_glyph, "", 0}, {ui_lbl_nav_a, lang.generic.select, 0}, {NULL, NULL, 0}}
    );

#define LAUNCH(NAME, UDATA) lv_obj_set_user_data(ui_lbl_##NAME##_launch, UDATA);
    LAUNCH_ELEMENTS
#undef LAUNCH

    lv_obj_set_user_data(ui_lbl_balatro_launch, "balatro");
    lv_obj_set_user_data(ui_lbl_terminal_launch, "terminal");
    lv_obj_set_user_data(ui_lbl_search_launch, "search");
    lv_obj_set_user_data(ui_lbl_fishy_launch, "fishy");
    lv_obj_set_user_data(ui_lbl_chlamydia_launch, "chlamydia");
    lv_obj_set_user_data(ui_lbl_opencloud_launch, "opencloud");
    lv_obj_set_user_data(ui_lbl_music_launch, "music");
    lv_obj_set_user_data(ui_lbl_photos_launch, "photos");
#define PIN_USER_DATA(N) lv_obj_set_user_data(ui_lbl_pin##N##_launch, "pin" #N);
    SOUR_PINS(PIN_USER_DATA)
#undef PIN_USER_DATA

    overlay_display();
}

int sourapple_netprofile_main(void);

int muxnetprofile_main(void) {
    if (!strcmp(config.theme.active, "sourapple") && !kiosk.enable && !file_exist(RUN_PATH "safe_mode")) {
        return sourapple_netprofile_main();
    }
    int (*original)(void) = (int (*)(void)) dlsym(RTLD_NEXT, "muxnetprofile_main");
    return original();
}

int sourapple_config_main(void);

int muxconfig_main(void) {
    if (!strcmp(config.theme.active, "sourapple") && !kiosk.enable && !file_exist(RUN_PATH "safe_mode")) {
        return sourapple_config_main();
    }
    int (*original)(void) = (int (*)(void)) dlsym(RTLD_NEXT, "muxconfig_main");
    return original();
}

void init_ui_common_screen(const struct theme_config *style, const struct mux_device *board,
                           const struct mux_lang *language, const char *title) {
    void (*original)(const struct theme_config *, const struct mux_device *, const struct mux_lang *, const char *) =
        dlsym(RTLD_NEXT, "init_ui_common_screen");
    original(style, board, language, title);
    if (strcmp(config.theme.active, "sourapple") == 0) {
        if (ui_pnl_progress_volume)
            lv_obj_set_style_opa_layered(ui_pnl_progress_volume, LV_OPA_TRANSP, LV_PART_MAIN);

        // Settings schemes have their own title even when the Home widgets hide it.
        if (ui_lbl_title && style->header.text_alpha == 255 && style->misc.content.width == 600
            && style->list_default.radius == 10) {
            lv_obj_clear_flag(ui_lbl_title, LV_OBJ_FLAG_HIDDEN);
        }
    }
}

int muxlaunch_main(void) {
    /* The executable has already loaded the launcher. External muOS helpers
       lack its exported symbols and must not inherit the preload. */
    unsetenv("LD_PRELOAD");
    if (strcmp(config.theme.active, "sourapple") != 0 || kiosk.enable || config.boot.factory_reset
        || strcmp(passcode.code.launch, "000000") != 0 || file_exist(RUN_PATH "safe_mode")) {
        int (*original)(void) = (int (*)(void)) dlsym(RTLD_NEXT, "muxlaunch_main");
        return original();
    }
    init_module(__func__);
    init_theme(1, 1);
    set_nav_volume(config.settings.general.soundvol * MIX_MAX_VOLUME / 100);

    init_ui_common_screen(&theme, &device, &lang, lang.muxlaunch.title);
    init_muxlaunch(ui_pnl_content);
    CREATE_STATIC_ITEM(launch, balatro);
    CREATE_STATIC_ITEM(launch, terminal);
    CREATE_STATIC_ITEM(launch, search);
    CREATE_STATIC_ITEM(launch, fishy);
    CREATE_STATIC_ITEM(launch, chlamydia);
    CREATE_STATIC_ITEM(launch, opencloud);
    CREATE_STATIC_ITEM(launch, music);
    CREATE_STATIC_ITEM(launch, photos);
#define PIN_CREATE(N) CREATE_STATIC_ITEM(launch, pin##N);
    SOUR_PINS(PIN_CREATE)
#undef PIN_CREATE
    home_read_pins();
    init_elements();

    lv_obj_set_user_data(ui_screen, mux_module);
    lv_label_set_text(ui_lbl_datetime, get_datetime());

    init_fonts();
    init_navigation_group();

    if (file_exist(CONTENT_SWITCH_FAILED)) {
        remove(CONTENT_SWITCH_FAILED);
        toast_message(lang.muxmedia.playback_failed, tst_wait_m);
    }

    dialogue_init_confirm(
        &confirm_dlg, &theme, ui_screen, lang.muxlaunch.confirm_reboot, NULL, lang.generic.confirm, lang.generic.cancel,
        lang.generic.select, lang.generic.cancel
    );

    dialogue_init_confirm(
        &tour_dlg, &theme, ui_screen, lang.generic.tour_offer, lang.generic.tour_offer_desc, lang.generic.yes,
        lang.generic.no, lang.generic.select, NULL
    );

    tour_dlg.safe_default = mux_confirm_yep;

    const char *update_options[] = {"Later", "Update now"};
    dialogue_init_choice(&update_dlg, &theme, ui_screen, "System update available", "A new SourAppleOS release is available.",
                         update_options, 2, lang.generic.select, "Later");
    update_dlg.safe_default = 0;
    update_dlg.cancel_index = 0;
    lv_obj_set_style_max_width(update_dlg.panel, 330, 0);
    lv_obj_set_width(update_dlg.panel, 330);
    lv_obj_set_style_radius(update_dlg.panel, 24, 0);
    lv_obj_set_style_bg_color(update_dlg.panel, lv_color_hex(0x191C25), 0);
    lv_obj_set_style_bg_opa(update_dlg.panel, LV_OPA_COVER, 0);
    lv_obj_set_style_border_color(update_dlg.panel, lv_color_hex(0x3A4357), 0);
    lv_obj_set_style_border_opa(update_dlg.panel, LV_OPA_COVER, 0);
    lv_obj_set_style_pad_hor(update_dlg.panel, 16, 0);
    lv_obj_set_style_pad_ver(update_dlg.panel, 8, 0);
    lv_obj_set_style_border_width(update_dlg.title_label, 0, 0);
    lv_obj_set_style_pad_bottom(update_dlg.title_label, 8, 0);
    lv_obj_set_style_text_color(update_dlg.title_label, lv_color_hex(0xECEFF6), 0);
    lv_obj_set_style_text_color(update_dlg.description_label, lv_color_hex(0xB7C1D6), 0);
    /* The native controller buttons already convey the available actions. */
    lv_obj_add_flag(lv_obj_get_child(update_dlg.panel, -1), LV_OBJ_FLAG_HIDDEN);
    update_progress_row = lv_obj_create(update_dlg.panel);
    lv_obj_remove_style_all(update_progress_row);
    lv_obj_set_size(update_progress_row, LV_PCT(100), 12);
    lv_obj_clear_flag(update_progress_row, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_flex_flow(update_progress_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(update_progress_row, LV_FLEX_ALIGN_SPACE_EVENLY, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_move_to_index(update_progress_row, (int32_t) lv_obj_get_index(update_dlg.option_row));
    for (int i = 0; i < UPDATE_SEGMENTS; ++i) {
        update_segments[i] = lv_obj_create(update_progress_row);
        lv_obj_remove_style_all(update_segments[i]);
        lv_obj_set_size(update_segments[i], 19, 7);
        lv_obj_set_style_radius(update_segments[i], 3, 0);
        lv_obj_set_style_bg_opa(update_segments[i], LV_OPA_COVER, 0);
    }
    lv_obj_add_flag(update_progress_row, LV_OBJ_FLAG_HIDDEN);
    for (int i = 0; i < 2; ++i) {
        lv_obj_set_width(update_dlg.options[i], 132);
        lv_obj_set_style_radius(update_dlg.options[i], 13, 0);
        lv_obj_set_style_pad_ver(update_dlg.options[i], 9, 0);
    }

    adjust_wallpaper_element(ui_group, 0, wall_general);
    home_read_layout();
    update_wallpaper_palette();
    home_apply_header();
    home_wallpaper_set();
    home_wallpaper_footer();
    home_brand_start();
    char editor_focus[24];
    if (status_read(RUN_PATH "sourapple-editor-focus", editor_focus, sizeof(editor_focus))) {
        unlink(RUN_PATH "sourapple-editor-focus");
        char *end;
        const long tile = strtol(editor_focus, &end, 10);
        if (end != editor_focus && !*end && tile >= 0 && tile < (long) A_SIZE(home_tiles)
            && home_index(home_tiles[tile]) >= 0) {
            mugar_focus(home_tiles[tile]);
        }
    }
    int index = home_index(current_item_index);
    if (index < 0 && mugar_top_row()) mugar_focus(home_tiles[home_order[0]]);
    else {
        if (index < 0) index = 0;
        home_last_tile = home_tiles[home_order[index]];
        home_slide(index, index);
    }

    init_timer(ui_gen_refresh_task, NULL);

    if (file_exist(MUOS_SYS_LOAD)) remove(MUOS_SYS_LOAD);

    mux_input_options input_opts = {
        .swap_axis = 0,
        .press_handler =
            {
                [mux_input_x] = handle_x_press,
                [mux_input_a] = handle_a,
                [mux_input_b] = handle_b,
                [mux_input_y] = handle_help,
                [mux_input_dpad_up] = handle_up,
                [mux_input_dpad_down] = handle_down,
                [mux_input_dpad_left] = handle_left,
                [mux_input_dpad_right] = handle_right,
                [mux_input_l1] = quick_prev,
                [mux_input_r1] = quick_next,
            },
        .release_handler = {[mux_input_menu] = handle_home_fallback},
        .hold_handler = {
            [mux_input_x] = handle_x,
            [mux_input_b] = handle_b,
            [mux_input_dpad_up] = handle_up,
            [mux_input_dpad_down] = handle_down,
            [mux_input_l1] = quick_prev,
            [mux_input_r1] = quick_next,
            [mux_input_dpad_left] = handle_left,
            [mux_input_dpad_right] = handle_right,
        }
    };

    init_input(&input_opts, 1);

    append_combo(
        &input_opts, (mux_input_combo) {
                         .type_mask = BIT(mux_input_start) | BIT(mux_input_x),
                         .press_handler = handle_arc_press,
                         .hold_handler = handle_arc_hold,
                         .release_handler = handle_arc_release,
                     }
    );

    if (orientation_pending())
        show_tour_offer();
    else
        orientation_introduce(mux_module, lang.muxlaunch.title, lang.muxlaunch.overview);

    home_button_down = 0;
    home_button_combo = 0;
    home_event_fd = open_home_events();
    lv_timer_t *home_input_timer = home_event_fd >= 0 ? lv_timer_create(poll_home_events, 20, NULL) : NULL;
    lv_timer_t *update_offer_timer = lv_timer_create(update_offer_tick, 650, NULL);
    mux_input_task(&input_opts);

    lv_timer_del(update_offer_timer);
    if (home_input_timer) lv_timer_del(home_input_timer);
    if (home_event_fd >= 0) {
        close(home_event_fd);
        home_event_fd = -1;
    }
    status_close();
    if (home_tap_timer) {
        lv_timer_del(home_tap_timer);
        home_tap_timer = NULL;
    }

    if (home_strip) {
        lv_obj_del(home_strip);
        home_strip = NULL;
    }
    for (size_t i = 0; i < A_SIZE(home_cards); ++i) {
        for (size_t j = 0; j < 2; ++j) {
            if (home_surfaces[i][j]) lv_img_cache_invalidate_src(&home_images[i][j]);
            SDL_FreeSurface(home_surfaces[i][j]);
            home_surfaces[i][j] = NULL;
            memset(&home_images[i][j], 0, sizeof(home_images[i][j]));
        }
    }
    if (home_brand_timer) {
        lv_timer_del(home_brand_timer);
        home_brand_timer = NULL;
    }
    if (home_wifi_timer) {
        lv_timer_del(home_wifi_timer);
        home_wifi_timer = NULL;
    }
    home_wifi_count = 0;
    if (home_battery_timer) {
        lv_timer_del(home_battery_timer);
        home_battery_timer = NULL;
    }
    home_battery_image_count = home_battery_label_count = 0;
    if (home_loaded_font) {
        lv_obj_set_style_text_font(ui_lbl_datetime, home_original_font, 0);
        lv_obj_set_style_text_font(ui_lbl_battery_percent, home_original_font, 0);
        lv_obj_set_style_text_font(ui_lbl_title, home_original_font, 0);
        lv_tiny_ttf_destroy(home_loaded_font);
        home_loaded_font = NULL;
        free(home_font_data);
        home_font_data = NULL;
    }
    home_brand_icon = NULL;
    if (home_ribbon) lv_anim_del(home_ribbon, home_wave_move);
    home_wallpaper = home_ribbon = home_bar_top = home_bar_bottom = NULL;
    if (item_count > 0) free_items(&items, &item_count);

    return 0;
}
