#pragma once
#ifndef CATA_SRC_SHARED_VECTOR_H
#define CATA_SRC_SHARED_VECTOR_H

#include <algorithm>
#include <cstddef>
#include <functional>
#include <initializer_list>
#include <memory>
#include <unordered_map>
#include <utility>
#include <vector>

namespace cata
{

template<typename T, typename Hash, typename Equal>
class shared_vector_pool;

/**
 * @brief A vector whose copies share one list of elements until one of them is changed.
 *
 * For lists that exist thousands of times with the same few contents, like the materials and
 * the covered body parts of armor.  Copying costs a reference count, an empty one costs nothing,
 * and @ref shared_vector_pool makes equal lists that were built separately share as well.
 *
 * Everything that can change an element (including the non-const begin(), end() and operator[])
 * makes the list private first, and so invalidates iterators if it was shared.
 * Not safe to use from several threads.
 */
template<typename T>
class shared_vector
{
    private:
        using storage = std::vector<T>;
        std::shared_ptr<storage> data_;

        const storage &get() const {
            static const storage nothing;
            return data_ ? *data_ : nothing;
        }
        storage &own() {
            if( !data_ ) {
                data_ = std::make_shared<storage>();
            } else if( data_.use_count() > 1 ) {
                data_ = std::make_shared<storage>( *data_ );
            }
            return *data_;
        }
    public:
        using value_type = typename storage::value_type;
        using reference = typename storage::reference;
        using const_reference = typename storage::const_reference;
        using pointer = typename storage::pointer;
        using const_pointer = typename storage::const_pointer;
        using size_type = typename storage::size_type;
        using difference_type = typename storage::difference_type;
        using iterator = typename storage::iterator;
        using const_iterator = typename storage::const_iterator;
        using reverse_iterator = typename storage::reverse_iterator;
        using const_reverse_iterator = typename storage::const_reverse_iterator;

        shared_vector() = default;
        shared_vector( std::initializer_list<T> init ) {
            if( init.size() > 0 ) {
                data_ = std::make_shared<storage>( init );
            }
        }
        template<typename InputIt>
        shared_vector( InputIt first, InputIt last ) {
            if( first != last ) {
                data_ = std::make_shared<storage>( first, last );
            }
        }

        // NOLINTNEXTLINE(google-explicit-constructor)
        operator const std::vector<T> &() const {
            return get();
        }

        bool empty() const {
            return get().empty();
        }
        size_type size() const {
            return get().size();
        }
        size_type max_size() const {
            return get().max_size();
        }
        size_type capacity() const {
            return get().capacity();
        }
        void reserve( size_type n ) {
            if( n > capacity() ) {
                own().reserve( n );
            }
        }
        void shrink_to_fit() {
            if( empty() ) {
                data_.reset();
            } else if( capacity() > size() ) {
                own().shrink_to_fit();
            }
        }

        iterator begin() {
            return own().begin();
        }
        iterator end() {
            return own().end();
        }
        const_iterator begin() const {
            return get().cbegin();
        }
        const_iterator end() const {
            return get().cend();
        }
        const_iterator cbegin() const {
            return get().cbegin();
        }
        const_iterator cend() const {
            return get().cend();
        }
        const_reverse_iterator crbegin() const {
            return get().crbegin();
        }
        const_reverse_iterator crend() const {
            return get().crend();
        }

        reference operator[]( size_type i ) {
            return own()[i];
        }
        const_reference operator[]( size_type i ) const {
            return get()[i];
        }
        const_reference front() const {
            return get().front();
        }
        const_reference back() const {
            return get().back();
        }

        void clear() {
            data_.reset();
        }
        void push_back( const T &value ) {
            // value may be one of our own elements
            T copy( value );
            own().push_back( std::move( copy ) );
        }
        void push_back( T &&value ) {
            own().push_back( std::move( value ) );
        }
        template<typename... Args>
        reference emplace_back( Args &&... args ) {
            return own().emplace_back( std::forward<Args>( args )... );
        }
        iterator insert( const_iterator at, T value ) {
            const difference_type index = at - cbegin();
            storage &mine = own();
            return mine.insert( mine.begin() + index, std::move( value ) );
        }
        template<typename InputIt>
        iterator insert( const_iterator at, InputIt first, InputIt last ) {
            const difference_type index = at - cbegin();
            storage &mine = own();
            return mine.insert( mine.begin() + index, first, last );
        }
        iterator erase( const_iterator at ) {
            const difference_type index = at - cbegin();
            storage &mine = own();
            return mine.erase( mine.begin() + index );
        }
        iterator erase( const_iterator first, const_iterator last ) {
            const difference_type index = first - cbegin();
            const difference_type count = last - first;
            storage &mine = own();
            return mine.erase( mine.begin() + index, mine.begin() + index + count );
        }

#define SHARED_VECTOR_OPERATOR( op ) \
    friend bool operator op( const shared_vector &l, const shared_vector &r ) { \
        return l.get() op r.get(); \
    }
        SHARED_VECTOR_OPERATOR( == )
        SHARED_VECTOR_OPERATOR( != )
        SHARED_VECTOR_OPERATOR( < )
        SHARED_VECTOR_OPERATOR( <= )
        SHARED_VECTOR_OPERATOR( > )
        SHARED_VECTOR_OPERATOR( >= )
#undef SHARED_VECTOR_OPERATOR

        template<typename U, typename Hash, typename Equal>
        friend class shared_vector_pool;
};

/**
 * @brief Finds equal lists and makes them share their elements.
 *
 * @tparam Equal must compare everything in an element: the lists become interchangeable.
 */
template<typename T, typename Hash = std::hash<T>, typename Equal = std::equal_to<T>>
class shared_vector_pool
{
    private:
        std::unordered_multimap<size_t, shared_vector<T>> known;
    public:
        void share( shared_vector<T> &list ) {
            list.shrink_to_fit();
            if( list.empty() ) {
                return;
            }
            const std::vector<T> &elements = list.get();
            size_t key = elements.size();
            for( const T &element : elements ) {
                key = key * 1000003 + Hash{}( element );
            }
            const auto range = known.equal_range( key );
            for( auto it = range.first; it != range.second; ++it ) {
                const std::vector<T> &other = it->second.get();
                if( other.size() == elements.size() &&
                    std::equal( elements.begin(), elements.end(), other.begin(), Equal{} ) ) {
                    list.data_ = it->second.data_;
                    return;
                }
            }
            known.emplace( key, list );
        }
        void clear() {
            known.clear();
        }
};

} // namespace cata

#endif // CATA_SRC_SHARED_VECTOR_H
