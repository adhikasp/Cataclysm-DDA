#include "agent_interface.h"

#include <algorithm>
#include <cerrno>
#include <climits>
#include <cstdint>
#include <cstring>
#include <deque>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <utility>
#include <vector>

#if defined(TILES) && !defined(_WIN32) && !defined(__ANDROID__) && !defined(EMSCRIPTEN)
#define CATA_AGENT_INTERFACE 1
#endif

#if defined(CATA_AGENT_INTERFACE)
#include <fcntl.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include "action.h"
#include "avatar.h"
#include "bodypart.h"
#include "calendar.h"
#include "cata_imgui.h"
#include "catacharset.h"
#include "color.h"
#include "coordinates.h"
#include "creature.h"
#include "cursesport.h"
#include "debug.h"
#include "display.h"
#include "effect.h"
#include "field.h"
#include "game.h"
#include "input.h"
#include "input_context.h"
#include "item.h"
#include "item_location.h"
#include "json.h"
#include "line.h"
#include "map.h"
#include "mapdata.h"
#include "map_memory.h"
#include "messages.h"
#include "monster.h"
#include "move_mode.h"
#include "mtype.h"
#include "omdata.h"
#include "options.h"
#include "output.h"
#include "overmap.h"
#include "overmapbuffer.h"
#include "player_activity.h"
#include "sdltiles.h"
#include "string_formatter.h"
#include "ui_manager.h"
#include "uilist.h"
#include "veh_type.h"
#include "vehicle.h"
#include "vpart_position.h"
#include "weather.h"
#include "worldfactory.h"

static const flag_id json_flag_CANNOT_MOVE( "CANNOT_MOVE" );

#undef IMGUI_DEFINE_MATH_OPERATORS
#include <imgui/imgui.h>
#include <imgui/imgui_internal.h>

// Set in imgui_draw.cpp: called for everything ImGui draws as text or as a box.
extern void ( *ImAgentTextHook )( const ImDrawList *list, const ImVec2 &pos, const char *begin,
                                  const char *end );
extern void ( *ImAgentRectHook )( const ImDrawList *list, const ImVec2 &min, const ImVec2 &max,
                                  ImU32 col );
#endif

namespace agent
{

bool ( *push_key )( const std::string &name ) = nullptr;

#if defined(CATA_AGENT_INTERFACE)

namespace
{

// ---------------------------------------------------------------- transport

int listen_fd = -1;
int client_fd = -1;
std::string inbox;

void close_client()
{
    if( client_fd >= 0 ) {
        close( client_fd );
    }
    client_fd = -1;
    inbox.clear();
}

void send_line( std::string line )
{
    std::replace( line.begin(), line.end(), '\n', ' ' );
    line += '\n';
    size_t sent = 0;
    while( client_fd >= 0 && sent < line.size() ) {
        const ssize_t n = send( client_fd, line.data() + sent, line.size() - sent, MSG_NOSIGNAL );
        if( n > 0 ) {
            sent += n;
        } else if( n < 0 && ( errno == EAGAIN || errno == EINTR ) ) {
            pollfd p{ client_fd, POLLOUT, 0 };
            poll( &p, 1, 1000 );
        } else {
            close_client();
        }
    }
}

// Waits a little for a command, so an idle game costs next to no CPU.
std::optional<std::string> read_line( int wait_ms )
{
    const size_t have = inbox.find( '\n' );
    if( have == std::string::npos ) {
        pollfd p{ client_fd >= 0 ? client_fd : listen_fd, POLLIN, 0 };
        if( poll( &p, 1, wait_ms ) <= 0 ) {
            return std::nullopt;
        }
        if( client_fd < 0 ) {
            client_fd = accept( listen_fd, nullptr, nullptr );
            if( client_fd >= 0 ) {
                fcntl( client_fd, F_SETFL, O_NONBLOCK );
            }
            return std::nullopt;
        }
        char buf[4096];
        const ssize_t n = recv( client_fd, buf, sizeof( buf ), 0 );
        if( n > 0 ) {
            inbox.append( buf, n );
        } else if( n == 0 || ( errno != EAGAIN && errno != EINTR ) ) {
            close_client();
            return std::nullopt;
        }
    }
    const size_t eol = inbox.find( '\n' );
    if( eol == std::string::npos ) {
        return std::nullopt;
    }
    std::string line = inbox.substr( 0, eol );
    inbox.erase( 0, eol + 1 );
    return line;
}

// ---------------------------------------------------------------- what is on screen

struct text_run {
    std::string window;
    float x;
    float y;
    std::string text;
};
struct box {
    std::string window;
    ImVec2 min;
    ImVec2 max;
};

int recorded_frame = -1;
std::vector<text_run> runs;
std::vector<box> highlights;
// Text of the curses windows, cell by cell, as last painted.
struct cell {
    std::string ch = " ";
    bool marked = false;
};
std::vector<std::vector<cell>> cells;

void start_frame_if_new()
{
    const int frame = ImGui::GetFrameCount();
    if( frame != recorded_frame ) {
        recorded_frame = frame;
        runs.clear();
        highlights.clear();
    }
}

std::string owner_of( const ImDrawList *list )
{
    return list->_OwnerName ? list->_OwnerName : "";
}

void on_text( const ImDrawList *list, const ImVec2 &pos, const char *begin, const char *end )
{
    start_frame_if_new();
    std::string text = end ? std::string( begin, end ) : std::string( begin );
    if( text.find_first_not_of( " \n" ) == std::string::npos ) {
        return;
    }
    runs.push_back( { owner_of( list ), pos.x, pos.y, std::move( text ) } );
}

void on_rect( const ImDrawList *list, const ImVec2 &min, const ImVec2 &max, ImU32 col )
{
    // The colors ImGui paints behind (or around) a selected row or focused button.
    for( const ImGuiCol_ c : {
             ImGuiCol_Header, ImGuiCol_HeaderHovered, ImGuiCol_HeaderActive, ImGuiCol_NavCursor,
             ImGuiCol_ButtonHovered, ImGuiCol_ButtonActive, ImGuiCol_TabSelected
         } ) {
        if( col == ImGui::GetColorU32( c ) ) {
            start_frame_if_new();
            highlights.push_back( { owner_of( list ), min, max } );
            return;
        }
    }
}

bool highlighted( const text_run &r )
{
    const float mid = r.y + ImGui::GetFontSize() / 2;
    return std::any_of( highlights.begin(), highlights.end(), [&]( const box & b ) {
        return b.window == r.window && r.x >= b.min.x - 2 && r.x <= b.max.x && mid >= b.min.y &&
               mid <= b.max.y;
    } );
}

// ImGui windows as text: runs on the same height become one line, spaced by position.
void write_imgui( JsonOut &json )
{
    json.member( "windows" );
    json.start_array();
    if( ui_adaptor::has_imgui() && recorded_frame >= ImGui::GetFrameCount() - 1 ) {
        std::vector<std::string> order;
        std::map<std::string, std::vector<text_run>> by_window;
        for( const text_run &r : runs ) {
            if( by_window.find( r.window ) == by_window.end() ) {
                order.push_back( r.window );
            }
            by_window[r.window].push_back( r );
        }
        const float char_width = std::max( 1.0f, ImGui::GetFontSize() / 2 );
        for( const std::string &name : order ) {
            // where ImGui collects text that belongs to no window
            if( name == "Debug##Default" ) {
                continue;
            }
            std::vector<text_run> &rs = by_window[name];
            std::stable_sort( rs.begin(), rs.end(), []( const text_run & a, const text_run & b ) {
                return std::abs( a.y - b.y ) > 4 ? a.y < b.y : a.x < b.x;
            } );
            float left = rs.front().x;
            for( const text_run &r : rs ) {
                left = std::min( left, r.x );
            }
            json.start_object();
            json.member( "name", name.substr( 0, name.find( "##" ) ) );
            json.member( "lines" );
            json.start_array();
            std::string line;
            bool marked = false;
            float y = rs.front().y;
            const auto flush = [&]() {
                if( !line.empty() ) {
                    json.write( ( marked ? "> " : "  " ) + line );
                }
                line.clear();
                marked = false;
            };
            for( const text_run &r : rs ) {
                if( std::abs( r.y - y ) > 4 ) {
                    flush();
                    y = r.y;
                }
                const int column = static_cast<int>( ( r.x - left ) / char_width );
                const int width = utf8_width( line );
                if( column > width ) {
                    line += std::string( std::min( column - width, 60 ), ' ' );
                }
                line += r.text;
                marked = marked || highlighted( r );
            }
            flush();
            json.end_array();
            json.end_object();
        }
    }
    json.end_array();
}

// Whether an ImGui window hides the curses windows, which stay in `cells` all the same.
bool curses_hidden()
{
    if( !ui_adaptor::has_imgui() ) {
        return false;
    }
    const ImVec2 all = ImGui::GetIO().DisplaySize;
    const ImGuiContext &ctxt = *ImGui::GetCurrentContext();
    return std::any_of( ctxt.Windows.begin(), ctxt.Windows.end(), [&]( const ImGuiWindow * w ) {
        return w->WasActive && !w->Hidden && !( w->Flags & ImGuiWindowFlags_NoBackground ) &&
               w->Size.x >= all.x * 0.95f && w->Size.y >= all.y * 0.95f;
    } );
}

bool in_game()
{
    return g && world_generator && world_generator->active_world && calendar::turn > calendar::turn_zero &&
           get_avatar().getID().is_valid() && g->uquit == QUIT_NO;
}

// Without the map and sidebar unless `full`, so they are not repeated under every menu.
void write_curses( JsonOut &json, bool full )
{
    // The lowest UI of a running game is the main screen itself.
    const std::vector<rectangle<point>> open = ui_adaptor::curses_dimensions( in_game() ? 1 : 0 );
    if( curses_hidden() || ( !full && ( open.empty() || ui_adaptor::has_imgui_on_top() ) ) ) {
        return;
    }
    const auto shown = [&]( int x, int y ) {
        const point px( x * fontwidth, y * fontheight );
        return full || std::any_of( open.begin(), open.end(), [&]( const rectangle<point> &r ) {
            return px.x >= r.p_min.x && px.x < r.p_max.x && px.y >= r.p_min.y && px.y < r.p_max.y;
        } );
    };
    std::vector<std::string> marked;
    json.member( "text" );
    json.start_array();
    for( int y = 0; y < static_cast<int>( cells.size() ); ++y ) {
        std::string line;
        std::string run;
        for( int x = 0; x < static_cast<int>( cells[y].size() ); ++x ) {
            if( !shown( x, y ) ) {
                continue;
            }
            const cell &c = cells[y][x];
            line += c.ch;
            if( c.marked ) {
                run += c.ch;
            } else if( !run.empty() ) {
                marked.push_back( trim( run ) );
                run.clear();
            }
        }
        if( !run.empty() ) {
            marked.push_back( trim( run ) );
        }
        // rows that only hold a frame say nothing
        if( line.find_first_not_of( " |-+" ) == std::string::npos ) {
            continue;
        }
        const size_t last = line.find_last_not_of( ' ' );
        if( last != std::string::npos ) {
            json.write( line.substr( 0, last + 1 ) );
        }
    }
    json.end_array();
    marked.erase( std::remove( marked.begin(), marked.end(), std::string() ), marked.end() );
    json.member( "highlighted", marked );
}

// What is selected on the screen, each with its height so equal rows stay apart.
std::vector<std::pair<int, std::string>> selected_text()
{
    std::vector<std::pair<int, std::string>> result;
    if( ui_adaptor::has_imgui() && recorded_frame >= ImGui::GetFrameCount() - 1 ) {
        for( const text_run &r : runs ) {
            if( highlighted( r ) ) {
                result.emplace_back( static_cast<int>( r.y ), r.text );
            }
        }
    }
    if( !curses_hidden() ) {
        for( size_t y = 0; y < cells.size(); ++y ) {
            std::string run;
            for( const cell &c : cells[y] ) {
                run += c.marked ? c.ch : "";
            }
            if( !trim( run ).empty() ) {
                result.emplace_back( static_cast<int>( y ), run );
            }
        }
    }
    return result;
}

// ---------------------------------------------------------------- the world

std::string offset_name( const tripoint_rel_ms &d )
{
    if( d.x() == 0 && d.y() == 0 ) {
        return d.z() == 0 ? "here" : d.z() > 0 ? "above" : "below";
    }
    return direction_name_short( direction_from( point( d.x(), d.y() ) ) );
}

void write_offset( JsonOut &json, const tripoint_rel_ms &d )
{
    json.member( "dx", d.x() );
    json.member( "dy", d.y() );
    if( d.z() != 0 ) {
        json.member( "dz", d.z() );
    }
    json.member( "dir", offset_name( d ) );
}

char ter_glyph( const ter_t &t )
{
    if( t.has_flag( ter_furn_flag::TFLAG_GOES_UP ) ) {
        return '<';
    }
    if( t.has_flag( ter_furn_flag::TFLAG_GOES_DOWN ) ) {
        return '>';
    }
    if( t.has_flag( ter_furn_flag::TFLAG_DOOR ) || t.open ) {
        return t.has_flag( ter_furn_flag::TFLAG_WINDOW ) ? '"' : '+';
    }
    if( t.has_flag( ter_furn_flag::TFLAG_WINDOW ) ) {
        return '"';
    }
    if( t.close ) {
        return '\'';
    }
    if( t.has_flag( ter_furn_flag::TFLAG_TREE ) ) {
        return 'T';
    }
    if( t.has_flag( ter_furn_flag::TFLAG_DEEP_WATER ) ) {
        return '~';
    }
    if( t.has_flag( ter_furn_flag::TFLAG_SHALLOW_WATER ) ) {
        return '-';
    }
    if( t.movecost == 0 ) {
        return '#';
    }
    return t.movecost > 2 ? ',' : '.';
}

struct seen_creature {
    Creature *critter;
    char glyph;
};

std::vector<seen_creature> seen_creatures()
{
    avatar &u = get_avatar();
    std::vector<Creature *> all = u.get_visible_creatures( 60 );
    std::sort( all.begin(), all.end(), [&u]( const Creature * a, const Creature * b ) {
        return rl_dist( u.pos_bub(), a->pos_bub() ) < rl_dist( u.pos_bub(), b->pos_bub() );
    } );
    std::vector<seen_creature> result;
    char next = 'A';
    for( Creature *c : all ) {
        // Skip letters the map itself uses.
        while( next == 'T' || next == 'F' || next == 'V' ) {
            ++next;
        }
        result.push_back( { c, next <= 'Z' ? next : '?' } );
        ++next;
    }
    return result;
}

bool is_hostile( const Creature &c )
{
    return c.attitude_to( get_avatar() ) == Creature::Attitude::HOSTILE;
}

int total_hp()
{
    const avatar &u = get_avatar();
    int sum = 0;
    for( const bodypart_id &bp : u.get_all_body_parts( get_body_part_flags::only_main ) ) {
        sum += u.get_part_hp_cur( bp );
    }
    return sum;
}

void write_creatures( JsonOut &json )
{
    const avatar &u = get_avatar();
    json.member( "creatures" );
    json.start_array();
    for( const seen_creature &s : seen_creatures() ) {
        const Creature &c = *s.critter;
        json.start_object();
        json.member( "glyph", std::string( 1, s.glyph ) );
        json.member( "name", remove_color_tags( c.get_name() ) );
        json.member( "attitude", Creature::attitude_raw_string( c.attitude_to( u ) ) );
        json.member( "dist", rl_dist( u.pos_bub(), c.pos_bub() ) );
        write_offset( json, c.pos_bub() - u.pos_bub() );
        // A player sees a health bar and a comparison, not numbers.
        json.member( "health", get_hp_bar( c.hp_percentage(), 100, c.is_monster() ).first );
        if( const monster *const mon = c.as_monster() ) {
            json.member( "speed", remove_color_tags( monster::speed_description( mon->speed_rating(),
                         mon->has_flag( mon_flag_IMMOBILE ) || mon->has_flag( json_flag_CANNOT_MOVE ),
                         mon->type->speed_desc ) ) );
        }
        json.end_object();
    }
    json.end_array();
}

void write_map( JsonOut &json, const point &radius )
{
    map &here = get_map();
    avatar &u = get_avatar();
    const tripoint_bub_ms center = u.pos_bub();
    std::map<tripoint_bub_ms, char> creatures;
    for( const seen_creature &s : seen_creatures() ) {
        creatures[s.critter->pos_bub()] = s.glyph;
    }
    json.member( "map" );
    json.start_array();
    for( int y = -radius.y; y <= radius.y; ++y ) {
        std::string row;
        for( int x = -radius.x; x <= radius.x; ++x ) {
            const tripoint_bub_ms p = center + tripoint_rel_ms( x, y, 0 );
            char c = ' ';
            if( x == 0 && y == 0 ) {
                c = '@';
            } else if( const auto it = creatures.find( p ); it != creatures.end() ) {
                c = it->second;
            } else if( !here.inbounds( p ) ) {
                c = ' ';
            } else if( u.sees( here, p ) ) {
                const furn_id furn = here.furn( p );
                if( here.is_open_air( p ) ) {
                    c = ':';
                } else if( g->is_dangerous_tile( p ) ) {
                    c = '^';
                } else if( here.veh_at( p ) ) {
                    c = here.passable( p ) ? 'v' : 'V';
                } else if( here.sees_some_items( p, u ) ) {
                    c = here.passable( p ) ? '!' : '$';
                } else if( furn != furn_str_id::NULL_ID() ) {
                    c = here.passable( p ) ? 'f' : 'F';
                } else {
                    c = ter_glyph( here.ter( p ).obj() );
                }
            } else {
                const ter_str_id known( u.get_memorized_tile( here.get_abs( p ) ).get_ter_id() );
                if( known.is_valid() && !known.is_null() && !known.is_empty() ) {
                    // Remembered but out of sight.
                    c = ter_glyph( known.obj() );
                    c = c == '.' || c == ',' ? '`' : c;
                }
            }
            row += c;
        }
        json.write( row );
    }
    json.end_array();
    json.member( "map_radius" );
    json.start_array();
    json.write( radius.x );
    json.write( radius.y );
    json.end_array();
}

void write_messages( JsonOut &json, size_t count )
{
    json.member( "messages" );
    json.start_array();
    for( const std::pair<std::string, std::string> &m : Messages::recent_messages( count ) ) {
        json.write( m.first + " " + remove_color_tags( m.second ) );
    }
    json.end_array();
}

// The messages that came since the last reply, however many commands ago that was.
void write_new_messages( JsonOut &json )
{
    using message = std::pair<std::string, std::string>;
    static std::vector<message> old;
    const std::vector<message> now = Messages::recent_messages( 60 );
    if( old.empty() && now.size() > 3 ) {
        // A game that was just loaded: its log is not news.
        old.assign( now.begin(), now.end() - 3 );
    }
    size_t known = std::min( old.size(), now.size() );
    // A repeated message changes the newest line ("x 2") instead of adding one.
    while( known > 0 && !std::equal( now.begin(), now.begin() + known, old.end() - known ) ) {
        --known;
    }
    if( known == 0 && !old.empty() ) {
        old.pop_back();
        known = std::min( old.size(), now.size() );
        while( known > 0 && !std::equal( now.begin(), now.begin() + known, old.end() - known ) ) {
            --known;
        }
    }
    json.member( "messages" );
    json.start_array();
    for( size_t i = known; i < now.size(); ++i ) {
        json.write( remove_color_tags( now[i].second ) );
    }
    json.end_array();
    old = now;
}

void write_status( JsonOut &json )
{
    avatar &u = get_avatar();
    const auto text = []( const std::pair<std::string, nc_color> &p ) {
        return remove_color_tags( p.first );
    };
    json.member( "date", display::date_string() );
    json.member( "time", display::time_string( u ) );
    json.member( "weather", text( display::weather_text_color( u ) ) );
    json.member( "light", get_light_level( u.fine_detail_vision_mod() ).first );
    json.member( "place", display::current_position_text( u.pos_abs_omt() ) );
    json.member( "outside", get_map().is_outside( u.pos_bub() ) );
    json.member( "pos" );
    json.start_array();
    json.write( u.pos_abs().x() );
    json.write( u.pos_abs().y() );
    json.write( u.pos_abs().z() );
    json.end_array();
    json.member( "standing_on", get_map().disp_name( u.pos_bub() ) );
    json.member( "hp" );
    json.start_object();
    for( const bodypart_id &bp : u.get_all_body_parts( get_body_part_flags::only_main ) ) {
        json.member( body_part_name( bp ), get_hp_bar( u.get_part_hp_cur( bp ),
                     u.get_part_hp_max( bp ) ).first );
    }
    json.end_object();
    json.member( "stamina", get_hp_bar( u.get_stamina(), u.get_stamina_max() ).first );
    json.member( "pain", text( display::pain_text_color( u ) ) );
    json.member( "speed", u.get_speed() );
    // Only the ones lowered by pain, shocks, sickness and the like.
    json.member( "lowered_stats" );
    json.start_object();
    if( u.get_str() < u.get_str_base() ) {
        json.member( "str", u.get_str() );
    }
    if( u.get_dex() < u.get_dex_base() ) {
        json.member( "dex", u.get_dex() );
    }
    if( u.get_int() < u.get_int_base() ) {
        json.member( "int", u.get_int() );
    }
    if( u.get_per() < u.get_per_base() ) {
        json.member( "per", u.get_per() );
    }
    json.end_object();
    json.member( "hunger", text( display::hunger_text_color( u ) ) );
    json.member( "thirst", text( display::thirst_text_color( u ) ) );
    json.member( "tiredness", text( display::sleepiness_text_color( u ) ) );
    json.member( "warmth", text( display::temp_text_color( u) ) );
    json.member( "carry", text( display::carry_weight_text_color( u ) ) );
    json.member( "move_mode", u.current_movement_mode()->name() );
    const item_location weapon = u.get_wielded_item();
    json.member( "wielding", weapon ? remove_color_tags( weapon->tname() ) : "nothing" );
    json.member( "effects" );
    json.start_array();
    for( const std::reference_wrapper<const effect> &e : u.get_effects() ) {
        const std::string name = remove_color_tags( e.get().disp_name() );
        if( !name.empty() ) {
            json.write( name );
        }
    }
    json.end_array();
    if( u.activity ) {
        json.member( "activity", u.activity.id().str() );
    }
    json.member( "safe_mode_stopped", g->safe_mode == SAFE_MODE_STOP );
}

// Everything worth walking to: item piles, furniture, doors, stairs, vehicles.
void write_surroundings( JsonOut &json, int radius )
{
    map &here = get_map();
    avatar &u = get_avatar();
    std::vector<tripoint_bub_ms> points;
    for( const tripoint_bub_ms &p : here.points_in_radius( u.pos_bub(), radius ) ) {
        if( u.sees( here, p ) ) {
            points.push_back( p );
        }
    }
    std::stable_sort( points.begin(), points.end(), [&u]( const auto & a, const auto & b ) {
        return rl_dist( u.pos_bub(), a ) < rl_dist( u.pos_bub(), b );
    } );

    json.member( "items" );
    json.start_array();
    for( const tripoint_bub_ms &p : points ) {
        if( !here.sees_some_items( p, u ) ) {
            continue;
        }
        json.start_object();
        write_offset( json, p - u.pos_bub() );
        json.member( "on", here.name( p ) );
        std::vector<std::pair<std::string, int>> names;
        for( const item &it : here.i_at( p ) ) {
            const std::string name = remove_color_tags( it.tname() );
            const auto same = std::find_if( names.begin(), names.end(), [&name]( const auto & n ) {
                return n.first == name;
            } );
            if( same == names.end() ) {
                names.emplace_back( name, 1 );
            } else {
                ++same->second;
            }
        }
        json.member( "names" );
        json.start_array();
        for( const std::pair<std::string, int> &n : names ) {
            json.write( n.second > 1 ? string_format( "%d x %s", n.second, n.first ) : n.first );
        }
        json.end_array();
        json.end_object();
    }
    json.end_array();

    json.member( "features" );
    json.start_array();
    std::map<std::string, int> listed;
    std::set<const vehicle *> vehicles;
    for( const tripoint_bub_ms &p : points ) {
        std::string name;
        if( const optional_vpart_position vp = here.veh_at( p ) ) {
            if( !vehicles.insert( &vp->vehicle() ).second ) {
                continue;
            }
            name = "vehicle: " + vp->vehicle().name;
        } else if( here.furn( p ) != furn_str_id::NULL_ID() ) {
            name = here.furnname( p );
        } else {
            const ter_t &t = here.ter( p ).obj();
            const char glyph = ter_glyph( t );
            if( glyph != '+' && glyph != '\'' && glyph != '<' && glyph != '>' && glyph != '"' ) {
                continue;
            }
            name = t.name();
        }
        // The nearest three of each kind are enough to act on.
        if( ++listed[name] > 3 ) {
            continue;
        }
        json.start_object();
        json.member( "name", name );
        write_offset( json, p - u.pos_bub() );
        json.end_object();
    }
    json.end_array();
}

void write_overmap( JsonOut &json, int radius )
{
    const tripoint_abs_omt center = get_avatar().pos_abs_omt();
    json.member( "place", display::current_position_text( center ) );
    json.member( "overmap" );
    json.start_array();
    std::map<std::string, std::pair<int, tripoint_rel_omt>> places;
    for( int y = -radius; y <= radius; ++y ) {
        std::string row;
        for( int x = -radius; x <= radius; ++x ) {
            const tripoint_rel_omt d( x, y, 0 );
            const tripoint_abs_omt p = center + d;
            const om_vision_level seen = overmap_buffer.seen( p );
            if( x == 0 && y == 0 ) {
                row += "@";
            } else if( seen == om_vision_level::unseen ) {
                row += " ";
            } else {
                const oter_id &ter = overmap_buffer.ter( p );
                row += ter->get_symbol( seen );
                const std::string name = ter->get_name( seen );
                const int dist = std::max( std::abs( x ), std::abs( y ) );
                const auto it = places.find( name );
                if( it == places.end() || dist < it->second.first ) {
                    places[name] = { dist, d };
                }
            }
        }
        json.write( row );
    }
    json.end_array();
    json.member( "nearest" );
    json.start_array();
    std::vector<std::pair<std::string, std::pair<int, tripoint_rel_omt>>> sorted( places.begin(),
            places.end() );
    std::sort( sorted.begin(), sorted.end(), []( const auto & a, const auto & b ) {
        return a.second.first < b.second.first;
    } );
    for( const auto &pl : sorted ) {
        json.start_object();
        json.member( "name", pl.first );
        json.member( "dx", pl.second.second.x() );
        json.member( "dy", pl.second.second.y() );
        json.end_object();
    }
    json.end_array();
}

// ---------------------------------------------------------------- commands

const reading_context *context = nullptr;
uilist *menu = nullptr;

// The walkable tile in sight that is nearest to a place out of sight, if that is any
// nearer than here.
std::optional<tripoint_bub_ms> seen_tile_toward( const tripoint_bub_ms &target )
{
    map &here = get_map();
    avatar &u = get_avatar();
    std::optional<tripoint_bub_ms> best;
    float best_dist = rl_dist_exact( u.pos_bub().raw(), target.raw() );
    for( const tripoint_bub_ms &p : here.points_in_radius( u.pos_bub(), MAX_VIEW_DISTANCE, 0 ) ) {
        const float dist = rl_dist_exact( p.raw(), target.raw() );
        if( dist < best_dist && here.passable( p ) && !g->is_dangerous_tile( p ) &&
            u.sees( here, p ) ) {
            best = p;
            best_dist = dist;
        }
    }
    return best;
}

struct running_command {
    std::string name;
    // Actions or keys still to be handed to the game.
    std::deque<std::string> steps;
    bool steps_are_keys = false;
    // Steps handed over so far.
    int done = 0;
    int timeouts = 0;
    std::string stopped;
    // To notice trouble between steps.
    int hp = 0;
    std::set<const Creature *> hostiles;
    std::string category;
    tripoint_abs_ms pos;
    bool moving = false;
    int steps_in_place = 0;
    std::optional<tripoint_abs_ms> target;
    // For goto: said on arrival, when the walk could only go part of the way.
    std::string on_arrival;
    // For find: the text wanted, and what was selected at first.
    std::string wanted;
    std::vector<std::pair<int, std::string>> first_selected;
};
std::optional<running_command> running;
std::string pending_action;
bool has_pending_action = false;
bool gave_action = false;

std::set<const Creature *> visible_hostiles()
{
    std::set<const Creature *> result;
    for( const seen_creature &s : seen_creatures() ) {
        if( is_hostile( *s.critter ) ) {
            result.insert( s.critter );
        }
    }
    return result;
}

std::string category()
{
    return context ? *context->category : "";
}

void write_input( JsonOut &json )
{
    json.member( "category", category() );
    if( menu ) {
        json.member( "menu" );
        json.start_object();
        json.member( "title", remove_color_tags( menu->title.empty() ? menu->text : menu->title ) );
        json.member( "entries" );
        json.start_array();
        for( size_t i = 0; i < menu->entries.size(); ++i ) {
            const uilist_entry &e = menu->entries[i];
            json.write( string_format( "%s%d: %s%s%s", static_cast<int>( i ) == menu->selected ? "> " : "",
                                       static_cast<int>( i ), remove_color_tags( e.txt ),
                                       e.ctxt.empty() ? "" : "  | " + remove_color_tags( e.ctxt ),
                                       e.enabled ? "" : "  (disabled)" ) );
        }
        json.end_array();
        json.end_object();
    }
}

void write_result( JsonOut &json, const std::string &what )
{
    // The main map gets the world, anything else gets the text on the screen.
    const bool on_map = in_game() && category() == "DEFAULTMODE";
    write_input( json );
    if( what == "screen" || ( what.empty() && !on_map ) ) {
        write_imgui( json );
        write_curses( json, what == "screen" );
        if( in_game() ) {
            write_new_messages( json );
        }
    } else if( on_map || what == "state" ) {
        // a question about a direction or tile uses the main map's category too
        write_imgui( json );
        write_status( json );
        write_creatures( json );
        write_map( json, what == "state" ? point( 30, 14 ) : point( 16, 9 ) );
        write_new_messages( json );
    }
}

void reply_error( const std::string &message )
{
    std::ostringstream out;
    JsonOut json( out );
    json.start_object();
    json.member( "ok", false );
    json.member( "error", message );
    json.member( "category", category() );
    json.end_object();
    send_line( out.str() );
}

template<typename F>
void reply( const F &fill )
{
    std::ostringstream out;
    JsonOut json( out );
    json.start_object();
    json.member( "ok", true );
    fill( json );
    json.end_object();
    send_line( out.str() );
}

void begin( running_command cmd )
{
    cmd.category = category();
    if( in_game() ) {
        cmd.hp = total_hp();
        cmd.hostiles = visible_hostiles();
        cmd.pos = get_avatar().pos_abs();
    }
    running = std::move( cmd );
}

// Why a command with steps left should not go on, or an empty string.
std::string reason_to_stop( running_command &cmd )
{
    if( category() != cmd.category ) {
        return "the game now shows something else";
    }
    if( !in_game() || category() != "DEFAULTMODE" ) {
        return "";
    }
    if( total_hp() < cmd.hp ) {
        return "you were hurt";
    }
    for( const Creature *c : visible_hostiles() ) {
        if( cmd.hostiles.count( c ) == 0 ) {
            return "a new hostile came into view: " + remove_color_tags( c->get_name() );
        }
    }
    const tripoint_abs_ms pos = get_avatar().pos_abs();
    // One step without moving can be a door being opened.
    cmd.steps_in_place = pos == cmd.pos ? cmd.steps_in_place + 1 : 0;
    if( cmd.moving && cmd.steps_in_place > 1 ) {
        return "the last steps did not move you";
    }
    cmd.pos = pos;
    return "";
}

std::vector<std::string> split( const std::string &line )
{
    std::istringstream in( line );
    std::vector<std::string> words;
    for( std::string w; in >> w; ) {
        words.push_back( w );
    }
    return words;
}

// Moves the selection of any list down until it is on the wanted text.
void continue_find( running_command &cmd )
{
    const std::vector<std::pair<int, std::string>> now = selected_text();
    if( std::any_of( now.begin(), now.end(), [&cmd]( const std::pair<int, std::string> &s ) {
    return lcmatch( s.second, cmd.wanted );
    } ) ) {
        cmd.steps.clear();
    } else if( category() != cmd.category || cmd.done >= 500 ||
               ( cmd.done > 0 && now == cmd.first_selected ) ) {
        cmd.steps.clear();
        cmd.stopped = "no entry with that text can be selected";
    } else {
        if( cmd.done == 0 ) {
            cmd.first_selected = now;
        }
        cmd.steps.assign( 1, "DOWN" );
    }
}

wait_result start_command( const std::string &line )
{
    const std::vector<std::string> words = split( line );
    const std::string name = words.empty() ? "" : words[0];
    const auto number = [&words]( size_t i, int fallback ) {
        return words.size() > i ? std::stoi( words[i] ) : fallback;
    };

    if( name == "state" || name == "screen" ) {
        if( name == "state" && !in_game() ) {
            reply_error( "no game is running yet, use screen" );
        } else {
            reply( [&name]( JsonOut & json ) {
                write_result( json, name );
            } );
        }
    } else if( name == "look" || name == "overmap" ) {
        if( !in_game() ) {
            reply_error( "no game is running yet" );
            return wait_result::idle;
        }
        reply( [&]( JsonOut & json ) {
            if( name == "look" ) {
                write_surroundings( json, number( 1, 25 ) );
            } else {
                write_overmap( json, number( 1, 15 ) );
            }
        } );
    } else if( name == "messages" ) {
        reply( [&number]( JsonOut & json ) {
            write_messages( json, number( 1, 30 ) );
        } );
    } else if( name == "actions" ) {
        if( !context ) {
            reply_error( "the game waits for a plain key press here" );
            return wait_result::idle;
        }
        reply( []( JsonOut & json ) {
            json.member( "category", category() );
            json.member( "actions" );
            json.start_object();
            for( const std::string &id : *context->actions ) {
                json.member( id, context->ctxt->get_desc( id, 1 ) + " - " + context->ctxt->get_action_name( id ) );
            }
            json.end_object();
        } );
    } else if( name == "shot" && words.size() == 2 ) {
        if( save_screenshot( words[1] ) ) {
            reply( [&words]( JsonOut & json ) {
                json.member( "path", words[1] );
            } );
        } else {
            reply_error( "could not write the screenshot" );
        }
    } else if( name == "act" && words.size() >= 2 ) {
        if( !context ) {
            reply_error( "the game waits for a plain key press here, use key" );
            return wait_result::idle;
        }
        if( !context->ctxt->is_registered_action( words[1] ) ) {
            reply_error( "action " + words[1] + " is not available here, see actions" );
            return wait_result::idle;
        }
        running_command cmd;
        cmd.name = name;
        cmd.steps.assign( clamp( number( 2, 1 ), 1, 500 ), words[1] );
        static const std::set<std::string> moves = {
            "UP", "DOWN", "LEFT", "RIGHT", "LEFTUP", "LEFTDOWN", "RIGHTUP", "RIGHTDOWN"
        };
        cmd.moving = category() == "DEFAULTMODE" && moves.count( words[1] ) != 0;
        begin( std::move( cmd ) );
    } else if( name == "key" && words.size() >= 2 ) {
        running_command cmd;
        cmd.name = name;
        cmd.steps.assign( words.begin() + 1, words.end() );
        cmd.steps_are_keys = true;
        begin( std::move( cmd ) );
    } else if( name == "type" && line.size() > 5 ) {
        running_command cmd;
        cmd.name = name;
        for( const std::string &c : utf8_display_split( line.substr( 5 ) ) ) {
            cmd.steps.push_back( c );
        }
        cmd.steps_are_keys = true;
        begin( std::move( cmd ) );
    } else if( name == "pick" && words.size() >= 2 ) {
        if( !menu ) {
            reply_error( "no list menu is open" );
            return wait_result::idle;
        }
        int wanted = -1;
        if( words[1].find_first_not_of( "0123456789" ) == std::string::npos ) {
            wanted = number( 1, 0 );
        } else {
            for( size_t i = 0; i < menu->entries.size() && wanted < 0; ++i ) {
                if( menu->entries[i].enabled &&
                    lcmatch( remove_color_tags( menu->entries[i].txt ), line.substr( 5 ) ) ) {
                    wanted = static_cast<int>( i );
                }
            }
        }
        if( wanted < 0 || wanted >= static_cast<int>( menu->entries.size() ) ) {
            reply_error( "the menu has no such entry" );
            return wait_result::idle;
        }
        if( !menu->entries[wanted].enabled ) {
            reply_error( "that entry is disabled" );
            return wait_result::idle;
        }
        menu->set_selected( wanted );
        if( menu->selected != wanted ) {
            reply_error( "that entry is hidden by the menu's filter" );
            return wait_result::idle;
        }
        if( menu->callback != nullptr ) {
            menu->callback->select( menu );
        }
        running_command cmd;
        cmd.name = name;
        cmd.steps.emplace_back( "CONFIRM" );
        begin( std::move( cmd ) );
    } else if( name == "find" && line.size() > 5 ) {
        if( !context || !context->ctxt->is_registered_action( "DOWN" ) || category() == "DEFAULTMODE" ) {
            reply_error( "there is no list to search here" );
            return wait_result::idle;
        }
        running_command cmd;
        cmd.name = name;
        cmd.wanted = line.substr( 5 );
        begin( std::move( cmd ) );
    } else if( name == "goto" && words.size() >= 3 ) {
        if( !in_game() || category() != "DEFAULTMODE" ) {
            reply_error( "goto only works on the main map" );
            return wait_result::idle;
        }
        avatar &u = get_avatar();
        const tripoint_bub_ms target = u.pos_bub() + tripoint_rel_ms( number( 1, 0 ), number( 2, 0 ), 0 );
        std::string why;
        std::string on_arrival;
        const auto route_to = [&]( const tripoint_bub_ms & to, int near ) {
            return g->safe_route_to( u, to, near, [&why]( const std::string & msg ) {
                why = msg;
            } );
        };
        std::optional<std::vector<tripoint_bub_ms>> route;
        if( u.sees( get_map(), target ) ) {
            route = route_to( target, number( 3, 0 ) );
        } else if( const std::optional<tripoint_bub_ms> closer = seen_tile_toward( target ) ) {
            // As a player would: walk to the edge of what is in sight, then look again.
            route = route_to( *closer, 0 );
            on_arrival = "the destination is out of sight, this is as near as you can see; "
                         "look and go on from here";
        } else {
            why = "the destination is out of sight, and no tile in sight is nearer to it";
        }
        if( !route ) {
            reply_error( why.empty() ? "no route" : why );
            return wait_result::idle;
        }
        running_command cmd;
        cmd.name = name;
        cmd.target = get_map().get_abs( route->empty() ? u.pos_bub() : route->back() );
        cmd.on_arrival = on_arrival;
        begin( std::move( cmd ) );
        if( !route->empty() ) {
            u.set_destination( *route );
        }
    } else {
        reply_error( "unknown command, see doc/AGENT_INTERFACE.md" );
    }
    return wait_result::idle;
}

} // namespace

void init( const std::string &socket_path )
{
    sockaddr_un addr{};
    addr.sun_family = AF_UNIX;
    if( socket_path.size() >= sizeof( addr.sun_path ) ) {
        throw std::runtime_error( "agent socket path is too long: " + socket_path );
    }
    std::strncpy( addr.sun_path, socket_path.c_str(), sizeof( addr.sun_path ) - 1 );
    unlink( socket_path.c_str() );
    listen_fd = socket( AF_UNIX, SOCK_STREAM, 0 );
    if( listen_fd < 0 || bind( listen_fd, reinterpret_cast<sockaddr *>( &addr ), sizeof( addr ) ) != 0 ||
        listen( listen_fd, 1 ) != 0 ) {
        throw std::runtime_error( "cannot listen on agent socket " + socket_path );
    }
    ImAgentTextHook = on_text;
    ImAgentRectHook = on_rect;
}

bool enabled()
{
    return listen_fd >= 0;
}

bool starts_walk()
{
    return running && running->name == "goto" && running->done == 1;
}

wait_result wait_for_command( int inputdelay )
{
    if( running ) {
        // Menus wait in short slices and need a few to draw their new contents.
        if( inputdelay > 0 && running->timeouts < 2 ) {
            ++running->timeouts;
            return wait_result::timeout;
        }
        if( running->name == "goto" && running->done == 0 && in_game() &&
            get_avatar().has_destination() ) {
            // The first step is an action, as after a mouse click; the main loop does the rest.
            const action_id first = get_avatar().get_next_auto_move_direction();
            ++running->done;
            running->timeouts = 0;
            if( first == ACTION_NULL ) {
                get_avatar().clear_destination();
            } else {
                pending_action = action_ident( first );
                has_pending_action = true;
            }
            return wait_result::timeout;
        }
        // The game checks for a key between the steps of a walk; that is no reason to stop it.
        if( running->name == "goto" && running->done < 5000 && in_game() &&
            get_avatar().has_destination() && category() == "DEFAULTMODE" ) {
            running->stopped = reason_to_stop( *running );
            if( running->stopped.empty() ) {
                ++running->done;
                running->timeouts = 0;
                return wait_result::timeout;
            }
            get_avatar().clear_destination();
        }
        if( !running->wanted.empty() ) {
            continue_find( *running );
        } else if( !running->steps.empty() && running->done > 0 && !running->steps_are_keys ) {
            running->stopped = reason_to_stop( *running );
        }
        if( !running->steps.empty() && running->stopped.empty() ) {
            const std::string step = running->steps.front();
            running->steps.pop_front();
            ++running->done;
            running->timeouts = 0;
            if( running->steps_are_keys ) {
                if( push_key && push_key( step ) ) {
                    return wait_result::keys;
                }
                running->stopped = "unknown key " + step;
            } else {
                pending_action = step;
                has_pending_action = true;
                return wait_result::timeout;
            }
        }
        running_command cmd = std::move( *running );
        running.reset();
        if( cmd.target && cmd.stopped.empty() && in_game() && get_avatar().pos_abs() != *cmd.target ) {
            cmd.stopped = "interrupted before arriving, see messages";
        }
        if( cmd.stopped.empty() ) {
            cmd.stopped = cmd.on_arrival;
        }
        reply( [&cmd]( JsonOut & json ) {
            if( !cmd.stopped.empty() ) {
                json.member( "stopped", cmd.stopped );
                json.member( "steps_done", cmd.done );
            }
            write_result( json, "" );
        } );
        return wait_result::idle;
    }
    const std::optional<std::string> line = read_line( 50 );
    if( !line ) {
        // Nobody is waiting: let short waits lapse so the game stays responsive.
        return wait_result::idle;
    }
    try {
        return start_command( *line );
    } catch( const std::logic_error & ) {
        reply_error( "expected a number" );
        return wait_result::idle;
    }
}

bool action_given()
{
    return gave_action;
}

const std::string *take_action()
{
    gave_action = has_pending_action;
    if( !has_pending_action ) {
        return nullptr;
    }
    has_pending_action = false;
    return &pending_action;
}

context_scope::context_scope( input_context &ctxt, const std::string &category,
                              const std::vector<std::string> &actions ) :
    previous( context ), current{ &ctxt, &category, &actions }
{
    context = &current;
}

context_scope::~context_scope()
{
    context = previous;
}

menu_scope::menu_scope( uilist &m ) : previous( menu )
{
    menu = &m;
}

menu_scope::~menu_scope()
{
    menu = previous;
}

void record_window( const catacurses::window &w )
{
    if( !enabled() ) {
        return;
    }
    const cata_cursesport::WINDOW *const win = w.get<cata_cursesport::WINDOW>();
    if( !win ) {
        return;
    }
    if( cells.size() != static_cast<size_t>( TERMY ) ||
        ( !cells.empty() && cells[0].size() != static_cast<size_t>( TERMX ) ) ) {
        cells.assign( TERMY, std::vector<cell>( TERMX ) );
    }
    // The map itself is drawn as tiles on top of these cells, see write_map().
    const bool blank = g && w == g->w_terrain;
    if( blank ) {
        // its own size is in map tiles
        for( int row = std::max( 0, win->pos.y );
             row < std::min( TERMY, win->pos.y + TERRAIN_WINDOW_TERM_HEIGHT ); ++row ) {
            for( int col = std::max( 0, win->pos.x );
                 col < std::min( TERMX, win->pos.x + TERRAIN_WINDOW_TERM_WIDTH ); ++col ) {
                cells[row][col] = cell();
            }
        }
        return;
    }
    for( int y = 0; y < win->height && y < static_cast<int>( win->line.size() ); ++y ) {
        const int row = win->pos.y + y;
        for( int x = 0; x < win->width && x < static_cast<int>( win->line[y].chars.size() ); ++x ) {
            const int col = win->pos.x + x;
            if( row >= 0 && row < TERMY && col >= 0 && col < TERMX ) {
                cell &to = cells[row][col];
                const cata_cursesport::cursecell &from = win->line[y].chars[x];
                to.marked = from.BG != catacurses::black;
                to.ch = from.ch;
                // frames are stored as single bytes, see LINE_XOXO_C
                if( from.ch.size() == 1 ) {
                    const unsigned char c = from.ch[0];
                    if( c == LINE_XOXO_C ) {
                        to.ch = "|";
                    } else if( c == LINE_OXOX_C ) {
                        to.ch = "-";
                    } else if( c >= LINE_XXOO_C && c <= LINE_XXXX_C ) {
                        to.ch = "+";
                    }
                }
            }
        }
    }
}

#else // CATA_AGENT_INTERFACE

void init( const std::string & )
{
    throw std::runtime_error( "the agent interface needs a tiles build on a unix system" );
}

bool enabled()
{
    return false;
}

wait_result wait_for_command( int )
{
    return wait_result::idle;
}

bool action_given()
{
    return false;
}

const std::string *take_action()
{
    return nullptr;
}

context_scope::context_scope( input_context &ctxt, const std::string &category,
                              const std::vector<std::string> &actions ) :
    previous( nullptr ), current{ &ctxt, &category, &actions } {}
context_scope::~context_scope() = default;
menu_scope::menu_scope( uilist & ) : previous( nullptr ) {}
menu_scope::~menu_scope() = default;
void record_window( const catacurses::window & ) {}

#endif // CATA_AGENT_INTERFACE

} // namespace agent
