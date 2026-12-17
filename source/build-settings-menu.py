"""Extend the pinned native settings module with SourApple's lock screen entry."""

from pathlib import Path
import sys

source = Path(sys.argv[1]).read_text()
original = '#include "ui/ui_muxconfig.h"\n'
replacement = original + '''
static lv_obj_t *ui_pnl_lock_config;
static lv_obj_t *ui_lbl_lock_config;
static lv_obj_t *ui_ico_lock_config;
static lv_obj_t *ui_pnl_updates_config;
static lv_obj_t *ui_lbl_updates_config;
static lv_obj_t *ui_ico_updates_config;

#undef CONFIG_ELEMENTS
#define CONFIG_ELEMENTS \\
    CONFIG(general, "general") \\
    CONFIG(custom, "custom") \\
    CONFIG(connect, "connect") \\
    CONFIG(access, "access") \\
    CONFIG(core, "core") \\
    CONFIG(power, "power") \\
    CONFIG(storage, "storage") \\
    CONFIG(backup, "backup") \\
    CONFIG(lock, "lock") \\
    CONFIG(updates, "updates")

static void init_sourapple_config(lv_obj_t *ui_pnl_content) {
    init_muxconfig(ui_pnl_content);
    CREATE_STATIC_ITEM(config, lock);
    CREATE_STATIC_ITEM(config, updates);
}
'''
changes = (
    (original, replacement),
    ('#define CONFIG(NAME, UDATA) {UDATA, lang.muxconfig.help.NAME},',
     '#define CONFIG(NAME, UDATA) {UDATA, strcmp(UDATA, "lock") == 0 ? "Lock screen PIN and appearance" : ""},'),
    ('INIT_STATIC_ITEM(-1, config, backup, lang.muxconfig.backup, "backup", 0);',
     'INIT_STATIC_ITEM(-1, config, backup, lang.muxconfig.backup, "backup", 0);\n    '
     'INIT_STATIC_ITEM(-1, config, lock, "Lock Screen", "lock", 0);\n    INIT_STATIC_ITEM(-1, config, updates, "Updates", "updates", 0);'),
    ('{"backup", &kiosk.config.backup, NULL},', '{"backup", &kiosk.config.backup, NULL},\n        {"sourapple-lock-settings", &kiosk.config.accessibility, NULL},\n        {"sourapple-updates", &kiosk.config.accessibility, NULL},'),
    ('    load_mux(entry->mux_name);\n\n    mux_input_stop();',
     '    load_mux(entry->mux_name);\n    if (!strcmp(entry->mux_name, "sourapple-lock-settings") || !strcmp(entry->mux_name, "sourapple-updates")) safe_quit(0);\n\n    mux_input_stop();'),
    ('int muxconfig_main(void) {\n    init_module(__func__);',
     'int sourapple_config_main(void) {\n    init_module("muxconfig_main");'),
    ('    init_muxconfig(ui_pnl_content);\n    init_elements();',
     '    init_sourapple_config(ui_pnl_content);\n    init_elements();'),
)
for old, new in changes:
    if source.count(old) != 1:
        raise RuntimeError(f"Unexpected native settings source: {old}")
    source = source.replace(old, new, 1)
# Preserve the native help messages. The lock row has independent text.
source = source.replace(
    '#define CONFIG(NAME, UDATA) {UDATA, strcmp(UDATA, "lock") == 0 ? "Lock screen PIN and appearance" : ""},\n        CONFIG_ELEMENTS\n#undef CONFIG',
    '''        {"general", lang.muxconfig.help.general},
        {"custom", lang.muxconfig.help.custom},
        {"connect", lang.muxconfig.help.connect},
        {"access", lang.muxconfig.help.access},
        {"core", lang.muxconfig.help.core},
        {"power", lang.muxconfig.help.power},
        {"storage", lang.muxconfig.help.storage},
        {"backup", lang.muxconfig.help.backup},
        {"lock", "Lock screen PIN and appearance"},
        {"updates", "Check for and install system updates"},''')
Path(sys.argv[2]).write_text(source)
