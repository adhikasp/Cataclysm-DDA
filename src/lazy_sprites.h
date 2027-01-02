#pragma once
#ifndef CATA_SRC_LAZY_SPRITES_H
#define CATA_SRC_LAZY_SPRITES_H

#if defined(TILES)

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

#include "sdl_utils.h"
#include "sdl_wrappers.h"

class texture;
struct atlas_replay_descriptor;

// The six looks a sprite can be drawn with, in the order the tileset keeps them.
enum class sprite_look : uint8_t {
    normal,
    shadow,
    night,
    overexposed,
    memory,
    silhouette,
    num_sprite_looks
};

// Sprites for the software renderer, turned into textures when first drawn.
//
// The software renderer needs one texture per sprite and look. Making all of
// them up front costs most of a gigabyte for a big tileset, while a game only
// ever draws a few hundred. This keeps the sheets' pixels packed in memory (cut
// to the visible part and compressed), read from disk when the first sprite of
// a sheet is needed, and makes single textures from them.
class lazy_sprites
{
    public:
        lazy_sprites( const SDL_Renderer_Ptr &renderer,
                      const std::vector<atlas_replay_descriptor> &descriptors,
                      const std::string &memory_map_mode );

        // Makes the texture of one sprite. Indices outside every sheet give an
        // empty texture.
        texture make( size_t index, sprite_look look );

        // What was made so far, for the debug log and the tests.
        size_t textures_made() const {
            return made;
        }
        size_t packed_bytes() const;

    private:
        struct packed_sprite {
            // visible part, relative to the sprite
            SDL_Rect opaque = { 0, 0, 0, 0 };
            uint32_t begin = 0;
            uint32_t length = 0;
        };
        struct sheet {
            std::string path;
            bool color_key = false;
            int sprite_width = 0;
            int sprite_height = 0;
            size_t first = 0;
            size_t count = 0;
            bool read = false;
            std::vector<packed_sprite> sprites;
            std::vector<char> data;
        };

        static void read_sheet( sheet &s );

        const SDL_Renderer_Ptr &renderer;
        gpu_handle_graveyard::gate gate;
        std::vector<sheet> sheets;
        std::array<color_pixel_function_pointer,
            static_cast<size_t>( sprite_look::num_sprite_looks )> filters;
        size_t made = 0;
};

#endif // TILES

#endif // CATA_SRC_LAZY_SPRITES_H
