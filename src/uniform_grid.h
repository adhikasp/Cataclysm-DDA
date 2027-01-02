#pragma once
#ifndef CATA_SRC_UNIFORM_GRID_H
#define CATA_SRC_UNIFORM_GRID_H

#include <cstddef>
#include <memory>

#include "mdarray.h"
#include "point_traits.h"

namespace cata
{

/**
 * A grid like mdarray that costs one value for as long as every cell holds that value,
 * and only allocates its cells when one of them is given a different value.
 * For data of which most instances are never touched, such as the levels of an overmap.
 */
template<typename T, typename Point>
class uniform_grid
{
    private:
        using cells_type = mdarray<T, Point>;
        using Traits = point_traits<Point>;
    public:
        using value_type = T;
        static constexpr size_t size_x = cells_type::size_x;
        static constexpr size_t size_y = cells_type::size_y;

        uniform_grid() = default;
        uniform_grid( const uniform_grid &other ) : uniform( other.uniform ),
            cells( other.cells ? std::make_unique<cells_type>( *other.cells ) : nullptr ) {}
        uniform_grid( uniform_grid && ) noexcept = default;
        uniform_grid &operator=( const uniform_grid &other ) {
            return *this = uniform_grid( other );
        }
        uniform_grid &operator=( uniform_grid && ) noexcept = default;
        ~uniform_grid() = default;

        const T &operator[]( const Point &p ) const {
            return cells ? ( *cells )[p] : uniform;
        }

        const T &at( size_t x, size_t y ) const {
            return cells ? ( *cells )[x][y] : uniform;
        }

        void set( size_t x, size_t y, const T &value ) {
            if( !cells ) {
                if( value == uniform ) {
                    return;
                }
                allocate();
            }
            ( *cells )[x][y] = value;
        }

        void set( const Point &p, const T &value ) {
            set( static_cast<size_t>( Traits::x( p ) ), static_cast<size_t>( Traits::y( p ) ), value );
        }

        /** For callers that need to keep a reference to write through. Always allocates. */
        T &writable( const Point &p ) {
            if( !cells ) {
                allocate();
            }
            return ( *cells )[p];
        }

        void fill( const T &value ) {
            cells.reset();
            uniform = value;
        }
    private:
        void allocate() {
            cells = std::make_unique<cells_type>();
            cells->fill( uniform );
        }

        T uniform = T();
        std::unique_ptr<cells_type> cells;
};

} // namespace cata

#endif // CATA_SRC_UNIFORM_GRID_H
