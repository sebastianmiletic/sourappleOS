# Snow Rider 3D handheld build

The native build runs the existing NumPlay implementation from revision `18893dd493a86f56a1993c325234abe92d7b12a9` under SDL2 at its original logical 320 × 240 resolution. The platform adapter supplies controller input, framebuffer presentation and local save files. The upstream game logic and renderer are used directly.

- [NumPlay source and GPL-3.0 license](https://github.com/Mason363/NumPlay/tree/18893dd493a86f56a1993c325234abe92d7b12a9)
- [Game sources](https://github.com/Mason363/NumPlay/tree/18893dd493a86f56a1993c325234abe92d7b12a9/games/snowrider)

Compile the nine game implementation files (`data, draw, game, logo, r3d, save, sr, ui, world`) and the upstream launcher helpers (`gfx.c`, `font_data.c`, `xfont.c`) with `platform-sdl2.c`, SDL2 and libm. The RG35XX Pro build uses aarch64 Linux glibc with ARM Cortex-A53 tuning. Ship the binary and upstream license in the `SnowRider3D` directory alongside the port launcher and create its `saves` subdirectory.
