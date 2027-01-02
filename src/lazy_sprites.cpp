#if defined(TILES)
#include "lazy_sprites.h"

#include <algorithm>
#include <atomic>
#include <memory>
#include <stdexcept>

#include <zstd/zstd.h>

#include "cata_assert.h"
#include "cata_tiles.h"
#include "debug.h"

namespace
{

struct zstd_contexts {
    ZSTD_CCtx *const pack = ZSTD_createCCtx();
    ZSTD_DCtx *const unpack = ZSTD_createDCtx();
    zstd_contexts() = default;
    zstd_contexts( const zstd_contexts & ) = delete;
    zstd_contexts &operator=( const zstd_contexts & ) = delete;
    ~zstd_contexts() {
        ZSTD_freeCCtx( pack );
        ZSTD_freeDCtx( unpack );
    }
};

constexpr int pack_level = 3;

// Tightest box around the pixels that are not fully transparent.
SDL_Rect visible_box( const SDL_Surface_Ptr &surf, const SDL_Rect &rect )
{
    const SDL_Color *const pixels = static_cast<const SDL_Color *>( surf->pixels );
    const int pitch = surf->pitch / 4;
    int left = rect.w;
    int right = -1;
    int top = rect.h;
    int bottom = -1;
    for( int y = 0; y < rect.h; ++y ) {
        const SDL_Color *const row = pixels + static_cast<ptrdiff_t>( rect.y + y ) * pitch + rect.x;
        int x = 0;
        while( x < rect.w && row[x].a == 0 ) {
            ++x;
        }
        if( x == rect.w ) {
            continue;
        }
        int last = rect.w - 1;
        while( row[last].a == 0 ) {
            --last;
        }
        left = std::min( left, x );
        right = std::max( right, last );
        top = std::min( top, y );
        bottom = y;
    }
    if( right < 0 ) {
        return { 0, 0, 0, 0 };
    }
    return { left, top, right - left + 1, bottom - top + 1 };
}

SDL_Surface_Ptr to_32_bit( const SDL_Surface_Ptr &from )
{
    SDL_Surface_Ptr to = create_surface_32( from->w, from->h );
    cata_assert( to );
    throwErrorIf( BlitSurface( from, nullptr, to, nullptr ) != 0, "SDL_BlitSurface failed" );
    return to;
}

} // namespace

lazy_sprites::lazy_sprites( const SDL_Renderer_Ptr &renderer,
                            const std::vector<atlas_replay_descriptor> &descriptors,
                            const std::string &memory_map_mode )
    : renderer( renderer ), gate( std::make_shared<std::atomic<bool>>( false ) ),
      filters{ {
        get_color_pixel_function( "color_pixel_none" ),
        get_color_pixel_function( "color_pixel_grayscale" ),
        get_color_pixel_function( "color_pixel_nightvision" ),
        get_color_pixel_function( "color_pixel_overexposed" ),
        get_color_pixel_function( memory_map_mode ),
        get_color_pixel_function( "color_pixel_silhouette" )
    } }
{
    sheets.reserve( descriptors.size() );
    const auto in_byte = []( const int v ) {
        return v >= 0 && v <= 255;
    };
    for( const atlas_replay_descriptor &d : descriptors ) {
        sheet s;
        s.path = d.image_path_u8;
        s.color_key = in_byte( d.color_key_r ) && in_byte( d.color_key_g ) && in_byte( d.color_key_b );
        s.sprite_width = d.sprite_width;
        s.sprite_height = d.sprite_height;
        s.first = d.atlas_offset;
        s.count = d.expected_tilecount;
        sheets.push_back( std::move( s ) );
    }
    std::sort( sheets.begin(), sheets.end(), []( const sheet & a, const sheet & b ) {
        return a.first < b.first;
    } );
}

size_t lazy_sprites::packed_bytes() const
{
    size_t total = 0;
    for( const sheet &s : sheets ) {
        total += s.data.capacity() + s.sprites.capacity() * sizeof( packed_sprite );
    }
    return total;
}

void lazy_sprites::read_sheet( sheet &s )
{
    static const zstd_contexts contexts;

    SDL_Surface_Ptr image = load_image( s.path.c_str() );
    cata_assert( image );
    if( s.color_key ) {
        const Uint32 key = MapRGB( image, 0, 0, 0 );
        throwErrorIf( SetColorKey( image, 1, key ) != 0, "SDL_SetColorKey failed" );
    }
    // The eager upload copies every sprite twice, and copying blends the partly
    // transparent pixels. Do the same, so that the pictures are identical.
    SDL_Surface_Ptr pixels = to_32_bit( image );
    if( image->w > s.sprite_width || image->h > s.sprite_height ) {
        pixels = to_32_bit( pixels );
    }
    image.reset();

    const int columns = pixels->w / s.sprite_width;
    s.sprites.resize( s.count );
    std::vector<SDL_Color> cut;
    std::vector<char> packed;
    for( size_t i = 0; i < s.count; ++i ) {
        const SDL_Rect rect{ static_cast<int>( i % columns ) *s.sprite_width,
                             static_cast<int>( i / columns ) *s.sprite_height,
                             s.sprite_width, s.sprite_height };
        packed_sprite &sprite = s.sprites[i];
        sprite.opaque = visible_box( pixels, rect );
        if( sprite.opaque.w == 0 ) {
            continue;
        }
        cut.clear();
        for( int y = 0; y < sprite.opaque.h; ++y ) {
            const SDL_Color *const row = static_cast<const SDL_Color *>( pixels->pixels ) +
                                         static_cast<ptrdiff_t>( rect.y + sprite.opaque.y + y ) *
                                         ( pixels->pitch / 4 ) + rect.x + sprite.opaque.x;
            cut.insert( cut.end(), row, row + sprite.opaque.w );
        }
        const size_t raw = cut.size() * sizeof( SDL_Color );
        packed.resize( ZSTD_compressBound( raw ) );
        const size_t length = ZSTD_compressCCtx( contexts.pack, packed.data(), packed.size(), cut.data(),
                              raw, pack_level );
        if( ZSTD_isError( length ) ) {
            throw std::runtime_error( std::string( "packing a sprite failed: " ) +
                                      ZSTD_getErrorName( length ) );
        }
        sprite.begin = static_cast<uint32_t>( s.data.size() );
        sprite.length = static_cast<uint32_t>( length );
        s.data.insert( s.data.end(), packed.data(), packed.data() + length );
    }
    s.data.shrink_to_fit();
    s.read = true;
    DebugLog( D_INFO, DC_ALL ) << "sprites packed: " << s.path << " sprites=" << s.count
                               << " bytes=" << s.data.size();
}

texture lazy_sprites::make( const size_t index, const sprite_look look )
{
    static const zstd_contexts contexts;

    auto it = std::upper_bound( sheets.begin(), sheets.end(), index,
    []( const size_t i, const sheet & s ) {
        return i < s.first;
    } );
    if( it == sheets.begin() ) {
        return texture();
    }
    sheet &s = *std::prev( it );
    if( index >= s.first + s.count ) {
        return texture();
    }
    if( !s.read ) {
        read_sheet( s );
    }
    const packed_sprite &sprite = s.sprites[index - s.first];
    const SDL_Surface_Ptr surf = create_surface_32( s.sprite_width, s.sprite_height );
    cata_assert( surf );
    if( sprite.opaque.w > 0 ) {
        std::vector<SDL_Color> cut( static_cast<size_t>( sprite.opaque.w ) * sprite.opaque.h );
        const size_t raw = cut.size() * sizeof( SDL_Color );
        const size_t length = ZSTD_decompressDCtx( contexts.unpack, cut.data(), raw,
                              s.data.data() + sprite.begin, sprite.length );
        if( length != raw ) {
            throw std::runtime_error( "unpacking a sprite failed" );
        }
        const color_pixel_function_pointer filter = filters[static_cast<size_t>( look )];
        if( filter ) {
            for( SDL_Color &c : cut ) {
                if( c.a != 0 ) {
                    c = filter( c );
                }
            }
        }
        for( int y = 0; y < sprite.opaque.h; ++y ) {
            SDL_Color *const row = static_cast<SDL_Color *>( surf->pixels ) +
                                   static_cast<ptrdiff_t>( sprite.opaque.y + y ) * ( surf->pitch / 4 ) +
                                   sprite.opaque.x;
            std::copy_n( cut.begin() + static_cast<ptrdiff_t>( y ) * sprite.opaque.w, sprite.opaque.w, row );
        }
    }
    ++made;
    return texture( make_gated_texture( CreateTextureFromSurface( renderer, surf ).release(), gate ),
                    SDL_Rect{ 0, 0, s.sprite_width, s.sprite_height }, sprite.opaque );
}

#endif // TILES
