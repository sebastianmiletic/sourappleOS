"""Add detnsw authentication to the pinned native muOS Wi-Fi profile."""
from pathlib import Path
import sys

original = Path(sys.argv[1]).read_text()


def replace(old, new):
    global original
    if original.count(old) != 1:
        raise RuntimeError(f"Native network profile changed near {old!r}")
    original = original.replace(old, new, 1)


replace("#include <sys/wait.h>", """#include <sys/wait.h>
#include <fcntl.h>

static pid_t sour_detnsw_pid;
static int sour_detnsw_username_edited;
static int sour_detnsw_password_edited;
static int sour_detnsw(void);""")

replace("int handle_navigate(void) {", "static int handle_navigate(void) {")
replace("int muxnetprofile_main(void) {", """int sourapple_netprofile_main(void) {
    unsetenv("LD_PRELOAD");""")
replace("        char *eol = strchr(p,", "        const char *eol = strchr(p,")
replace("    init_module(__func__);", '    init_module("muxnetprofile_main");')

replace("static void handle_profile_save(void) {", r'''static int sour_detnsw(void) {
    return !wired_mode && !strcasecmp(lv_label_get_text(ui_val_identifier_network), "detnsw");
}

static int sour_detnsw_saved(void) {
    return file_exist("/mnt/mmc/MUOS/network/detnsw.ini") &&
           file_exist("/opt/muos/config/network/detnsw.eap");
}

static void sour_detnsw_show_saved(void) {
    const char *label = sour_detnsw_saved() ? "Saved" : "";
    sour_detnsw_username_edited = sour_detnsw_password_edited = 0;
    explicit_bzero(pending_password, sizeof(pending_password));
    lv_label_set_text(ui_val_profile_name_network, label);
    lv_label_set_text(ui_val_password_network, label);
}

static void sour_detnsw_connect(void) {
    const char *username = lv_label_get_text(ui_val_profile_name_network);
    const int reuse = !sour_detnsw_username_edited && !sour_detnsw_password_edited && sour_detnsw_saved();
    if (!reuse && (!sour_detnsw_username_edited || !sour_detnsw_password_edited ||
                   !*username || !*pending_password)) {
        toast_message("Enter both your username and password", tst_wait_s);
        return;
    }
    if (active_profile_blocks_connect()) {
        toast_message(lang.muxnetprofile.connect_deny, tst_wait_s);
        return;
    }
    int credentials[2];
    if (pipe2(credentials, O_CLOEXEC) < 0) {
        toast_message(lang.generic.save_fail, tst_wait_s);
        return;
    }
    sour_detnsw_pid = fork();
    if (sour_detnsw_pid == 0) {
        close(credentials[1]);
        if (dup2(credentials[0], STDIN_FILENO) < 0) _exit(127);
        close(credentials[0]);
        unsetenv("LD_PRELOAD");
        const char *script = "/mnt/mmc/MUOS/theme/sourapple/explorer/detnsw.py";
        if (reuse)
            execl("/usr/bin/python3", "python3", script, "--connect-saved", (char *) NULL);
        else
            execl("/usr/bin/python3", "python3", script, (char *) NULL);
        _exit(127);
    }
    close(credentials[0]);
    if (sour_detnsw_pid < 0) {
        close(credentials[1]);
        toast_message(lang.generic.save_fail, tst_wait_s);
        return;
    }
    if (!reuse) dprintf(credentials[1], "%s\n%s\n", username, pending_password);
    close(credentials[1]);
    explicit_bzero(pending_password, sizeof(pending_password));
    lv_label_set_text(ui_val_password_network, "");
    ui_network_locked = 1;
    set_connect_value(lang.muxnetprofile.connect_try);
}

static void handle_profile_save(void) {
    if (sour_detnsw()) {
        sour_detnsw_connect();
        return;
    }''')

replace("""static void handle_osk_dispatch(const struct _lv_obj_t *e_focused) {
    if (wired_mode || !lv_obj_has_flag(ui_lbl_nav_x, LV_OBJ_FLAG_HIDDEN)) {""", """static void handle_osk_dispatch(const struct _lv_obj_t *e_focused) {
    const int enterprise_field = sour_detnsw() && !viewing_active_profile
                                 && (e_focused == ui_lbl_profile_name_network || e_focused == ui_lbl_password_network);
    if (enterprise_field || wired_mode || !lv_obj_has_flag(ui_lbl_nav_x, LV_OBJ_FLAG_HIDDEN)) {""")
replace("        if (!new_profile || !*new_profile) new_profile = lv_label_get_text(ui_val_identifier_network);",
        """        if ((!new_profile || !*new_profile) &&
            strcasecmp(lv_label_get_text(ui_val_identifier_network), "detnsw"))
            new_profile = lv_label_get_text(ui_val_identifier_network);""")
replace("        lv_label_set_text(ui_val_profile_name_network, new_profile);",
        """        if (sour_detnsw()) sour_detnsw_username_edited = 1;
        lv_label_set_text(ui_val_profile_name_network, new_profile ? new_profile : "");""")
replace('        snprintf(pending_password, sizeof(pending_password), "%s", typed ? typed : "");',
        '''        if (sour_detnsw()) sour_detnsw_password_edited = 1;
        snprintf(pending_password, sizeof(pending_password), "%s", typed ? typed : "");''')
replace('            e_focused == ui_lbl_password_network ? "" : lv_label_get_text(lv_group_get_focused(ui_group_value))',
        '''            e_focused == ui_lbl_password_network ||
            (sour_detnsw() && e_focused == ui_lbl_profile_name_network && !sour_detnsw_username_edited)
                ? "" : lv_label_get_text(lv_group_get_focused(ui_group_value))''')
replace("static void handle_back(void) {\n    if (fields_modified && !network_saved) {",
        "static void handle_back(void) {\n    if (fields_modified && !network_saved && !sour_detnsw()) {")
replace("""    if (!lv_obj_has_flag(ui_lbl_nav_x, LV_OBJ_FLAG_HIDDEN)) {
        play_sound(snd_confirm);

        if (!save_network_config()) {""", """    if (!lv_obj_has_flag(ui_lbl_nav_x, LV_OBJ_FLAG_HIDDEN)) {
        play_sound(snd_confirm);

        if (!sour_detnsw() && !save_network_config()) {""")
replace("    restore_network_values();\n    check_connecting_state();",
        """    restore_network_values();
    sour_detnsw_pid = 0;
    if (sour_detnsw()) {
        lv_label_set_text(ui_lbl_profile_name_network, "Username");
        sour_detnsw_show_saved();
    }
    check_connecting_state();""")
replace("""static void ui_refresh_task(lv_timer_t *timer __attribute__((unused))) {
    if (ui_network_locked) {""", """static void ui_refresh_task(lv_timer_t *timer __attribute__((unused))) {
    if (sour_detnsw_pid > 0) {
        int status;
        if (waitpid(sour_detnsw_pid, &status, WNOHANG) != sour_detnsw_pid) return;
        sour_detnsw_pid = 0;
        ui_network_locked = 0;
        sour_detnsw_show_saved();
        if (WIFEXITED(status) && WEXITSTATUS(status) == 0) {
            viewing_active_profile = 1;
            network_saved = 1;
            snprintf(current_profile, sizeof(current_profile), "detnsw");
            set_connect_value(lang.muxnetprofile.connected);
            can_scan_check(0);
        } else {
            set_connect_value(lang.muxnetprofile.not_connected);
            toast_message("Could not connect to detnsw", tst_wait_m);
        }
    }
    if (ui_network_locked) {""")
replace("""        } else if (lv_obj_has_flag(ui_lbl_nav_x, LV_OBJ_FLAG_HIDDEN)) {
            handle_connect_toggle();""", """        } else if (sour_detnsw() && !viewing_active_profile) {
            sour_detnsw_connect();
        } else if (lv_obj_has_flag(ui_lbl_nav_x, LV_OBJ_FLAG_HIDDEN)) {
            handle_connect_toggle();""")

Path(sys.argv[2]).write_text(original)
