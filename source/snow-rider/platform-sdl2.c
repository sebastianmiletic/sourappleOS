/* SDL2 platform for the existing GPL-3.0 NumPlay Snow Rider 3D source. */
#include <SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include "plat.h"
#include "sr.h"
#include "r3d.h"
#include "gfx.h"

static SDL_Window *window;
static SDL_Renderer *renderer;
static SDL_Texture *texture;
static SDL_GameController *controller;
static uint16_t frame[SCREEN_W * SCREEN_H];
static uint16_t band[SCREEN_W * BAND_H];
static uint8_t loaded[4][65536];
static unsigned load_slot;
static bool quit_requested;
static uint32_t seed;
uint32_t host_god;

void *np_alloc(uint32_t size) { return calloc(1, size); }
void np_alloc_reset(void) {}
void np_push(int x, int y, int w, int h, const color_t *pixels) {
  plat_push(x, y, w, h, pixels);
}

static bool button(SDL_GameControllerButton key) {
  return controller && SDL_GameControllerGetButton(controller, key);
}

uint32_t plat_keys(void) {
  SDL_Event event;
  while (SDL_PollEvent(&event)) {
    if (event.type == SDL_QUIT) quit_requested = true;
  }
  const Uint8 *keys = SDL_GetKeyboardState(NULL);
  uint32_t result = 0;
  if (keys[SDL_SCANCODE_LEFT] || button(SDL_CONTROLLER_BUTTON_DPAD_LEFT)) result |= SK_LEFT;
  if (keys[SDL_SCANCODE_RIGHT] || button(SDL_CONTROLLER_BUTTON_DPAD_RIGHT)) result |= SK_RIGHT;
  if (keys[SDL_SCANCODE_UP] || button(SDL_CONTROLLER_BUTTON_DPAD_UP)) result |= SK_UP;
  if (keys[SDL_SCANCODE_DOWN] || button(SDL_CONTROLLER_BUTTON_DPAD_DOWN)) result |= SK_DOWN;
  if (keys[SDL_SCANCODE_RETURN] || keys[SDL_SCANCODE_SPACE] || button(SDL_CONTROLLER_BUTTON_A)) result |= SK_OK;
  if (keys[SDL_SCANCODE_ESCAPE] || button(SDL_CONTROLLER_BUTTON_B) || button(SDL_CONTROLLER_BUTTON_START)) result |= SK_BACK;
  if (keys[SDL_SCANCODE_HOME] || button(SDL_CONTROLLER_BUTTON_BACK) || quit_requested) result |= SK_HOME;
  return result ? result | SK_ANY : 0;
}

uint32_t plat_millis(void) { return SDL_GetTicks(); }
void plat_sleep(uint32_t ms) { SDL_Delay(ms); }
void plat_push(int x, int y, int w, int h, const uint16_t *pixels) {
  for (int row = 0; row < h; ++row) {
    for (int col = 0; col < w; ++col) {
      if ((unsigned)(x + col) < SCREEN_W && (unsigned)(y + row) < SCREEN_H)
        frame[(y + row) * SCREEN_W + x + col] = pixels[row * w + col];
    }
  }
}

static bool save_path(char *path, size_t length, const char *name) {
  const char *directory = getenv("NP_SAVES");
  if (!directory) directory = ".";
  if (!name || strchr(name, '/') || strstr(name, "..")) return false;
  return snprintf(path, length, "%s/%s", directory, name) < (int)length;
}

bool plat_save(const char *name, const void *data, uint32_t length) {
  char path[512], temporary[520];
  if (!save_path(path, sizeof path, name)) return false;
  snprintf(temporary, sizeof temporary, "%s.next", path);
  FILE *out = fopen(temporary, "wb");
  if (!out) return false;
  bool successful = fwrite(data, 1, length, out) == length;
  successful = fclose(out) == 0 && successful;
  if (successful && rename(temporary, path) == 0) return true;
  remove(temporary);
  return false;
}

bool plat_remove(const char *name) {
  char path[512];
  return save_path(path, sizeof path, name) && remove(path) == 0;
}

const uint8_t *plat_load(const char *name, uint32_t *length) {
  char path[512];
  if (!save_path(path, sizeof path, name)) return NULL;
  FILE *in = fopen(path, "rb");
  if (!in) return NULL;
  uint8_t *buffer = loaded[load_slot++ % 4];
  *length = (uint32_t)fread(buffer, 1, sizeof loaded[0], in);
  fclose(in);
  return buffer;
}

#define NP_SAVES_IMPL
#define NP_SAVES_PLAT
#include "np_saves.h"

uint32_t plat_random(void) {
  seed ^= seed << 13;
  seed ^= seed >> 17;
  seed ^= seed << 5;
  return seed;
}

void plat_begin(void) {}
int plat_end(void) { return 0; }
bool plat_slow(void) { return false; }

static void present(void) {
  SDL_UpdateTexture(texture, NULL, frame, SCREEN_W * sizeof(uint16_t));
  SDL_RenderClear(renderer);
  SDL_RenderCopy(renderer, texture, NULL, NULL);
  SDL_RenderPresent(renderer);
}

int main(void) {
  if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER) < 0) {
    fprintf(stderr, "%s\n", SDL_GetError());
    return 1;
  }
  window = SDL_CreateWindow("Snow Rider 3D", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                            640, 480, SDL_WINDOW_FULLSCREEN_DESKTOP);
  renderer = window ? SDL_CreateRenderer(window, -1, SDL_RENDERER_ACCELERATED) : NULL;
  if (!renderer && window) renderer = SDL_CreateRenderer(window, -1, SDL_RENDERER_SOFTWARE);
  if (!renderer) {
    fprintf(stderr, "%s\n", SDL_GetError());
    SDL_Quit();
    return 1;
  }
  SDL_RenderSetLogicalSize(renderer, SCREEN_W, SCREEN_H);
  texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGB565, SDL_TEXTUREACCESS_STREAMING, SCREEN_W, SCREEN_H);
  if (!texture) {
    fprintf(stderr, "%s\n", SDL_GetError());
    SDL_Quit();
    return 1;
  }
  for (int index = 0; index < SDL_NumJoysticks(); ++index) {
    if (SDL_IsGameController(index)) {
      controller = SDL_GameControllerOpen(index);
      if (controller) break;
    }
  }
  seed = (uint32_t)SDL_GetPerformanceCounter() | 1;
  void *work = malloc(r_work_size());
  if (!work) return 1;
  r_set_band_memory(band);
  r_init(work);
  draw_init();
  game_init();
  uint32_t previous = plat_keys();
  uint32_t next = plat_millis() * 3;
  while (game_running) {
    uint32_t now = plat_millis() * 3, keys = plat_keys();
    int steps = 0;
    while ((int32_t)(now - next) >= 0 && steps < 4 && game_running) {
      game_step(keys, steps ? 0 : keys & ~previous);
      next += 50;
      ++steps;
    }
    if (steps) previous = keys;
    if (!game_running) break;
    if ((int32_t)(now - next) > 400) next = now;
    if (steps) {
      draw_frame();
      present();
    } else {
      plat_sleep(1);
    }
  }
  free(work);
  if (controller) SDL_GameControllerClose(controller);
  SDL_DestroyTexture(texture);
  SDL_DestroyRenderer(renderer);
  SDL_DestroyWindow(window);
  SDL_Quit();
  return 0;
}
