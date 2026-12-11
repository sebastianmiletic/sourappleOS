"""Add a corner-directed pass to the pinned stock DVD saver."""
import sys
from pathlib import Path

source = Path(sys.argv[1]).read_text()
# IMG_GetError is the SDL2_image alias for SDL_GetError.
source = source.replace("#include <SDL2/SDL_image.h>", "extern SDL_Surface *IMG_Load(const char *file);")
source = source.replace("IMG_GetError()", "SDL_GetError()")
source = source.replace("    int32_t max_fx;", """    int32_t corner_x, corner_y, start_x, start_y;
    int64_t corner_remaining, corner_span;

    int32_t max_fx;""", 1)
source = source.replace("    mod.vx = sx;", "    mod.corner_remaining = 0;\n    mod.vx = sx;", 1)
start = source.index("    const int bounced_x =")
end = source.index("    if (bounced &&", start)
source = source[:start] + """    int bounced;
    if (mod.corner_remaining) {
        mod.corner_remaining = step < mod.corner_remaining ? mod.corner_remaining - step : 0;
        const int64_t travel = mod.corner_span - mod.corner_remaining;
        mod.fx = mod.start_x + (int32_t) ((mod.corner_x - mod.start_x) * travel / mod.corner_span);
        mod.fy = mod.start_y + (int32_t) ((mod.corner_y - mod.start_y) * travel / mod.corner_span);
        bounced = !mod.corner_remaining;
        if (bounced) {
            mod.vx = mod.corner_x ? -1 : 1;
            mod.vy = mod.corner_y ? -1 : 1;
        }
    } else {
        const int bounced_x = dvd_advance_axis(&mod.fx, &mod.vx, mod.max_fx, step);
        const int bounced_y = dvd_advance_axis(&mod.fy, &mod.vy, mod.max_fy, step);
        bounced = bounced_x || bounced_y;
        if (bounced && mod.max_fx > 0 && mod.max_fy > 0 && saver_rand_range(20) == 0) {
            mod.start_x = mod.fx;
            mod.start_y = mod.fy;
            mod.corner_x = mod.vx > 0 ? mod.max_fx : 0;
            mod.corner_y = mod.vy > 0 ? mod.max_fy : 0;
            const int32_t dx = abs(mod.corner_x - mod.start_x);
            const int32_t dy = abs(mod.corner_y - mod.start_y);
            mod.corner_span = dx > dy ? dx : dy;
            mod.corner_remaining = mod.corner_span;
        }
    }

""" + source[end:]
Path(sys.argv[2]).write_text(source)
