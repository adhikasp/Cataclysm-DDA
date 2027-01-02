#include "agent_interface.h"

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <climits>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <future>
#include <iostream>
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
#if defined(__GLIBC__)
#include <execinfo.h>
#endif
#include <fcntl.h>
#include <poll.h>
#include <spawn.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

#include "action.h"
#include "activity_actor_definitions.h"
#include "avatar.h"
#include "avatar_action.h"
#include "bodypart.h"
#include "calendar.h"
#include "cata_imgui.h"
#include "catacharset.h"
#include "color.h"
#include "construction.h"
#include "construction_group.h"
#include "coordinates.h"
#include "creature.h"
#include "cursesport.h"
#include "debug.h"
#include "display.h"
#include "effect.h"
#include "faction.h"
#include "fault.h"
#include "field.h"
#include "filesystem.h"
#include "game.h"
#include "inventory.h"
#include "input.h"
#include "input_context.h"
#include "item.h"
#include "item_location.h"
#include "json.h"
#include "line.h"
#include "map.h"
#include "mapdata.h"
#include "map_memory.h"
#include "map_selector.h"
#include "messages.h"
#include "monster.h"
#include "move_mode.h"
#include "mtype.h"
#include "night_light.h"
#include "omdata.h"
#include "options.h"
#include "output.h"
#include "overmap.h"
#include "overmap_ui.h"
#include "overmapbuffer.h"
#include "path_info.h"
#include "pathfinding.h"
#include "player_activity.h"
#include "profession.h"
#include "recipe.h"
#include "recipe_dictionary.h"
#include "requirements.h"
#include "rng.h"
#include "sdltiles.h"
#include "skill.h"
#include "string_formatter.h"
#include "ui_manager.h"
#include "uilist.h"
#include "uistate.h"
#include "units.h"
#include "veh_type.h"
#include "vehicle.h"
#include "vehicle_selector.h"
#include "vpart_position.h"
#include "weather.h"
#include "worldfactory.h"
#include "wound.h"

static const ammotype ammo_battery( "battery" );

static const flag_id json_flag_CANNOT_MOVE( "CANNOT_MOVE" );
static const flag_id json_flag_SKINTIGHT( "SKINTIGHT" );
static const character_modifier_id
character_modifier_move_mode_move_cost_mod( "move_mode_move_cost_mod" );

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
quiet_turns quiet;

#if defined(CATA_AGENT_INTERFACE)

namespace
{

// The text without colours, and with ordinary spaces: names come with hard ones that nobody types.
std::string plain( const std::string &text )
{
    return string_replace( remove_color_tags( text ), "\u00A0", " " );
}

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
    std::string line = string_replace( inbox.substr( 0, eol ), "\u00A0", " " );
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

// What a step costs at a walk, whatever the gait is right now.
double walking_cost( const avatar &u )
{
    return std::max( 1.0, static_cast<double>( u.run_cost( 100 ) ) *
                     u.get_modifier( character_modifier_move_mode_move_cost_mod ) );
}

// Damage per second with this weapon to that kind of monster, its dodging and armor taken off: a point that
// cuts up a zombie slides off the bones of a skeletal dog, and whoever strikes it sees that.
double harm_done( const item &weapon, const monster &mon )
{
    monster like( mon.type->id );
    return weapon.effective_dps( get_avatar(), like );
}

void write_creatures( JsonOut &json )
{
    const avatar &u = get_avatar();
    const item_location wielded = u.get_wielded_item();
    const item bare;
    json.member( "creatures" );
    json.start_array();
    for( const seen_creature &s : seen_creatures() ) {
        const Creature &c = *s.critter;
        json.start_object();
        json.member( "glyph", std::string( 1, s.glyph ) );
        json.member( "name", plain( c.get_name() ) );
        json.member( "attitude", Creature::attitude_raw_string( c.attitude_to( u ) ) );
        json.member( "dist", rl_dist( u.pos_bub(), c.pos_bub() ) );
        write_offset( json, c.pos_bub() - u.pos_bub() );
        // A player sees a health bar and a comparison, not numbers.
        json.member( "health", get_hp_bar( c.hp_percentage(), 100, c.is_monster() ).first );
        if( const monster *const mon = c.as_monster() ) {
            json.member( "speed", plain( monster::speed_description( mon->speed_rating(),
                         mon->has_flag( mon_flag_IMMOBILE ) || mon->has_flag( json_flag_CANNOT_MOVE ),
                         mon->type->speed_desc ) ) );
            // The words stop at "much faster": whoever limps along at a quarter of the pace has to know.
            const bool still = mon->has_flag( mon_flag_IMMOBILE ) || mon->has_flag( json_flag_CANNOT_MOVE );
            const double ours = u.get_speed() * 100.0 / walking_cost( u );
            json.member( "pace", still || ours <= 0 ? 0.0 :
                         std::round( 10.0 * mon->speed_rating() * 100.0 / ours ) / 10.0 );
            json.member( "harm", std::round( 10.0 * harm_done( wielded ? *wielded : bare, *mon ) ) / 10.0 );
        }
        if( const npc *const person = c.as_npc() ) {
            json.member( "person", true );
            json.member( "follows", person->is_player_ally() );
            json.member( "mood", npc_attitude_name( person->get_attitude() ) );
            if( person->in_sleep_state() ) {  // they still "follow", and stay where they lie
                json.member( "asleep", true );
            }
            const item_location held = person->get_wielded_item();
            json.member( "wields", held ? plain( held->tname() ) : "" );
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
                const memorized_tile &seen = u.get_memorized_tile( here.get_abs( p ) );
                const ter_str_id known( seen.get_ter_id() );
                const furn_str_id stood( seen.get_dec_id() );
                if( known.is_valid() && !known.is_null() && !known.is_empty() ) {
                    // Remembered but out of sight.
                    c = ter_glyph( known.obj() );
                    c = c == '.' || c == ',' ? '`' : c;
                    if( c == '`' && stood.is_valid() && !stood.is_null() && stood->movecost < 0 ) {
                        c = 'F';
                    }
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
        json.write( m.first + " " + plain( m.second ) );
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
        json.write( plain( now[i].second ) );
    }
    json.end_array();
    old = now;
}

void write_status( JsonOut &json )
{
    avatar &u = get_avatar();
    const auto text = []( const std::pair<std::string, nc_color> &p ) {
        return plain( p.first );
    };
    json.member( "date", display::date_string() );
    json.member( "time", display::time_string( u ) );
    // known without a watch too: the message log tells how long ago each thing was
    json.member( "since_start", to_seconds<int>( calendar::turn - calendar::start_of_game ) );
    // from first to last light, in hours: what anyone knows of the season
    json.member( "daylight", std::vector<double> {
        hour_of_day<double>( daylight_time( calendar::turn ) ), hour_of_day<double>( night_time( calendar::turn ) )
    } );
    json.member( "weather", text( display::weather_text_color( u ) ) );
    json.member( "light", get_light_level( u.fine_detail_vision_mod() ).first );
    json.member( "lit_at_night", is_lit_at_night( u, u.pos_bub() ) );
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
    json.member( "can_run", u.can_run() );
    // The focus shown in the sidebar and where it is heading, and why, as the morale screen tells it.
    json.member( "focus", u.get_focus() );
    json.member( "focus_heads_for", u.calc_focus_equilibrium() );
    json.member( "morale", u.get_morale_level() );
    json.member( "morale_reasons" );
    json.start_object();
    std::map<std::string, int> reasons;
    for( const std::pair<std::string, int> &reason : u.get_morale_reasons() ) {
        reasons[plain( reason.first )] += reason.second;
    }
    for( const std::pair<const std::string, int> &reason : reasons ) {
        json.member( reason.first, reason.second );
    }
    json.end_object();
    // As on the skills screen: 2.35 is level 2 and 35% of the way to 3.
    json.member( "skills" );
    json.start_object();
    for( const Skill *skill : Skill::get_skills_sorted_by( []( const Skill & a, const Skill & b ) {
    return a.name() < b.name();
    } ) ) {
        const SkillLevel &level = u.get_skill_level_object( skill->ident() );
        if( !skill->obsolete() && ( level.level() > 0 || level.exercise() > 0 ) ) {
            json.member( skill->name(), level.level() + std::min( level.exercise(), 99 ) / 100.0 );
        }
    }
    json.end_object();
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
    json.member( "weight_feeling", text( display::weight_text_color( u ) ) );
    json.member( "carry", text( display::carry_weight_text_color( u ) ) );
    json.member( "move_mode", u.current_movement_mode()->name() );
    const item_location weapon = u.get_wielded_item();
    json.member( "wielding", weapon ? plain( weapon->tname() ) : "nothing" );
    if( weapon && weapon->reach_range( u ).first > 1 ) {
        json.member( "reach", weapon->reach_range( u ).first );
    }
    if( u.in_vehicle ) {
        if( const optional_vpart_position vp = get_map().veh_at( u.pos_bub() ) ) {
            const vehicle &veh = vp->vehicle();
            json.member( "vehicle" );
            json.start_object();
            json.member( "name", veh.name );
            json.member( "at_wheel", u.controlling_vehicle );
            json.member( "engine_on", veh.engine_on );
            json.member( "speed", veh.velocity / 100 );
            json.end_object();
        }
    }
    json.member( "effects" );
    json.start_array();
    for( const std::reference_wrapper<const effect> &e : u.get_effects() ) {
        const std::string name = plain( e.get().disp_name() );
        if( !name.empty() ) {
            json.write( name );
        }
    }
    json.end_array();
    // The body window lists these. The bleeding ones kill when nothing is done about them.
    json.member( "wounds" );
    json.start_array();
    for( const bodypart_id &bp : u.get_all_body_parts() ) {
        for( const wound &wd : u.wounds_on( bp ) ) {
            json.start_object();
            json.member( "part", body_part_name( bp ) );
            json.member( "name", wd.type->get_name() );
            if( wd.type->is_bleeding_wound() ) {
                json.member( "bleeding", true );
            }
            json.member( "can_treat", wd.is_fixable() );
            json.end_object();
        }
    }
    json.end_array();
    if( u.activity ) {
        json.member( "activity", u.activity.id().str() );
    }
    json.member( "safe_mode_stopped", g->safe_mode == SAFE_MODE_STOP );
}

// The items lying on a tile or in the cargo space of a vehicle there.
std::vector<item_location> items_at( const tripoint_bub_ms &p )
{
    map &here = get_map();
    std::vector<item_location> result;
    for( item &it : here.i_at( p ) ) {
        result.emplace_back( map_cursor( p ), &it );
    }
    if( const std::optional<vpart_reference> cargo = here.veh_at( p ).cargo() ) {
        vehicle &veh = cargo->vehicle();
        for( item &it : veh.get_items( cargo->part() ) ) {
            result.emplace_back( vehicle_cursor( veh, static_cast<std::ptrdiff_t>( cargo->part_index() ) ),
                                 &it );
        }
    }
    return result;
}

// Everything worth walking to: item piles, furniture, doors, stairs, vehicles.
// With a filter, only what has that text in its name.
// "nail" for a handful of nails says too little: how many, or how much of a liquid.
std::string name_with_volume( const item &it )
{
    const std::string name = plain( it.tname() );
    return it.made_of( phase_id::LIQUID ) && it.count_by_charges() ?
           string_format( "%s [%.2f L]", name, units::to_milliliter<double>( it.volume() ) / 1000 ) : name;
}

// What a toolbox or a kit holds, packs inside packs too: its own name tells only the first kind of thing.
void add_contents( const item &it, std::vector<std::string> &names )
{
    const std::list<const item *> inside = it.all_items_container_top();
    if( inside.size() > 1 ) {  // a single one is in the name
        std::map<std::string, int> found;
        for( const item *in : inside ) {
            found[name_with_volume( *in )] += in->made_of( phase_id::LIQUID ) ? 1 : in->count();
        }
        for( const auto &[name, count] : found ) {
            names.push_back( count > 1 ? string_format( "%d x %s", count, name ) : name );
        }
    }
    for( const item *in : inside ) {
        add_contents( *in, names );
    }
}

bool knows_tile( const tripoint_bub_ms &p );

// Where the known floor of a building ends in something not yet looked at: a dark corner, the room
// behind an open door. Nearest first, a few tiles apart. Only from what was seen or is remembered.
void write_unexplored( JsonOut &json, int radius )
{
    map &here = get_map();
    avatar &u = get_avatar();
    const auto known_ter = [&]( const tripoint_bub_ms & p ) {
        return u.sees( here, p ) ? here.ter( p ) :
               ter_id( ter_str_id( u.get_memorized_tile( here.get_abs( p ) ).get_ter_id() ) );
    };
    std::vector<tripoint_bub_ms> found;
    std::vector<tripoint_bub_ms> points;
    for( const tripoint_bub_ms &p : here.points_in_radius( u.pos_bub(), radius ) ) {
        points.push_back( p );
    }
    std::stable_sort( points.begin(), points.end(), [&u]( const auto & a, const auto & b ) {
        return rl_dist( u.pos_bub(), a ) < rl_dist( u.pos_bub(), b );
    } );
    json.member( "unexplored" );
    json.start_array();
    for( const tripoint_bub_ms &p : points ) {
        if( found.size() >= 12 ) {
            break;
        }
        if( !knows_tile( p ) || here.is_outside( p ) || known_ter( p )->movecost == 0 ||
        std::any_of( found.begin(), found.end(), [&p]( const tripoint_bub_ms & f ) {
        return rl_dist( f, p ) < 3;
        } ) ) {
            continue;
        }
        const tripoint_range<tripoint_bub_ms> around = here.points_in_radius( p, 1 );
        if( std::all_of( around.begin(), around.end(), knows_tile ) ) {
            continue;
        }
        found.push_back( p );
        json.start_object();
        write_offset( json, p - u.pos_bub() );
        json.end_object();
    }
    json.end_array();
}

// A bush, tree or flower with something to pick now, or underbrush to search.
bool can_forage( const tripoint_bub_ms &p )
{
    static const ter_str_id ter_t_underbrush( "t_underbrush" );
    const map &here = get_map();
    return here.is_harvestable( p ) || here.ter( p ) == ter_t_underbrush;
}

void write_surroundings( JsonOut &json, int radius, const std::string &filter )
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

    json.member( "center", u.pos_abs() );
    json.member( "items" );
    json.start_array();
    for( const tripoint_bub_ms &p : points ) {
        const bool cargo = here.veh_at( p ).cargo().has_value();
        if( !here.sees_some_items( p, u ) && !( cargo && here.accessible_items( p ) ) ) {
            continue;
        }
        std::vector<std::pair<std::string, int>> names;
        std::vector<std::string> packed;
        const bool beside = rl_dist( u.pos_bub(), p ) <= 1;
        for( const item_location &it : items_at( p ) ) {
            const std::string name = name_with_volume( *it );
            const int count = it->made_of( phase_id::LIQUID ) ? 1 : it->count();
            std::vector<std::string> holds;
            if( beside && !it->is_corpse() ) {
                add_contents( *it, holds );
            }
            if( !filter.empty() && !lcmatch( name, filter ) ) {
                holds.erase( std::remove_if( holds.begin(), holds.end(), [&filter]( const std::string & h ) {
                    return !lcmatch( h, filter );
                } ), holds.end() );
                if( holds.empty() ) {
                    continue;
                }
            }
            packed.insert( packed.end(), holds.begin(), holds.end() );
            const auto same = std::find_if( names.begin(), names.end(), [&name]( const auto & n ) {
                return n.first == name;
            } );
            if( same == names.end() ) {
                names.emplace_back( name, count );
            } else {
                same->second += count;
            }
        }
        if( names.empty() ) {
            continue;
        }
        json.start_object();
        write_offset( json, p - u.pos_bub() );
        json.member( "on", here.name( p ) );
        json.member( "names" );
        json.start_array();
        for( const std::pair<std::string, int> &n : names ) {
            json.write( n.second > 1 ? string_format( "%d x %s", n.second, n.first ) : n.first );
        }
        json.end_array();
        // next to it one can go through the pockets of the dead
        if( beside ) {
            json.member( "packed", packed );
            json.member( "inside" );
            json.start_array();
            for( const item_location &it : items_at( p ) ) {
                if( it->is_corpse() ) {
                    for( const item *inside : it->all_items_container_top() ) {
                        json.write( name_with_volume( *inside ) );
                    }
                }
            }
            json.end_array();
        }
        json.end_object();
    }
    json.end_array();

    json.member( "features" );
    json.start_array();
    std::map<std::string, int> listed;
    // Fire, smoke, acid and the like come first. Harmless stains would only be noise.
    for( const tripoint_bub_ms &p : points ) {
        for( const auto &[type, entry] : here.field_at( p ) ) {
            const std::string name = entry.name();
            if( !entry.is_field_alive() || !entry.is_dangerous() || name.empty() ||
                ( !filter.empty() && !lcmatch( name, filter ) ) || ++listed[name] > 3 ) {
                continue;
            }
            json.start_object();
            json.member( "name", "DANGER: " + name );
            write_offset( json, p - u.pos_bub() );
            json.end_object();
        }
    }
    std::set<const vehicle *> vehicles;
    for( const tripoint_bub_ms &p : points ) {
        std::string name;
        bool fence = false;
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
            // on the map it looks like a wall; asked for, all of it, to find a place where it can be climbed
            fence = !filter.empty() && here.has_flag( ter_furn_flag::TFLAG_CLIMBABLE, p );
            if( glyph != '+' && glyph != '\'' && glyph != '<' && glyph != '>' && glyph != '"' &&
                !fence && !can_forage( p ) &&
                // asked for by name, also what is plain on the map: young trees for firewood
                ( filter.empty() || !lcmatch( t.name(), filter ) ) ) {
                continue;
            }
            name = t.name();
        }
        if( !filter.empty() && !lcmatch( name, filter ) ) {
            continue;
        }
        // The nearest three of each kind are enough to act on.
        if( ++listed[name] > 3 && !fence ) {
            continue;
        }
        json.start_object();
        json.member( "name", name );
        write_offset( json, p - u.pos_bub() );
        json.end_object();
    }
    json.end_array();
}

// Where trips start: from a basement that is the ground above it, whose map is the one of use.
tripoint_abs_omt pos_above_ground()
{
    const tripoint_abs_omt p = get_avatar().pos_abs_omt();
    return tripoint_abs_omt( p.xy(), std::max( p.z(), 0 ) );
}

void write_overmap( JsonOut &json, int radius )
{
    const tripoint_abs_omt center = pos_above_ground();
    json.member( "place", display::current_position_text( center ) );
    json.member( "overmap" );
    json.start_array();
    std::map<std::string, std::pair<int, tripoint_rel_omt>> places;
    std::vector<std::pair<std::string, tripoint_rel_omt>> buildings;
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
                if( name != "field" && !lcmatch( name, "forest" ) && !lcmatch( name, "road" ) ) {
                    buildings.emplace_back( name, d );
                }
            }
        }
        json.write( row );
    }
    json.end_array();
    // every one of them, where "nearest" has one of each kind
    json.member( "places" );
    json.start_array();
    for( const auto &[name, d] : buildings ) {
        json.start_array();
        json.write( name );
        json.write( d.x() );
        json.write( d.y() );
        json.end_array();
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
talk_scope *talk = nullptr;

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
        // A closed door counts: the walk opens it.
        const bool can_enter = here.passable( p ) || ( here.has_flag( ter_furn_flag::TFLAG_DOOR, p ) &&
                               here.open_door( u, p, !here.is_outside( u.pos_bub() ), true ) );
        if( dist < best_dist && can_enter && !g->is_dangerous_tile( p ) && u.sees( here, p ) ) {
            best = p;
            best_dist = dist;
        }
    }
    return best;
}

// Under a roof, doors and windows included, but not the strip along the outer wall, which the game calls inside too.
bool under_roof( const tripoint_bub_ms &p )
{
    const map &here = get_map();
    return !here.is_outside( p ) && ( here.has_flag_ter( ter_furn_flag::TFLAG_INDOORS, p ) ||
                                      here.has_flag_ter( ter_furn_flag::TFLAG_SUPPORTS_ROOF, p ) );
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
    // With how far away they were.
    std::map<const Creature *, int> hostiles;
    // For travel: the companions who set out with him, and how far off they may be before it stops.
    std::map<character_id, int> party;
    std::string category;
    tripoint_abs_ms pos;
    bool moving = false;
    // Walk on through what only slows, and say yes when the game asks about it.
    bool wades = false;
    int steps_in_place = 0;
    std::optional<tripoint_abs_ms> target;
    // For goto: said on arrival, when the walk could only go part of the way.
    std::string on_arrival;
    // For travel: the map tile to end up in.
    std::optional<tripoint_abs_omt> target_omt;
    // Said with the result, without calling it a stop.
    std::string note;
    // Food and ripe plants passed on a walk, by place.
    std::map<tripoint_abs_ms, std::string> noticed;
    std::optional<tripoint_abs_ms> noticed_from;
    // For find: the text wanted, and what was selected at first.
    std::string wanted;
    std::vector<std::pair<int, std::string>> first_selected;
};
std::optional<running_command> running;
std::string pending_action;
bool has_pending_action = false;
bool gave_action = false;

bool only_sludge( const tripoint_bub_ms &p )
{
    const field_entry *const sludge = get_map().field_at( p ).find_field( fd_sludge );
    const std::vector<std::string> dangers = g->get_dangerous_tile( p, 2 );
    return sludge && dangers.size() == 1 && dangers.front() == sludge->name();
}

// What lies on the only way from @p from to @p to and goes away by itself, such as acid or smoke, as " (acid splatter at
// @1,2 lies in the way, and fades by itself)". Empty if there is no such thing in sight, or if something else is in the way too.
std::string fades_in_the_way( const tripoint_bub_ms &from, const pathfinding_target &to,
                              const std::function<bool( const tripoint_bub_ms & )> &keeps_out )
{
    map &here = get_map();
    const avatar &u = get_avatar();
    const auto fading = [&]( const tripoint_bub_ms & p ) {
        std::string name;
        if( !u.sees( here, p ) ) {
            return name;
        }
        const std::vector<std::string> dangers = g->get_dangerous_tile( p, 2 );
        for( const auto &[type, entry] : here.field_at( p ) ) {
            if( dangers.size() == 1 && dangers.front() == entry.name() && type->half_life > 0_turns &&
                !type->has_fire ) {
                name = entry.name();
            }
        }
        return name;
    };
    for( const tripoint_bub_ms &p : here.route( from, to, u.get_pathfinding_settings(),
    [&]( const tripoint_bub_ms & p ) {
    return keeps_out( p ) || ( g->is_dangerous_tile( p ) && fading( p ).empty() );
    } ) ) {
        if( g->is_dangerous_tile( p ) ) {
            const tripoint_abs_ms at = here.get_abs( p );
            return string_format( " (%s at @%d,%d lies in the way, and fades by itself)", fading( p ), at.x(),
                                  at.y() );
        }
    }
    return "";
}

std::map<const Creature *, int> visible_hostiles()
{
    std::map<const Creature *, int> result;
    for( const seen_creature &s : seen_creatures() ) {
        if( is_hostile( *s.critter ) ) {
            result[s.critter] = rl_dist( s.critter->pos_abs(), get_avatar().pos_abs() );
        }
    }
    return result;
}

std::string category()
{
    if( !context ) {
        return "";
    }
    // "Light where?" and the like borrow the main map's category: there a step would answer the question.
    if( *context->category == "DEFAULTMODE" && !context->ctxt->is_registered_action( "smash" ) ) {
        return "DIRECTION";
    }
    return *context->category;
}

void write_input( JsonOut &json )
{
    json.member( "category", category() );
    if( menu ) {
        json.member( "menu" );
        json.start_object();
        json.member( "title", plain( menu->title.empty() ? menu->text : menu->title ) );
        json.member( "entries" );
        json.start_array();
        for( size_t i = 0; i < menu->entries.size(); ++i ) {
            const uilist_entry &e = menu->entries[i];
            json.write( string_format( "%s%d: %s%s%s", static_cast<int>( i ) == menu->selected ? "> " : "",
                                       static_cast<int>( i ), plain( e.txt ),
                                       e.ctxt.empty() ? "" : "  | " + plain( e.ctxt ),
                                       e.enabled ? "" : "  (disabled)" ) );
        }
        json.end_array();
        json.end_object();
    }
    if( talk ) {
        json.member( "talk" );
        json.start_object();
        json.member( "with", plain( talk->with ) );
        json.member( "looks", plain( talk->looks ) );
        json.member( "opinion", plain( talk->opinion ) );
        json.member( "said", plain( talk->said ) );
        json.member( "answers" );
        json.start_array();
        for( const talk_scope::answer &a : talk->answers ) {
            json.write( plain( a.text ) + ( a.enabled ? "" : "  (disabled)" ) );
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

// ------------------------------------------------------------------ filming

// A picture every so often of game time, whatever goes on meanwhile, for a film of a whole day.
struct filming {
    std::string dir; // empty: off
    int count = 0;
    time_point due = calendar::before_time_starts;
};
filming film;

// Seldom while asleep, where nothing moves, and nearly every turn of a fight.
time_duration until_next_frame( bool enemies )
{
    return get_avatar().in_sleep_state() ? 5_minutes : enemies ? 2_seconds : 20_seconds;
}

void film_frame()
{
    avatar &u = get_avatar();
    map &m = get_map();
    // The quiet turns leave out what only the screen needs.
    m.build_map_cache( m.get_abs_sub().z(), true );
    g->wait_popup_reset();
    ui_manager::redraw();
    const std::vector<Creature *> seen = u.get_visible_creatures( 60 );
    const int enemies = std::count_if( seen.begin(), seen.end(), []( const Creature * c ) {
        return is_hostile( *c );
    } );
    film.due = calendar::turn + until_next_frame( enemies > 0 );
    const std::string name = string_format( "%06d.jpg", film.count );
    if( !save_screenshot( film.dir + "/" + name ) ) {
        return;
    }
    ++film.count;
    std::ofstream out( film.dir + "/frames.jsonl", std::ios::app );
    JsonOut json( out );
    json.start_object();
    json.member( "frame", name );
    json.member( "at", std::chrono::duration<double>(
                     std::chrono::system_clock::now().time_since_epoch() ).count() );
    json.member( "enemies", enemies );
    json.member( "asleep", u.in_sleep_state() );
    if( u.activity ) {
        json.member( "doing", u.activity.get_verb().translated() );
    }
    write_status( json );
    write_messages( json, 3 );
    json.end_object();
    out << "\n";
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

// Between the steps of a walk: what there is to eat in plain sight, as anyone walking by would notice it.
void notice( running_command &cmd )
{
    map &here = get_map();
    avatar &u = get_avatar();
    // Every few steps are enough: the view reaches much further.
    if( cmd.noticed_from && rl_dist( *cmd.noticed_from, u.pos_abs() ) < 4 ) {
        return;
    }
    cmd.noticed_from = u.pos_abs();
    for( const tripoint_bub_ms &p : here.points_in_radius( u.pos_bub(), 14 ) ) {
        const tripoint_abs_ms at = here.get_abs( p );
        if( cmd.noticed.size() >= 40 ) {
            return;
        }
        if( cmd.noticed.count( at ) ) {
            continue;
        }
        const bool ripe = here.is_harvestable( p );
        const bool items = here.has_items( p );
        if( ( !ripe && !items ) || !u.sees( here, p ) ) {
            continue;
        }
        if( items && here.sees_some_items( p, u ) ) {
            for( const item_location &it : items_at( p ) ) {
                if( it->is_food() && !it->rotten() && it->tname().find( "tainted" ) == std::string::npos &&
                    it->get_comestible()->has_calories() ) {
                    cmd.noticed[at] = name_with_volume( *it );
                    break;
                }
            }
        }
        if( ripe && !cmd.noticed.count( at ) ) {
            cmd.noticed[at] = here.has_furn( p ) ? here.furnname( p ) : here.tername( p );
        }
    }
}

// One seen from afar is not forgotten: again at two thirds of the distance.
bool much_nearer( const int dist, const int before )
{
    return dist <= 24 && dist * 3 <= before * 2;
}

std::string now_near( const Creature &c, const int dist )
{
    return string_format( "a hostile is now %d m away: %s", dist, plain( c.get_name() ) );
}

// Who comes along, be it on the cellar stairs still, and how far they may drop back. One who is well behind already, as after
// a dash past an enemy, gets ten metres more: it stops again further on, and not at its first step. One on guard or asleep stays.
std::map<character_id, int> walking_party()
{
    std::map<character_id, int> result;
    const tripoint_abs_ms pos = get_avatar().pos_abs();
    for( const npc &person : g->all_npcs() ) {
        const int dist = rl_dist( person.pos_abs(), pos );
        if( person.is_player_ally() && person.is_walking_with() && !person.in_sleep_state() &&
            std::abs( person.posz() - pos.z() ) <= 1 && dist <= 60 ) {
            result.emplace( person.getID(), std::max( 15, dist + 10 ) );
        }
    }
    return result;
}

// Companions lose the way once they see him no more, and a wood hides him ten steps off: for hours of walking nobody would
// notice. Said once for each of them on one walk, with the place, as he looks back in time.
std::string falls_behind( running_command &cmd )
{
    const tripoint_abs_ms pos = get_avatar().pos_abs();
    for( auto it = cmd.party.begin(); it != cmd.party.end(); ++it ) {
        const npc *const person = g->find_npc( it->first );
        if( !person || person->is_dead() || rl_dist( person->pos_abs(), pos ) <= it->second ) {
            continue;
        }
        const tripoint_abs_ms at = person->pos_abs();
        cmd.party.erase( it );
        return string_format( "%s falls behind, %d m away at @%d,%d,%d", plain( person->get_name() ),
                              rl_dist( at, pos ), at.x(), at.y(), at.z() );
    }
    return "";
}

// A walk asks for no command until it ends, so each turn: whether it hurts, whether one has come into view
// close by, and whether one it knows of has come much nearer.
void watch_the_way( running_command &cmd )
{
    avatar &u = get_avatar();
    if( u.in_vehicle || !cmd.stopped.empty() || ( cmd.name == "goto" && !u.has_destination() ) ) {
        return;
    }
    if( cmd.name == "goto" && total_hp() < cmd.hp ) {
        cmd.stopped = "you were hurt";
    }
    for( const auto &[c, dist] : visible_hostiles() ) {
        if( !cmd.stopped.empty() ) {
            break;
        }
        const auto [known, is_new] = cmd.hostiles.emplace( c, dist );
        if( is_new && dist <= 24 ) {
            cmd.stopped = "a new hostile came into view: " + plain( c->get_name() );
        } else if( much_nearer( dist, known->second ) ) {
            cmd.stopped = now_near( *c, dist );
        }
    }
    if( cmd.stopped.empty() ) {
        cmd.stopped = falls_behind( cmd );
    }
    if( !cmd.stopped.empty() ) {
        u.omt_path.clear();
        u.cancel_activity();
        u.clear_destination();
    }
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
    for( const auto &[c, dist] : visible_hostiles() ) {
        const auto known = cmd.hostiles.find( c );
        if( known == cmd.hostiles.end() ) {
            return "a new hostile came into view: " + plain( c->get_name() );
        }
        if( ( cmd.moving || cmd.target || cmd.target_omt ) && much_nearer( dist, known->second ) ) {
            return now_near( *c, dist );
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

// The line without its first words, for text arguments.
std::string rest_of_line( const std::string &line, size_t skip )
{
    size_t at = line.find_first_not_of( ' ' );
    for( size_t i = 0; i < skip && at != std::string::npos; ++i ) {
        at = line.find_first_not_of( ' ', line.find( ' ', at ) );
    }
    return at == std::string::npos ? "" : line.substr( at );
}

// A tile given as an offset from the character, "3 -2", or as a position, "@1401,1236".
// Moves @p i past it.
tripoint_bub_ms tile_argument( const std::vector<std::string> &words, size_t &i )
{
    const avatar &u = get_avatar();
    if( i < words.size() && words[i][0] == '@' ) {
        const std::string &w = words[i++];
        const size_t comma = w.find( ',' );
        if( comma == std::string::npos ) {
            throw std::invalid_argument( w );
        }
        return get_map().get_bub( tripoint_abs_ms( std::stoi( w.substr( 1, comma - 1 ) ),
                                  std::stoi( w.substr( comma + 1 ) ), u.posz() ) );
    }
    if( i + 1 >= words.size() ) {
        throw std::invalid_argument( "tile" );
    }
    const int dx = std::stoi( words[i++] );
    const int dy = std::stoi( words[i++] );
    return u.pos_bub() + tripoint_rel_ms( dx, dy, 0 );
}

// Has the main loop call @p job next, outside of the input wait, where it may open menus.
wait_result begin_job( running_command cmd, const std::function<void()> &job )
{
    begin( std::move( cmd ) );
    uistate.open_menu = job;
    // No such action: it only ends the wait for input.
    pending_action = "AGENT_JOB";
    has_pending_action = true;
    return wait_result::timeout;
}

std::string plain_name( const item &it )
{
    std::string name = plain( it.tname() );
    const item *const mag = it.is_magazine() ? &it : it.magazine_current();
    if( it.is_gun() || it.is_magazine() ) {
        const itype *const ammo = mag ? mag->ammo_data() : it.ammo_data();
        const int capacity = ammo && ammo->ammo ? ( mag ? *mag : it ).ammo_capacity( ammo->ammo->type ) : 0;
        name += capacity > 0 ? string_format( " [%d/%d rounds]", it.ammo_remaining(), capacity ) :
                string_format( " [%d rounds]", it.ammo_remaining() );
    }
    return name;
}

// "2 x rag, backpack (rope, 3 x nail)"
std::string list_items( const std::list<const item *> &items )
{
    std::vector<std::pair<std::string, int>> names;
    for( const item *it : items ) {
        // How full a magazine is decides which of two to load. Of a battery the device tells it.
        std::string name = it->is_gun() || ( it->is_magazine() && !it->ammo_types().count( ammo_battery ) ) ?
                           plain_name( *it ) : name_with_volume( *it );
        const int count = it->made_of( phase_id::LIQUID ) ? 1 : it->count();
        const std::list<const item *> inside = it->all_items_container_top();
        if( inside.size() > 1 ) {
            name += " (" + list_items( inside ) + ")";
        }
        const auto same = std::find_if( names.begin(), names.end(), [&name]( const auto & n ) {
            return n.first == name;
        } );
        if( same == names.end() ) {
            names.emplace_back( name, count );
        } else {
            same->second += count;
        }
    }
    std::string result;
    for( const std::pair<std::string, int> &n : names ) {
        result += ( result.empty() ? "" : ", " ) +
                  ( n.second > 1 ? string_format( "%d x %s", n.second, n.first ) : n.first );
    }
    return result;
}

void write_inventory( JsonOut &json )
{
    avatar &u = get_avatar();
    json.member( "weight", string_format( "%.1f of %.1f kg",
                                          units::to_gram<double>( u.weight_carried() ) / 1000,
                                          units::to_gram<double>( u.weight_capacity() ) / 1000 ) );
    json.member( "inventory" );
    json.start_array();
    const auto write_item = [&json]( const std::string & how, const item & it ) {
        const double room = units::to_milliliter<double>( it.get_volume_capacity() ) / 1000;
        std::string text = how + plain_name( it );
        if( room > 0 ) {
            text += string_format( " [%.1f of %.1f L]",
                                   units::to_milliliter<double>( it.get_contents_volume() ) / 1000, room );
        }
        const std::string inside = list_items( it.all_items_container_top() );
        json.write( inside.empty() ? text : text + ": " + inside );
    };
    if( const item_location wielded = u.get_wielded_item() ) {
        write_item( "wielding ", *wielded );
    }
    for( const item_location &worn : u.worn.top_items_loc( u ) ) {
        write_item( "", *worn );
    }
    json.end_array();
}

// Who is being played, as the character screen names it. An agent that plays several keeps its notes and its
// settings by this.
void write_who( JsonOut &json )
{
    const avatar &u = get_avatar();
    json.member( "name", u.name );
    json.member( "world", world_generator->active_world->world_name );
    json.member( "sex", u.male ? "male" : "female" );
    if( u.prof != nullptr ) {
        json.member( "profession", u.prof->gender_appropriate_name( u.male ) );
    }
    std::vector<std::string> traits;
    for( const trait_id &t : u.get_mutations( false ) ) {
        if( !t->vanity ) { // the color of the eyes decides nothing
            traits.push_back( plain( u.mutation_name( t ) ) );
        }
    }
    std::sort( traits.begin(), traits.end() );
    json.member( "traits", traits );
}

// What the item screens tell of each thing: how heavy it is and how much room it takes, for what is carried
// and for what lies within reach. "fits": a pocket has room for it.
void write_weights( JsonOut &json )
{
    avatar &u = get_avatar();
    json.member( "carried_kg", units::to_gram<double>( u.weight_carried() ) / 1000 );
    json.member( "capacity_kg", units::to_gram<double>( u.weight_capacity() ) / 1000 );
    json.member( "room_l", units::to_milliliter<double>( u.free_space() ) / 1000 );
    struct lot {
        int count = 0;
        double grams = 0;
        double milliliters = 0;
        bool fits = true;
    };
    std::map<std::pair<std::string, std::string>, lot> lots;
    const auto add = [&]( const std::string & where, const item & it, bool fits ) {
        lot &l = lots[ { where, plain_name( it ) } ];
        l.count += it.count();
        l.grams += units::to_gram<double>( it.weight() );
        l.milliliters += units::to_milliliter<double>( it.volume() );
        l.fits = l.fits && fits;
    };
    if( const item_location wielded = u.get_wielded_item() ) {
        add( "wielded", *wielded, true );
    }
    for( const item_location &worn : u.worn.top_items_loc( u ) ) {
        for( const item *it : worn->all_items_container_top() ) {
            const item_pocket *pocket = worn->contained_where( *it );
            if( !pocket || pocket->is_type( pocket_type::CONTAINER ) ) {
                add( "carried", *it, true );
            }
        }
    }
    for( const tripoint_bub_ms &p : get_map().points_in_radius( u.pos_bub(), 1 ) ) {
        for( const item_location &loc : items_at( p ) ) {
            if( !loc->made_of( phase_id::LIQUID ) ) {
                add( "near", *loc, u.can_stash( *loc ) );
            }
        }
    }
    json.member( "things" );
    json.start_array();
    for( const auto &[key, l] : lots ) {
        json.start_object();
        json.member( "where", key.first );
        json.member( "name", key.second );
        json.member( "count", l.count );
        json.member( "kg", std::round( l.grams ) / 1000 );
        json.member( "l", std::round( l.milliliters ) / 1000 );
        if( !l.fits ) {
            json.member( "fits", false );
        }
        json.end_object();
    }
    json.end_array();
}

// What the character sheet and the item screens tell about fighting: what hinders, and how good each weapon is.
void write_gear( JsonOut &json )
{
    avatar &u = get_avatar();
    json.member( "encumbrance" );
    json.start_object();
    for( const bodypart_id &bp : u.get_all_body_parts() ) {
        if( const int amount = u.encumb( bp ) ) {
            json.member( body_part_name( bp ), amount );
        }
    }
    json.end_object();
    json.member( "worn" );
    json.start_array();
    for( const item_location &worn : u.worn.top_items_loc( u ) ) {
        json.write( string_format( "%s: encumbrance %d, %.1f kg", plain_name( *worn ),
                                   worn->get_avg_encumber( u ), units::to_gram<double>( worn->weight() ) / 1000 ) );
    }
    json.end_array();
    const monster *nearest = nullptr;
    for( const seen_creature &s : seen_creatures() ) {
        const monster *const mon = s.critter->as_monster();
        if( mon && mon->attitude_to( u ) == Creature::Attitude::HOSTILE &&
            ( !nearest || rl_dist( u.pos_bub(), mon->pos_bub() ) < rl_dist( u.pos_bub(), nearest->pos_bub() ) ) ) {
            nearest = mon;
        }
    }
    std::map<std::string, std::pair<double, std::string>> weapons;
    const auto rate = [&]( const item & it, const std::string & where ) {
        const std::map<std::string, double> dps = it.dps( true, false );
        double best = 0;
        std::string text;
        for( const std::pair<const std::string, double> &d : dps ) {
            best = std::max( best, d.second );
            text += string_format( "%s %.1f, ", d.first, d.second );
        }
        if( nearest ) {
            text += string_format( "against the %s here %.1f, ", plain( nearest->get_name() ),
                                   harm_done( it, *nearest ) );
        }
        const std::string name = plain_name( it );
        // weak from pain, no weapon at all reaches 3, and the best of them is still better than a fist
        if( best < std::min( 3.0, 0.4 * u.get_str() ) || weapons.count( name ) ) {
            return;
        }
        weapons[name] = { best, string_format( "%s (%s): damage per second %s%d moves, %.1f%% of stamina per blow%s",
                                               name, where, text, it.attack_time( u ),
                                               -100.0 * u.get_total_melee_stamina_cost( &it ) / u.get_stamina_max(),
                                               it.reach_range( u ).second > 1 ? ", reaches 2 m" : "" )
                        };
    };
    if( const item_location wielded = u.get_wielded_item() ) {
        rate( *wielded, "wielded" );
    }
    // with what is in the pockets of what is worn
    u.visit_items( [&rate]( const item_location & it ) {
        rate( *it, "carried" );
        return VisitResponse::NEXT;
    } );
    for( const tripoint_bub_ms &p : get_map().points_in_radius( u.pos_bub(), PICKUP_RANGE ) ) {
        if( u.sees( get_map(), p ) || square_dist( p, u.pos_bub() ) <= 1 ) {
            for( const item_location &loc : items_at( p ) ) {
                rate( *loc, "nearby" );
            }
        }
    }
    std::vector<std::pair<double, std::string>> sorted;
    for( const auto &w : weapons ) {
        sorted.push_back( w.second );
    }
    std::sort( sorted.rbegin(), sorted.rend() );
    json.member( "weapons" );
    json.start_array();
    for( size_t i = 0; i < sorted.size() && i < 15; i++ ) {
        json.write( sorted[i].second );
    }
    json.end_array();
}

// Cuts "2 " off "2 hammer" and returns 2; 0 without a count. The 3 of "3 L glass jar" is part of the name.
int leading_count( std::string &name )
{
    const size_t space = name.find( ' ' );
    if( space == std::string::npos || space == 0 || space > 4 ||
        name.find_first_not_of( "0123456789" ) != space || name.substr( space, 3 ) == " L " ) {
        return 0;
    }
    const int count = std::stoi( name.substr( 0, space ) );
    name = trim( name.substr( space ) );
    return count;
}

// The game picks up nothing of these, and does not say so: the player answered once that they never steal from them.
bool left_to_its_owner( const item &it )
{
    const avatar &u = get_avatar();
    // what was put down on their land within the hour is still ours
    const bool just_put_down = it.has_var( "Forfeited_at" ) && it.get_old_owner() == u.get_faction_id() &&
                               calendar::turn - time_point::from_turn( it.get_var( "Forfeited_at", 0.0 ) ) < 1_hours;
    if( just_put_down || it.is_owned_by( u, true ) ) {
        return false;
    }
    const std::string mode = u.get_value( "THIEF_MODE" ).str();
    const faction *owner = g->faction_manager_ptr->get( it.get_owner(), false );
    return mode == "THIEF_HONEST" ||
           ( mode != "THIEF_STEAL" && owner && owner->steal_persist.has_value() && !*owner->steal_persist );
}

wait_result take_items( const std::string &line, const std::vector<std::string> &words )
{
    avatar &u = get_avatar();
    size_t at = 1;
    std::vector<item_location> pile;
    const auto numeric = [&words]( size_t i ) {
        return i < words.size() && words[i].find_first_not_of( "-0123456789" ) == std::string::npos;
    };
    // "1 0 rag" is a tile, "4 rag" a count.
    if( words[1][0] == '@' || ( numeric( 1 ) && numeric( 2 ) ) ) {
        const tripoint_bub_ms tile = tile_argument( words, at );
        if( rl_dist( u.pos_bub(), tile ) > 1 || tile.z() != u.posz() ) {
            reply_error( "too far to reach, goto it first" );
            return wait_result::idle;
        }
        if( !get_map().accessible_items( tile ) ) {
            reply_error( "the items there cannot be reached" );
            return wait_result::idle;
        }
        pile = items_at( tile );
    } else {
        // Without a tile: all that can be reached from here.
        for( const tripoint_bub_ms &p : get_map().points_in_radius( u.pos_bub(), 1 ) ) {
            if( get_map().accessible_items( p ) ) {
                const std::vector<item_location> there = items_at( p );
                pile.insert( pile.end(), there.begin(), there.end() );
            }
        }
    }
    std::string text = rest_of_line( line, at );
    const bool all = text.empty() || text == "all";
    std::vector<item_location> targets;
    std::vector<int> quantities;
    std::string note;
    std::list<const item *> not_ours;
    std::string owner;
    const auto want = [&]( const item_location & loc, int amount ) {
        if( loc->made_of_from_type( phase_id::LIQUID ) ||
            std::find( targets.begin(), targets.end(), loc ) != targets.end() ) {
            return false;
        }
        if( left_to_its_owner( *loc ) ) {
            not_ours.push_back( loc.get_item() );
            owner = loc->get_owner_name();
            return false;
        }
        targets.push_back( loc );
        quantities.push_back( loc->count_by_charges() ? amount : 0 );
        return true;
    };
    if( all ) {
        std::list<const item *> left;
        for( const item_location &loc : pile ) {
            const size_t others = not_ours.size();
            if( !( u.can_stash_partial( *loc ) && u.can_pickWeight_partial( *loc, true ) &&
                   want( loc, 0 ) ) && others == not_ours.size() ) {
                left.push_back( loc.get_item() );
            }
        }
        if( !left.empty() ) {
            note = "no room or too heavy: " + list_items( left );
        }
    } else {
        // Then what is in open containers there, and in those within them: the bandages of the kit in a toolbox.
        for( size_t i = 0; i < pile.size(); ++i ) {
            item_location outer = pile[i];
            // but not the rounds out of a magazine, which would come home empty
            if( !outer->any_pockets_sealed() && !outer->is_magazine() && !outer->is_gun() ) {
                for( item *inside : outer->all_items_container_top() ) {
                    pile.emplace_back( outer, inside );
                }
            }
        }
        std::list<const item *> no_room;
        std::istringstream parts( text );
        for( std::string part; std::getline( parts, part, ',' ); ) {
            part = trim( part );
            const int most = leading_count( part );
            // "empty jug" is one worth filling, whatever else stands there in jugs
            const bool hollow = string_starts_with( part, "empty " );
            if( hollow ) {
                part = part.substr( 6 );
            }
            int found = 0;
            // "rock" is the one to throw, not the large rock beside it
            const auto is_it = [&part]( const item_location & loc ) {
                const std::string name = plain_name( *loc );
                return lcmatch( name, part ) && lcmatch( part, name );
            };
            const bool exact = std::any_of( pile.begin(), pile.end(), is_it );
            for( item_location loc : pile ) {
                if( part.empty() || !( exact ? is_it( loc ) : lcmatch( plain_name( *loc ), part ) ) ||
                    ( hollow && !( loc->is_watertight_container() && loc->is_container_empty() &&
                                  loc->get_volume_capacity() >= 250_ml ) ) ) {
                    continue;
                }
                // "clean water" is carried in what it stands in, and no empty bottle comes along
                if( loc->made_of_from_type( phase_id::LIQUID ) && loc.has_parent() ) {
                    loc = loc.parent_item();
                }
                if( u.has_weapon() && !u.can_stash_partial( *loc ) && !left_to_its_owner( *loc ) ) {
                    no_room.push_back( loc.get_item() );
                    ++found;
                    continue;
                }
                if( want( loc, most ) ) {
                    ++found;
                    if( most > 0 && ( loc->count_by_charges() || found >= most ) ) {
                        break;
                    }
                } else if( left_to_its_owner( *loc ) ) {
                    ++found;
                }
            }
            if( found == 0 ) {
                note += ( note.empty() ? "not there: " : ", " ) + part;
            }
        }
        if( !no_room.empty() ) {
            note += ( note.empty() ? "" : "; " ) + ( "fits in no bag, haul it or free your hands: " +
                    list_items( no_room ) );
        }
    }
    if( !not_ours.empty() ) {
        note += ( note.empty() ? "" : "; " ) + ( "belongs to " + owner + ": " + list_items( not_ours ) );
    }
    if( targets.empty() ) {
        reply_error( note.empty() ? "nothing to take there" : note );
        return wait_result::idle;
    }
    running_command cmd;
    cmd.name = "take";
    cmd.note = note;
    return begin_job( std::move( cmd ), [targets, quantities]() {
        avatar &who = get_avatar();
        who.assign_activity( pickup_activity_actor( targets, quantities, who.pos_bub(), false ) );
    } );
}

// Seen now or remembered: what the player's own map shows.
bool knows_tile( const tripoint_bub_ms &p )
{
    const avatar &u = get_avatar();
    if( u.sees( get_map(), p ) ) {
        return true;
    }
    const ter_str_id known( u.get_memorized_tile( get_map().get_abs( p ) ).get_ter_id() );
    return known.is_valid() && !known.is_null() && !known.is_empty();
}

// Everything on the character and within reach, containers opened up.
// With @p only, what lies on that one tile.
std::vector<item_location> items_in_reach( bool carried_only = false,
        const std::optional<tripoint_bub_ms> &only = std::nullopt )
{
    avatar &u = get_avatar();
    std::vector<item_location> result;
    const auto add = [&result]( const item_location & loc, auto &&self ) -> void {
        result.push_back( loc );
        item_location outer = loc;
        for( item *inside : outer->all_items_container_top() ) {
            self( item_location( outer, inside ), self );
        }
    };
    if( !only ) {
        if( const item_location wielded = u.get_wielded_item() ) {
            add( wielded, add );
        }
        for( const item_location &worn : u.worn.top_items_loc( u ) ) {
            add( worn, add );
        }
    }
    if( !carried_only ) {
        for( const tripoint_bub_ms &p : get_map().points_in_radius( u.pos_bub(), 1 ) ) {
            if( ( !only || *only == p ) && get_map().accessible_items( p ) ) {
                for( const item_location &loc : items_at( p ) ) {
                    add( loc, add );
                }
            }
        }
    }
    return result;
}

std::vector<std::string> comma_list( const std::string &text )
{
    std::vector<std::string> result;
    std::istringstream parts( text );
    for( std::string part; std::getline( parts, part, ',' ); ) {
        part = trim( part );
        if( !part.empty() ) {
            result.push_back( part );
        }
    }
    return result;
}

// drop [@X,Y] NAMES, or drop [@X,Y] all [but NAMES]: worn things by name, or from the pockets, onto the character's own
// tile, or onto the one given next to it.
wait_result drop_items( const std::string &line, const std::vector<std::string> &words )
{
    avatar &u = get_avatar();
    size_t at = 1;
    const tripoint_bub_ms where = words[1][0] == '@' ? tile_argument( words, at ) : u.pos_bub();
    if( at >= words.size() || rl_dist( u.pos_bub(), where ) > 1 ) {
        reply_error( at >= words.size() ? "drop what?" : "that tile is not next to you" );
        return wait_result::idle;
    }
    const bool all = words[at] == "all";
    // "2 hammer" stands for two of them, a bare name for all
    std::vector<std::pair<std::string, int>> names;
    for( const std::string &n : comma_list( rest_of_line( line,
                                            at + ( !all ? 0 : words.size() > at + 1 && words[at + 1] == "but" ? 2 : 1 ) ) ) ) {
        std::string name = n;
        const int most = leading_count( name );
        names.emplace_back( name, most > 0 ? most : INT_MAX );
    }
    drop_locations what;
    std::list<const item *> dropped;
    for( const item_location &worn : u.worn.top_items_loc( u ) ) {
        item_location outer = worn;
        // a bag with all that is in it, the quick way to get rid of the load
        std::string as_shown = plain_name( *worn );  // "backpack (filthy)", not what is in it
        as_shown = as_shown.substr( 0, as_shown.find( " > " ) );
        if( !all && std::any_of( names.begin(), names.end(), [&]( const std::pair<std::string, int> &n ) {
        return lcmatch( worn->type_name(), n.first ) || lcmatch( as_shown, n.first );
        } ) ) {
            what.emplace_back( worn, worn->count() );
            dropped.push_back( &*worn );
            continue;
        }
        for( item *it : outer->all_items_container_top() ) {
            const item_pocket *pocket = outer->contained_where( *it );
            if( pocket && !pocket->is_type( pocket_type::CONTAINER ) ) {
                continue;  // the charge of a watch is no thing to put down: the game fails at it
            }
            const std::string name = plain_name( *it );
            const auto match = std::find_if( names.begin(), names.end(),
            [&name]( const std::pair<std::string, int> &n ) {
                return n.second > 0 && lcmatch( name, n.first );
            } );
            const bool named = match != names.end();
            if( named ) {
                --match->second;
            }
            if( named != all ) {
                what.emplace_back( item_location( outer, it ), it->count() );
                dropped.push_back( it );
            }
        }
    }
    // what the hands hold only by its name, and only if no bag has one
    item_location held = u.get_wielded_item();
    if( what.empty() && !all && held ) {
        const std::string name = plain_name( *held );
        if( std::any_of( names.begin(), names.end(), [&name]( const std::pair<std::string, int> &n ) {
        return lcmatch( name, n.first );
        } ) ) {
            what.emplace_back( held, held->count() );
            dropped.push_back( &*held );
        }
    }
    if( what.empty() ) {
        reply_error( "nothing like that in your pockets" );
        return wait_result::idle;
    }
    running_command cmd;
    cmd.name = "drop";
    cmd.note = "dropping " + list_items( dropped );
    return begin_job( std::move( cmd ), [what, where]() {
        get_avatar().drop( what, where );
    } );
}

// haul NAMES: from here on drags the matching items underfoot along; haul alone lets go.
wait_result haul( const std::string &line, const std::vector<std::string> &words )
{
    avatar &u = get_avatar();
    std::vector<item_location> what;
    std::list<const item *> dragged;
    if( words.size() >= 2 ) {
        const std::vector<std::string> names = comma_list( rest_of_line( line, 1 ) );
        for( const item_location &loc : get_map().get_haulable_items( u.pos_bub() ) ) {
            const std::string name = plain_name( *loc );
            if( std::any_of( names.begin(), names.end(), [&name]( const std::string & n ) {
            return n == "all" || lcmatch( name, n );
            } ) ) {
                what.push_back( loc );
                dragged.push_back( loc.get_item() );
            }
        }
        if( what.empty() ) {
            reply_error( "nothing like that on your own tile, step onto the items first" );
            return wait_result::idle;
        }
        u.start_hauling( what );
    } else {
        u.stop_hauling();
    }
    reply( [&]( JsonOut & json ) {
        json.member( "note", !u.is_hauling() ? "hauling nothing" :
                     "hauling " + list_items( dragged ) + "; they follow each step, haul alone stops it" );
    } );
    return wait_result::idle;
}

// eat, use, wear, wield, read, reload, takeoff, apart: does with the named item what the menu would.
// With @p only, an item on that tile and no other.
wait_result use_named( const std::string &how, const std::string &wanted,
                       const std::optional<tripoint_bub_ms> &only = std::nullopt )
{
    avatar &u = get_avatar();
    std::string why;
    std::optional<item_location> best;
    // The very name first, then what the thing itself is called, then a container of it:
    // "water" is not soapy water, and "pistol" not the holster with one in it.
    // One with charges left goes before the same thing with none, and fresh food before the spoiled.
    // Of two alike the less worn one is taken in hand or put on.
    std::pair<int, int> best_rank = { 6, 0 };
    for( const item_location &loc : items_in_reach( how == "takeoff", only ) ) {
        const std::string name = plain_name( *loc );
        if( !lcmatch( name, wanted ) ) {
            continue;
        }
        const std::string own = loc->type_name();
        // "M4 carbine+1" is no type, but still the gun and not the pack it is in
        const std::string head = name.substr( 0, name.find( " > " ) );
        const bool spent = how == "eat" ? loc->rotten() :
                           how == "use" && loc->ammo_required() > 0 && !loc->ammo_sufficient( &u );
        const int match = ( lcmatch( own, wanted ) && lcmatch( wanted, own ) ) ? 0 :
                          lcmatch( own, wanted ) || lcmatch( head, wanted ) ? 1 : 2;
        const std::pair<int, int> rank = { spent + 2 * match, how == "wield" || how == "wear" ? loc->damage() : 0 };
        if( rank >= best_rank ) {
            continue;
        }
        bool fits = true;
        if( how == "eat" ) {
            const ret_val<edible_rating> can = u.can_eat( *loc );
            fits = loc->is_medical_tool() || ( loc->is_comestible() && can.success() );
            why = can.success() || !loc->is_comestible() ? why : can.str();
        } else if( how == "wear" ) {
            const ret_val<void> can = u.can_wear( *loc );
            fits = !u.is_worn( *loc ) && can.success();
            why = can.success() ? why : can.str();
        } else if( how == "takeoff" ) {
            fits = u.is_worn( *loc );
        } else if( how == "wield" ) {
            const ret_val<void> can = u.can_wield( *loc );
            fits = can.success();
            why = can.success() ? why : can.str();
        } else if( how == "read" ) {
            fits = loc->is_book();
        } else if( how == "use" ) {
            fits = loc->type->has_use() || loc->is_medical_tool();
        } else if( how == "reload" ) {
            // the next magazine, when the first of them is full
            fits = u.can_reload( *loc ) && !( loc->is_magazine() && loc->remaining_ammo_capacity() == 0 );
        } else if( how == "apart" ) {
            const ret_val<void> can = u.can_disassemble( *loc, u.crafting_inventory() );
            fits = can.success() && !u.is_worn( *loc );
            why = can.success() ? why : can.str();
        }
        if( fits ) {
            best = loc;
            best_rank = rank;
        }
    }
    if( !best ) {
        reply_error( why.empty() ? "nothing like that to " + how + " on you or within reach" : why );
        return wait_result::idle;
    }
    running_command cmd;
    cmd.name = how;
    cmd.note = how + " " + plain_name( **best );
    return begin_job( std::move( cmd ), [how, loc = *best]() mutable {
        avatar &who = get_avatar();
        if( how == "eat" && !loc->is_medical_tool() ) {
            // without the menu that eating from it comes back to
            loc.overflow( get_map() );
            who.assign_activity( consume_activity_actor( loc ) );
        } else if( how == "eat" ) {
            avatar_action::use_item( who, loc, "heal" );
        } else if( how == "use" ) {
            avatar_action::use_item( who, loc );
        } else if( how == "reload" ) {
            if( !who.has_item( *loc ) ) {
                loc = loc.obtain( who );
            }
            item::reload_option with = loc ? who.select_ammo( loc, false ) : item::reload_option();
            if( with ) {
                who.assign_activity( reload_activity_actor( std::move( with ), 0 ) );
            }
        } else if( how == "wear" ) {
            who.wear( loc );
        } else if( how == "takeoff" ) {
            who.takeoff( loc );
        } else if( how == "wield" ) {
            who.wield( loc );
        } else if( how == "apart" ) {
            who.disassemble( loc, false );
        } else {
            loc = loc.obtain( who );
            who.read( loc );
        }
    } );
}

wait_result travel( const std::string &line, const std::vector<std::string> &words )
{
    avatar &u = get_avatar();
    const tripoint_abs_omt from = u.pos_abs_omt();
    tripoint_abs_omt to = from;
    if( words[1].find_first_not_of( "+-0123456789" ) == std::string::npos ) {
        to += tripoint_rel_omt( std::stoi( words.at( 1 ) ), std::stoi( words.at( 2 ) ), 0 );
    } else {
        // the nearest place on the map with that name
        const std::string wanted = rest_of_line( line, 1 );
        int best = INT_MAX;
        for( int y = -60; y <= 60; ++y ) {
            for( int x = -60; x <= 60; ++x ) {
                const tripoint_abs_omt p = from + tripoint_rel_omt( x, y, 0 );
                const om_vision_level seen = overmap_buffer.seen( p );
                const int dist = std::max( std::abs( x ), std::abs( y ) );
                if( dist > 0 && dist < best && seen != om_vision_level::unseen &&
                    lcmatch( overmap_buffer.ter( p )->get_name( seen ), wanted ) ) {
                    best = dist;
                    to = p;
                }
            }
        }
    }
    if( to == from ) {
        reply_error( "you are there, or no such place is on your map" );
        return wait_result::idle;
    }
    if( overmap_buffer.seen( to ) == om_vision_level::unseen ) {
        reply_error( "that part of the map is unknown to you" );
        return wait_result::idle;
    }
    const bool driving = u.in_vehicle && u.controlling_vehicle;
    std::vector<tripoint_abs_omt> path = overmap_ui::get_overmap_path_to( to, driving );
    if( path.empty() && words.back() == "anyway" ) {
        path = overmap_ui::get_overmap_path_to( to, driving, true, true );
    }
    if( path.empty() ) {
        reply_error( "no known way there that keeps clear of the places marked as dangerous; "
                     "with 'anyway' at the end it may lead through them" );
        return wait_result::idle;
    }
    running_command cmd;
    cmd.name = "travel";
    cmd.target_omt = to;
    if( !u.in_vehicle ) {
        cmd.party = walking_party();
    }
    cmd.note = string_format( "to %s, %d map tiles of %s",
                              overmap_buffer.ter( to )->get_name( overmap_buffer.seen( to ) ),
                              static_cast<int>( path.size() ) - 1, driving ? "driving" : u.in_vehicle ?
                              "walking, for you are not at the wheel" : "walking" );
    return begin_job( std::move( cmd ), [path, driving]() {
        avatar &who = get_avatar();
        who.omt_path = path;
        if( driving ) {
            who.assign_activity( autodrive_activity_actor() );
            return;
        }
        who.reset_move_mode();
        who.assign_activity( autotravel_activity_actor() );
    } );
}

// The map tiles that travel would pass, from here on; with anyway also through places marked as dangerous.
void write_route( JsonOut &json, const tripoint_rel_omt &to, const bool anyway )
{
    const avatar &u = get_avatar();
    const tripoint_abs_omt from = pos_above_ground();
    const bool driving = u.in_vehicle && u.controlling_vehicle;
    std::vector<tripoint_abs_omt> path;
    if( from == u.pos_abs_omt() ) {
        path = overmap_ui::get_overmap_path_to( from + to, driving );
        if( path.empty() && anyway ) {
            path = overmap_ui::get_overmap_path_to( from + to, driving, true, true );
        }
    } else if( overmap_buffer.seen( from + to ) != om_vision_level::unseen ) {
        // from a basement: the way as it is from the top of the stairs
        overmap_path_params params = overmap_path_params::for_player();
        path = overmap_buffer.get_travel_path( from, from + to, params ).points;
        if( path.empty() && anyway ) {
            params = overmap_path_params::flatten_pathfinding_costs( params );
            params.avoid_danger = false;
            path = overmap_buffer.get_travel_path( from, from + to, params ).points;
        }
    }
    std::reverse( path.begin(), path.end() );
    json.member( "route" );
    json.start_array();
    for( const tripoint_abs_omt &p : path ) {
        const tripoint_rel_omt d = p - from;
        json.start_array();
        json.write( d.x() );
        json.write( d.y() );
        json.end_array();
    }
    json.end_array();
}

// What the examine screen of the vehicle next to the character tells, in short.
void write_vehicle( JsonOut &json, vehicle &veh )
{
    map &here = get_map();
    std::vector<std::string> engines;
    std::vector<std::string> fuel;
    std::vector<std::string> broken;
    std::set<tripoint_abs_ms> controls;
    int wheels = 0;
    for( const vpart_reference &vpr : veh.get_all_parts() ) {
        const vehicle_part &part = vpr.part();
        if( part.removed ) {
            continue;
        }
        if( part.is_broken() ) {
            broken.push_back( plain( part.name( false ) ) );
            continue;
        }
        if( part.is_engine() ) {
            std::string text = plain( part.name( false ) );
            for( const fault_id &f : part.faults() ) {
                text += ", " + f->name();
            }
            engines.push_back( text );
        } else if( part.is_tank() || part.is_battery() ) {
            fuel.push_back( plain( part.name() ) + ( part.is_battery() ?
                            string_format( " %d", part.ammo_remaining() ) : std::string() ) +
                            ( part.is_leaking() ? ", leaking" : "" ) );
        } else if( part.is_wheel() ) {
            wheels++;
        }
        if( vpr.info().has_flag( "CONTROLS" ) ) {
            controls.insert( vpr.pos_abs() );
        }
    }
    json.member( "vehicle", veh.name );
    json.member( "engines", engines );
    json.member( "fuel", fuel );
    json.member( "wheels", wheels );
    json.member( "enough_wheels", veh.sufficient_wheel_config() );
    json.member( "broken", broken );
    json.member( "safe_speed", veh.safe_velocity( here ) / 100 );
    json.member( "locked", veh.is_locked );
    json.member( "controls" );
    json.start_array();
    for( const tripoint_abs_ms &p : controls ) {
        json.start_array();
        json.write( p.x() );
        json.write( p.y() );
        json.end_array();
    }
    json.end_array();
}

std::string missing_for( const recipe &r, int batch = 1 )
{
    avatar &u = get_avatar();
    const requirement_data &req = r.simple_requirements();
    // fills in what is there and what is not
    req.can_make_with_inventory( &u, u.crafting_inventory(), r.get_component_filter(), batch );
    std::string text = plain( req.list_missing() );
    std::replace( text.begin(), text.end(), '\n', ' ' );
    return trim( text );
}

// What a recipe would use up of the things at hand, as a text and as the plain names of them.
void write_uses( JsonOut &json, const recipe &r )
{
    avatar &u = get_avatar();
    const requirement_data &req = r.simple_requirements();
    req.can_make_with_inventory( &u, u.crafting_inventory(), r.get_component_filter() );
    std::string uses;
    std::vector<std::string> names;
    for( const std::vector<item_comp> &any_of : req.get_components() ) {
        for( const item_comp &comp : any_of ) {
            if( comp.available == available_status::a_true ) {
                uses += ( uses.empty() ? "" : ", " ) + plain( comp.to_string() );
                names.push_back( item::nname( comp.type, 1 ) );
                break;
            }
        }
    }
    // a tool that lies about, like the rock to practise throwing with, has to come along as well
    for( const std::vector<tool_comp> &any_of : req.get_tools() ) {
        for( const tool_comp &tool : any_of ) {
            if( tool.available == available_status::a_true ) {
                if( !u.has_amount( tool.type, 1 ) ) {
                    names.push_back( item::nname( tool.type, 1 ) );
                }
                break;
            }
        }
    }
    // and so does one that is good for the work, like the needle and the scissors to sew with
    for( const std::vector<quality_requirement> &any_of : req.get_qualities() ) {
        if( std::any_of( any_of.begin(), any_of.end(), [&u]( const quality_requirement & q ) {
        return u.has_quality( q.type, q.level );
        } ) ) {
            continue;
        }
        for( const tripoint_bub_ms &p : get_map().points_in_radius( u.pos_bub(), PICKUP_RANGE ) ) {
            const map_stack here = get_map().i_at( p );
            const auto fit = std::find_if( here.begin(), here.end(), [&any_of]( const item & it ) {
                return std::any_of( any_of.begin(), any_of.end(), [&it]( const quality_requirement & q ) {
                    return it.get_quality( q.type ) >= q.level;
                } );
            } );
            if( fit != here.end() ) {
                names.push_back( fit->tname( 1, false ) );
                break;
            }
        }
    }
    json.member( "uses", uses );
    json.member( "pieces", names );
}

// What a survivor could make that fights clearly better than all at hand, or covers a bare part of the body:
// with the figures of it, how long it takes, or what is still missing.
void write_better_gear( JsonOut &json )
{
    avatar &u = get_avatar();
    const auto strength = []( const item & it ) {
        double best = 0;
        for( const std::pair<const std::string, double> &d : it.dps( true, false ) ) {
            best = std::max( best, d.second );
        }
        return best;
    };
    double mine = 0;
    const auto compare = [&]( const item & it ) {
        mine = std::max( mine, strength( it ) );
    };
    u.visit_items( [&compare]( const item_location & it ) {
        compare( *it );
        return VisitResponse::NEXT;
    } );
    for( const tripoint_bub_ms &p : get_map().points_in_radius( u.pos_bub(), PICKUP_RANGE ) ) {
        if( u.sees( get_map(), p ) || square_dist( p, u.pos_bub() ) <= 1 ) {
            for( const item_location &loc : items_at( p ) ) {
                compare( *loc );
            }
        }
    }
    json.member( "gear" );
    json.start_object();
    std::set<std::string> told;
    for( const recipe *r : u.get_group_available_recipes() ) {
        if( r->is_nested() || r->is_practice() || !r->result() || r->obsolete ) {
            continue;
        }
        const item made( r->result() );
        std::string what;
        if( !made.is_gun() && !made.is_ammo() && strength( made ) > 1.2 * mine && strength( made ) >= 3 ) {
            what = string_format( "a weapon, damage per second %.1f (the best at hand has %.1f)%s", strength( made ),
                                  mine, made.reach_range( u ).second > 1 ? ", reaches 2 m" : "" );
        } else if( made.is_armor() && made.get_avg_encumber( u ) < 15 && u.can_wear( made ).success() ) { // no blankets
            const bool shoes = !u.is_wearing_shoes( side::BOTH ) && made.covers( body_part_foot_l ) &&
                               !made.has_flag( json_flag_SKINTIGHT );
            const auto bares = [&]( const bodypart_id & bp ) {
                return made.covers( bp ) && !u.wearing_something_on( bp );
            };
            if( shoes || bares( body_part_leg_l ) || bares( body_part_torso ) ) {
                what = string_format( "%s, warmth %d, encumbrance %d", shoes ? "shoes for bare feet, without which each step takes 16% longer, in flight too" :
                                      "covers bare skin",
                                      made.get_warmth(), made.get_avg_encumber( u ) );
            }
        }
        const std::string name = plain( r->result_name() );
        if( what.empty() || !told.insert( name ).second ) {
            continue;
        }
        json.member( name );
        json.start_object();
        if( r->skill_used && u.get_skill_level( r->skill_used ) < r->get_skill_cap() ) {
            what += "; making it teaches " + r->skill_used->name();
        }
        json.member( "what", what );
        if( u.can_start_craft( r, recipe_filter_flags::none ) ) {
            json.member( "time", to_string_approx( time_duration::from_moves( u.expected_time_to_craft( *r ) ) ) );
            write_uses( json, *r );
        } else {
            json.member( "missing", missing_for( *r ) );
        }
        json.end_object();
    }
    json.end_object();
}

void write_recipes( JsonOut &json, const std::string &filter )
{
    avatar &u = get_avatar();
    std::map<std::string, std::string> can;
    std::map<std::string, std::string> cannot;
    std::vector<const recipe *> practice;
    std::vector<const recipe *> lessons;
    for( const recipe *r : u.get_group_available_recipes() ) {
        const std::string name = plain( r->result_name() );
        if( filter == "practice" && !r->is_nested() && !r->is_practice() && r->skill_used ) {
            const int level = static_cast<int>( u.get_skill_level( r->skill_used ) );
            if( level <= r->get_skill_cap() && level <= r->difficulty &&
                u.can_start_craft( r, recipe_filter_flags::none ) ) {
                lessons.push_back( r );
            }
        }
        if( r->is_nested() || ( !filter.empty() && !lcmatch( name, filter ) &&
                                !( r->is_practice() && filter == "practice" ) ) ) {
            continue;
        }
        if( r->is_practice() ) {
            practice.push_back( r );
            continue;
        }
        if( u.can_start_craft( r, recipe_filter_flags::none ) ) {
            can[name] = to_string_approx( time_duration::from_moves( u.expected_time_to_craft( *r ) ) );
        } else if( !filter.empty() ) {
            // there can be several ways to make a thing
            std::string &missing = cannot[name];
            missing += ( missing.empty() ? "" : " -- OR: " ) + missing_for( *r );
        }
    }
    for( const auto &r : can ) {
        cannot.erase( r.first );
    }
    const auto write = [&json]( const std::string & member, const auto & recipes ) {
        json.member( member );
        json.start_object();
        for( const auto &r : recipes ) {
            json.member( r.first, r.second );
        }
        json.end_object();
    };
    write( "can_make", can );
    write( "cannot_make", cannot );
    // Exercises that make nothing: what they train, how far they can take it, and what is missing.
    json.member( "practice" );
    json.start_object();
    for( const recipe *r : practice ) {
        json.member( plain( r->result_name() ) );
        json.start_object();
        json.member( "skill", r->skill_used->name() );
        json.member( "difficulty", r->get_difficulty( u ) );
        json.member( "up_to", r->practice_data->skill_limit );
        if( u.can_start_craft( r, recipe_filter_flags::none ) ) {
            json.member( "time", to_string_approx( time_duration::from_moves(
                    u.expected_time_to_craft( *r ) ) ) );
            write_uses( json, *r );
        } else {
            json.member( "missing", missing_for( *r ) );
        }
        json.end_object();
    }
    json.end_object();
    if( filter == "gear" ) {
        write_better_gear( json );
    }
    if( filter != "practice" ) {
        return;
    }
    // Things worth having that are not too easy to learn from, and what each would use up.
    json.member( "lessons" );
    json.start_object();
    for( const recipe *r : lessons ) {
        json.member( plain( r->result_name() ) );
        json.start_object();
        json.member( "skill", r->skill_used->name() );
        json.member( "difficulty", r->difficulty );
        json.member( "up_to", r->get_skill_cap() + 1 );
        json.member( "time", to_string_approx( time_duration::from_moves(
                u.expected_time_to_craft( *r ) ) ) );
        write_uses( json, *r );
        json.end_object();
    }
    json.end_object();
}

// build TILE lists what fits on a tile next to you, build TILE NAME starts it
wait_result build( const std::string &line, const std::vector<std::string> &words )
{
    avatar &u = get_avatar();
    size_t at = 1;
    const tripoint_bub_ms tile = tile_argument( words, at );
    if( rl_dist( u.pos_bub(), tile ) > 1 || tile.z() != u.posz() ) {
        reply_error( "too far to reach, goto it first" );
        return wait_result::idle;
    }
    if( const partial_con *half_built = get_map().partial_con_at( tile ) ) {
        // the game asks about going on with it, the answer is up to the player
        const construction &con = half_built->id.obj();
        running_command cmd;
        cmd.name = "build";
        cmd.note = string_format( "%s, %d%% done", con.group->name(), half_built->counter / 100000 );
        return begin_job( std::move( cmd ), [tile, &con]() {
            start_construction( tile, con );
        } );
    }
    const std::string wanted = rest_of_line( line, at );
    const temp_crafting_inventory &inv = u.crafting_inventory();
    std::map<std::string, std::string> can;
    std::map<std::string, std::string> cannot;
    const construction *best = nullptr;
    for( const construction &con : get_constructions() ) {
        const std::string name = con.group->name();
        if( !con.on_display || !can_construct( con, tile ) || !lcmatch( name, wanted ) ) {
            continue;
        }
        if( player_can_build( u, inv, con, true ) ) {
            can[name] = to_string_approx( time_duration::from_moves( con.adjusted_time() ) );
            if( !best || to_lower_case( name ) == to_lower_case( wanted ) ) {
                best = &con;
            }
        } else if( !wanted.empty() ) {
            con.requirements->can_make_with_inventory( &u, inv, is_crafting_component );
            std::string text = plain( con.requirements->list_missing() );
            for( const std::pair<const skill_id, int> &skill : con.required_skills ) {
                if( u.get_knowledge_level( skill.first ) < skill.second ) {
                    text += string_format( " %s skill %d", skill.first->name(), skill.second );
                }
            }
            std::replace( text.begin(), text.end(), '\n', ' ' );
            cannot[name] = trim( text );
        }
    }
    if( !wanted.empty() && can.empty() && cannot.empty() ) {
        reply_error( "nothing called " + wanted + " can be built on that tile as it is now" );
        return wait_result::idle;
    }
    if( wanted.empty() || !best ) {
        reply( [&]( JsonOut & json ) {
            json.member( "can_make", can );
            json.member( "cannot_make", cannot );
        } );
        return wait_result::idle;
    }
    running_command cmd;
    cmd.name = "build";
    cmd.note = best->group->name();
    return begin_job( std::move( cmd ), [tile, best]() {
        start_construction( tile, *best );
    } );
}

// The menu of treatments for the wounds of one body part, as the body window opens it.
wait_result treat( const std::string &part )
{
    avatar &u = get_avatar();
    for( const bodypart_id &bp : u.get_all_body_parts() ) {
        if( u.has_wounds( bp ) && ( part.empty() || lcmatch( body_part_name( bp ), part ) ) ) {
            running_command cmd;
            cmd.name = "treat";
            cmd.note = body_part_name( bp );
            return begin_job( std::move( cmd ), [bp]() {
                get_avatar().pick_wound_fix( bp );
            } );
        }
    }
    reply_error( "no wound there" );
    return wait_result::idle;
}

wait_result make( const std::string &line, const std::vector<std::string> &words )
{
    avatar &u = get_avatar();
    int batch = 1;
    std::string wanted = rest_of_line( line, 1 );
    if( words.size() > 2 && words[1].find_first_not_of( "0123456789" ) == std::string::npos ) {
        batch = std::max( 1, std::stoi( words[1] ) );
        wanted = rest_of_line( line, 2 );
    }
    const recipe *best = nullptr;
    int best_rank = 0;
    for( const recipe *r : u.get_group_available_recipes() ) {
        const std::string name = plain( r->result_name() );
        if( r->is_nested() || !lcmatch( name, wanted ) ) {
            continue;
        }
        const int rank = 1 + ( u.can_start_craft( r, recipe_filter_flags::none, batch ) ? 2 : 0 ) +
                         ( to_lower_case( name ) == to_lower_case( wanted ) ? 4 : 0 );
        if( rank > best_rank ) {
            best = r;
            best_rank = rank;
        }
    }
    if( !best ) {
        reply_error( "you know no such recipe" );
        return wait_result::idle;
    }
    if( !u.can_start_craft( best, recipe_filter_flags::none, batch ) ) {
        reply_error( string_format( "%s: %s", plain( best->result_name() ),
                                    missing_for( *best, batch ) ) );
        return wait_result::idle;
    }
    running_command cmd;
    cmd.name = "make";
    cmd.note = string_format( "%d x %s", batch, plain( best->result_name() ) );
    const recipe_id id = best->ident();
    return begin_job( std::move( cmd ), [id, batch]() {
        get_avatar().make_craft( id, batch );
    } );
}

// The description of an item carried or within reach.
void write_info( const std::string &wanted )
{
    avatar &u = get_avatar();
    const item *found = nullptr;
    bool by_type = false;
    const auto look_at = [&]( const item & it ) {
        // What it is itself goes before what only holds such a thing.
        if( !by_type && lcmatch( it.type_name(), wanted ) ) {
            found = &it;
            by_type = true;
        } else if( !found && lcmatch( plain_name( it ), wanted ) ) {
            found = &it;
        }
    };
    u.visit_items( [&look_at]( const item_location & node ) {
        look_at( *node );
        return VisitResponse::NEXT;
    } );
    for( const tripoint_bub_ms &p : get_map().points_in_radius( u.pos_bub(), 1 ) ) {
        for( const item_location &loc : items_at( p ) ) {
            look_at( *loc );
        }
    }
    if( !found ) {
        reply_error( "no such item on you or within reach" );
        return;
    }
    reply( [found]( JsonOut & json ) {
        json.member( "info", plain( found->info( true ) ) );
    } );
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

// Hands all memory of the game to the swap, which here is compressed memory.  What is used comes back
// by itself, page by page; most of the rules and the map that were loaded never are.
void squeeze_memory()
{
#if defined(MADV_PAGEOUT)
    std::ifstream maps( "/proc/self/maps" );
    std::string line;
    while( std::getline( maps, line ) ) {
        unsigned long long from = 0;
        unsigned long long to = 0;
        unsigned long long inode = 1;
        std::array<char, 5> access{};
        if( std::sscanf( line.c_str(), "%llx-%llx %4s %*s %*s %llu", &from, &to, access.data(),
                         &inode ) == 4 && inode == 0 && std::strcmp( access.data(), "rw-p" ) == 0 &&
            line.find( "[stack" ) == std::string::npos ) {
            // NOLINTNEXTLINE(performance-no-int-to-ptr)
            madvise( reinterpret_cast<void *>( from ), to - from, MADV_PAGEOUT );
        }
    }
#endif
}

// Runs besides the game.
std::future<void> squeezing;

bool copy_user_dir( const std::string &to )
{
    std::string from = PATH_INFO::user_dir() + ".";
    std::string target = to;
    std::array<char *, 6> args = { {
            const_cast<char *>( "cp" ), const_cast<char *>( "-a" ),
            const_cast<char *>( "--reflink=auto" ), from.data(), target.data(), nullptr
        }
    };
    pid_t pid = 0;
    int status = 0;
    return posix_spawnp( &pid, "cp", nullptr, nullptr, args.data(), environ ) == 0 &&
           waitpid( pid, &status, 0 ) == pid && status == 0;
}

// A second game that goes on from this very moment, with its own socket and saves in dir.
// It costs no loading, and shares all memory with this one that neither changes.
// Returns what went wrong, in this game; the other one answers nothing.
std::string clone_game( unsigned int seed, const std::string &dir )
{
    const std::string socket_path = dir + "/agent.sock";
    if( socket_path.size() >= sizeof( sockaddr_un::sun_path ) ) {
        return "the path of the directory is too long";
    }
    if( !assure_dir_exist( dir + "/user" ) || !copy_user_dir( dir + "/user" ) ) {
        return "could not copy the saves to " + dir;
    }
    if( squeezing.valid() ) {
        squeezing.get();
    }
    std::cout.flush();
    std::cerr.flush();
    std::fflush( nullptr );
    const pid_t between = fork();
    if( between < 0 ) {
        return string_format( "could not clone: %s", std::strerror( errno ) );
    }
    if( between > 0 ) {
        int status = 0;
        waitpid( between, &status, 0 );
        return status == 0 ? "" : "could not clone";
    }
    setsid();
    const pid_t child = fork();
    if( child != 0 ) {
        _exit( child < 0 );
    }
    close_client();
    close( listen_fd );
    listen_fd = -1;
    const int log = open( ( dir + "/game.log" ).c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0644 );
    if( log >= 0 ) {
        dup2( log, STDOUT_FILENO );
        dup2( log, STDERR_FILENO );
        close( log );
    }
    PATH_INFO::init_user_dir( dir + "/user/" );
    PATH_INFO::set_standard_filenames();
    deinitDebug();
    setupDebug( DebugOutput::file );
    film = filming();
    if( seed != 0 ) {
        rng_set_engine_seed( seed );
    }
    std::ofstream( dir + "/pid" ) << std::to_string( getpid() );
    init( socket_path );
    return "";
}

wait_result start_command( const std::string &line )
{
    std::vector<std::string> words = split( line );
    const std::string name = words.empty() ? "" : words[0];
    if( in_game() ) {
        // Saving puts the memory of the map away, and only the next picture would load it again.
        const tripoint_abs_ms at = get_avatar().pos_abs();
        const tripoint_rel_ms far( MAPSIZE_X / 2, MAPSIZE_Y / 2, 0 );
        get_avatar().prepare_map_memory_region( at - far, at + far );
        // Once the game is loaded, most of what it read is not needed for long.
        static bool squeeze_when_loaded = []() {
            const char *const wanted = std::getenv( "CDDA_SQUEEZE" );
            return wanted != nullptr && std::strcmp( wanted, "1" ) == 0;
        }
        ();
        if( squeeze_when_loaded ) {
            squeeze_when_loaded = false;
            squeezing = std::async( std::launch::async, squeeze_memory );
        }
    }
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
                // look [RADIUS] [TEXT]
                const bool has_radius = words.size() > 1 &&
                                        words[1].find_first_not_of( "0123456789" ) == std::string::npos;
                write_surroundings( json, has_radius ? number( 1, 25 ) : 25,
                                    rest_of_line( line, has_radius ? 2 : 1 ) );
                write_unexplored( json, has_radius ? number( 1, 25 ) : 25 );
            } else {
                write_overmap( json, number( 1, 15 ) );
            }
        } );
    } else if( name == "save" ) {
        // unlike the quicksave key, which does nothing if only long activities went by since the last
        if( !in_game() || category() != "DEFAULTMODE" ) {
            reply_error( "save only works on the main map" );
        } else if( g->save() ) {
            reply( []( JsonOut & ) {} );
        } else {
            reply_error( "the game could not be saved" );
        }
    } else if( ( name == "route" && words.size() >= 3 ) || ( name == "unmark" && words.size() >= 3 ) ||
               ( name == "mark" && words.size() >= 5 ) ) {
        if( !in_game() ) {
            reply_error( "no game is running yet" );
            return wait_result::idle;
        }
        const tripoint_rel_omt to( std::stoi( words[1] ), std::stoi( words[2] ), 0 );
        const tripoint_abs_omt there = get_avatar().pos_abs_omt() + to;
        if( name == "mark" ) {
            // the same as a note with a danger radius made on the map screen; travel keeps out of it
            const int radius = std::stoi( words[3] );
            overmap_buffer.add_note( there, rest_of_line( line, 4 ) );
            overmap_buffer.mark_note_dangerous( there, radius, true );
        } else if( name == "unmark" ) {
            overmap_buffer.delete_note( there );
        }
        reply( [&]( JsonOut & json ) {
            if( name == "route" ) {
                write_route( json, to, words.back() == "anyway" );
            }
        } );
    } else if( name == "car" && words.size() >= 2 ) {
        if( !in_game() ) {
            reply_error( "no game is running yet" );
            return wait_result::idle;
        }
        size_t at = 1;
        const tripoint_bub_ms tile = tile_argument( words, at );
        const optional_vpart_position vp = get_map().veh_at( tile );
        if( !vp || rl_dist( tile, get_avatar().pos_bub() ) > 1 ) {
            reply_error( "no vehicle there next to you" );
            return wait_result::idle;
        }
        reply( [&vp]( JsonOut & json ) {
            write_vehicle( json, vp->vehicle() );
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
    } else if( name == "film" && words.size() == 2 ) {
        film = filming();
        if( words[1] != "off" ) {
            film.dir = words[1];
            // Goes on behind the last picture there, as after a restart of the game.
            while( std::ifstream( string_format( "%s/%06d.jpg", film.dir, film.count ) ).good() ) {
                ++film.count;
            }
        }
        reply( []( JsonOut & json ) {
            json.member( "note", film.dir.empty() ? "no longer filming" : "filming to " + film.dir );
        } );
    } else if( name == "squeeze" && words.size() == 1 ) {
        squeezing = std::async( std::launch::async, squeeze_memory );
        reply( []( JsonOut & json ) {
            json.member( "note", "putting away all memory that is not in use" );
        } );
    } else if( name == "clone" && words.size() >= 3 ) {
        if( !in_game() ) {
            reply_error( "load a game first" );
            return wait_result::idle;
        }
        const std::string dir = rest_of_line( line, 2 );
        const std::string problem = clone_game( number( 1, 0 ), dir );
        if( client_fd < 0 ) {
            return wait_result::idle; // this is the clone
        }
        if( !problem.empty() ) {
            reply_error( problem );
            return wait_result::idle;
        }
        reply( [&dir]( JsonOut & json ) {
            json.member( "note", "cloned to " + dir );
        } );
    } else if( name == "act" && words.size() >= 2 ) {
        if( !context ) {
            reply_error( "the game waits for a plain key press here, use key" );
            return wait_result::idle;
        }
        // list menus call it differently
        const std::string action = words[1] == "QUIT" && category() == "UILIST" ?
                                   "UILIST.QUIT" : words[1];
        if( !context->ctxt->is_registered_action( action ) ) {
            reply_error( "action " + action + " is not available here, see actions" );
            return wait_result::idle;
        }
        running_command cmd;
        cmd.name = name;
        cmd.steps.assign( clamp( number( 2, 1 ), 1, 500 ), action );
        static const std::set<std::string> moves = {
            "UP", "DOWN", "LEFT", "RIGHT", "LEFTUP", "LEFTDOWN", "RIGHTUP", "RIGHTDOWN"
        };
        cmd.moving = category() == "DEFAULTMODE" && moves.count( action ) != 0;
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
    } else if( name == "pick" && words.size() >= 2 && !menu && talk && category() == "DIALOGUE" ) {
        const std::vector<talk_scope::answer> &answers = talk->answers;
        int wanted = -1;
        if( words.size() == 2 && words[1].find_first_not_of( "0123456789" ) == std::string::npos ) {
            wanted = number( 1, 0 );
        } else {
            for( size_t i = 0; i < answers.size() && wanted < 0; ++i ) {
                if( answers[i].enabled && lcmatch( plain( answers[i].text ), line.substr( 5 ) ) ) {
                    wanted = static_cast<int>( i );
                }
            }
        }
        if( wanted < 0 || wanted >= static_cast<int>( answers.size() ) || !answers[wanted].enabled ) {
            reply_error( "there is no such answer to give" );
            return wait_result::idle;
        }
        talk->selected = wanted;
        running_command cmd;
        cmd.name = name;
        cmd.steps.emplace_back( "CONFIRM" );
        begin( std::move( cmd ) );
    } else if( name == "pick" && words.size() >= 2 ) {
        if( !menu ) {
            reply_error( "no list menu is open" );
            return wait_result::idle;
        }
        int wanted = -1;
        if( words.size() == 2 &&
            words[1].find_first_not_of( "0123456789" ) == std::string::npos ) {
            wanted = number( 1, 0 );
        } else {
            for( size_t i = 0; i < menu->entries.size() && wanted < 0; ++i ) {
                if( menu->entries[i].enabled &&
                    lcmatch( plain( menu->entries[i].txt ), line.substr( 5 ) ) ) {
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
    } else if( name == "goto" && words.size() >= 2 ) {
        if( !in_game() || category() != "DEFAULTMODE" ) {
            reply_error( "goto only works on the main map" );
            return wait_result::idle;
        }
        avatar &u = get_avatar();
        size_t at = 1;
        const tripoint_bub_ms target = tile_argument( words, at );
        // "indoors": not one step into the open, for whoever is too badly hurt to meet somebody there
        const bool indoors = words.back() == "indoors";
        if( indoors ) {
            words.pop_back();
        }
        const auto keeps_out = [indoors]( const tripoint_bub_ms & p ) {
            return g->is_dangerous_tile( p ) || ( indoors && !under_roof( p ) );
        };
        std::string why;
        std::string on_arrival;
        const auto route_to = [&]( const tripoint_bub_ms & to, int near ) {
            return g->safe_route_to( u, to, near, [&why]( const std::string & msg ) {
                why = msg;
            } );
        };
        std::optional<std::vector<tripoint_bub_ms>> route;
        if( indoors ) {
            if( rl_dist( u.pos_bub(), target ) <= static_cast<int>( number( at, 0 ) ) ) {
                route.emplace();
            } else {
                route = get_map().route( u.pos_bub(), pathfinding_target{ target, number( at, 0 ) },
                                         u.get_pathfinding_settings(),
                [&]( const tripoint_bub_ms & p ) {
                    return keeps_out( p ) || !( knows_tile( p ) || u.sees( get_map(), p ) );
                } );
                if( route->empty() ) {
                    reply_error( "stays indoors: no way there under a roof that you know of" +
                                 fades_in_the_way( u.pos_bub(), pathfinding_target{ target, number( at, 0 ) },
                    [&]( const tripoint_bub_ms & p ) {
                        return !under_roof( p ) || !( knows_tile( p ) || u.sees( get_map(), p ) );
                    } ) );
                    return wait_result::idle;
                }
            }
        } else if( u.sees( get_map(), target ) ) {
            if( rl_dist( u.pos_bub(), target ) <= static_cast<int>( number( at, 0 ) ) ) {
                route.emplace();  // already there
            } else {
                route = route_to( target, number( at, 0 ) );
            }
        } else if( knows_tile( target ) ) {
            // Out of sight but remembered: go there by the tiles that are known.
            const auto known_route = [&]( bool in_the_dark ) {
                return get_map().route( u.pos_bub(), pathfinding_target{ target, number( at, 0 ) },
                                        u.get_pathfinding_settings(),
                [&]( const tripoint_bub_ms & p ) {
                    return g->is_dangerous_tile( p ) || !knows_tile( p ) ||
                           ( in_the_dark && is_lit_at_night( u, p ) );
                } );
            };
            std::vector<tripoint_bub_ms> known = known_route( true );
            if( known.empty() ) {
                known = known_route( false );  // through the lamplight, if there is no other way
            }
            if( known.empty() ) {
                why = "no way there that you know of";
            } else {
                route = known;
            }
        } else if( const std::optional<tripoint_bub_ms> closer = seen_tile_toward( target ) ) {
            // As a player would: walk to the edge of what is in sight, then look again.
            route = route_to( *closer, 0 );
            on_arrival = "the destination is out of sight, this is as near as you can see; "
                         "look and go on from here";
        } else {
            why = "the destination is out of sight, and no tile in sight is nearer to it";
        }
        bool wades = false;
        if( !route ) {
            // Sludge only slows: better to wade through it than to stay locked in.
            const std::vector<tripoint_bub_ms> through = get_map().route( u.pos_bub(),
                    pathfinding_target{ target, number( at, 0 ) }, u.get_pathfinding_settings(),
            [&]( const tripoint_bub_ms & p ) {
                return ( g->is_dangerous_tile( p ) && !only_sludge( p ) ) ||
                       !( knows_tile( p ) || u.sees( get_map(), p ) );
            } );
            if( !through.empty() ) {
                route = through;
                wades = true;
            }
        }
        if( !route ) {
            reply_error( ( why.empty() ? "no route" : why ) +
                         fades_in_the_way( u.pos_bub(), pathfinding_target{ target, number( at, 0 ) },
            [&]( const tripoint_bub_ms & p ) {
                return !( knows_tile( p ) || u.sees( get_map(), p ) );
            } ) );
            return wait_result::idle;
        }
        // Nobody walks through a monster, and past the arms of a hostile one only if there is no other way.
        const auto in_the_way = [&u]( const tripoint_bub_ms & p, const int reach ) {
            const Creature *const who = g->get_creature_if( [&]( const Creature & c ) {
                return &c != &u && rl_dist( c.pos_bub(), p ) <=
                       ( c.attitude_to( u ) == Creature::Attitude::HOSTILE ? reach : 0 ) && u.sees( get_map(), c );
            } );
            return who;
        };
        for( const int reach : {
                 1, 0
             } ) {
            if( route->size() < 2 || in_the_way( route->back(), reach ) ||
            std::none_of( route->begin(), route->end(), [&]( const tripoint_bub_ms & p ) {
            return in_the_way( p, reach ) != nullptr;
            } ) ) {
                continue;
            }
            const std::vector<tripoint_bub_ms> around = get_map().route( u.pos_bub(),
                    pathfinding_target::point( route->back() ), u.get_pathfinding_settings(),
            [&]( const tripoint_bub_ms & p ) {
                return keeps_out( p ) || in_the_way( p, reach ) ||
                       !( knows_tile( p ) || u.sees( get_map(), p ) );
            } );
            if( !around.empty() ) {
                route = around;
                break;
            }
        }
        // What is dragged stays behind at a window, a car or deep water: go round those.
        // A shut door bears nothing, but it is opened before anything is dragged into it.
        const auto loses_load = []( const tripoint_bub_ms & p ) {
            map &here = get_map();
            const bool opens = here.has_flag_ter( ter_furn_flag::TFLAG_DOOR, p ) && here.ter( p )->open &&
                               !here.has_furn( p );
            return ( !opens && !here.can_put_items( p ) ) || here.veh_at( p ) ||
                   here.has_flag( ter_furn_flag::TFLAG_DEEP_WATER, p );
        };
        if( u.is_hauling() && std::any_of( route->begin(), route->end(), loses_load ) ) {
            const std::vector<tripoint_bub_ms> round = get_map().route( u.pos_bub(),
                    pathfinding_target::point( route->back() ), u.get_pathfinding_settings(),
            [&]( const tripoint_bub_ms & p ) {
                return keeps_out( p ) || loses_load( p ) || in_the_way( p, 1 ) ||
                       !( knows_tile( p ) || u.sees( get_map(), p ) );
            } );
            if( round.empty() ) {
                reply_error( "what you drag cannot follow on any way there that you know of" );
                return wait_result::idle;
            }
            route = round;
        }
        if( const Creature *const blocker = route->empty() ? nullptr : in_the_way( route->front(), 0 ) ) {
            reply_error( blocker->disp_name() + " stands in the only way there" );
            return wait_result::idle;
        }
        const size_t most = number( at + 1, 0 );
        if( most > 0 && route->size() > most ) {
            route->resize( most );
        }
        running_command cmd;
        cmd.name = name;
        cmd.target = get_map().get_abs( route->empty() ? u.pos_bub() : route->back() );
        cmd.on_arrival = on_arrival;
        cmd.wades = wades;
        begin( std::move( cmd ) );
        if( !route->empty() ) {
            u.set_destination( *route );
        }
    } else if( name == "inv" || name == "who" || name == "weigh" || name == "gear" || name == "recipes" || ( name == "info" && words.size() >= 2 ) ) {
        if( !in_game() ) {
            reply_error( "no game is running yet" );
        } else if( name == "info" ) {
            write_info( rest_of_line( line, 1 ) );
        } else {
            reply( [&]( JsonOut & json ) {
                if( name == "inv" ) {
                    write_inventory( json );
                } else if( name == "who" ) {
                    write_who( json );
                } else if( name == "weigh" ) {
                    write_weights( json );
                } else if( name == "gear" ) {
                    write_gear( json );
                } else {
                    write_recipes( json, rest_of_line( line, 1 ) );
                }
            } );
        }
    } else if( name == "treat" ) {
        if( !in_game() || category() != "DEFAULTMODE" ) {
            reply_error( "treat only works on the main map" );
            return wait_result::idle;
        }
        return treat( rest_of_line( line, 1 ) );
    } else if( name == "haul" ) {
        if( !in_game() || category() != "DEFAULTMODE" ) {
            reply_error( "haul only works on the main map" );
            return wait_result::idle;
        }
        return haul( line, words );
    } else if( ( name == "drop" || name == "eat" || name == "use" || name == "wear" ||
                 name == "takeoff" || name == "wield" || name == "apart" || name == "read" || name == "reload" ) && words.size() >= 2 ) {
        if( !in_game() || category() != "DEFAULTMODE" ) {
            reply_error( name + " only works on the main map" );
            return wait_result::idle;
        }
        if( name == "drop" ) {
            return drop_items( line, words );
        }
        if( words[1][0] == '@' && words.size() >= 3 ) {
            size_t at = 1;
            const tripoint_bub_ms tile = tile_argument( words, at );
            return use_named( name, rest_of_line( line, at ), tile );
        }
        return use_named( name, rest_of_line( line, 1 ) );
    } else if( ( name == "take" || name == "travel" || name == "make" || name == "build" ) &&
               words.size() >= 2 ) {
        if( !in_game() || category() != "DEFAULTMODE" ) {
            reply_error( name + " only works on the main map" );
            return wait_result::idle;
        }
        return name == "take" ? take_items( line, words ) :
               name == "travel" ? travel( line, words ) :
               name == "build" ? build( line, words ) : make( line, words );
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

int quiet_every()
{
    static const int every = []() {
        const char *const given = std::getenv( "CDDA_QUIET" );
        const int n = given ? std::atoi( given ) : 1;
        // What happens once a minute must still fall on a full turn.
        return n > 1 && n <= 30 && 60 % n == 0 ? n : 1;
    }();
    return enabled() ? every : 1;
}

std::string pressing_need()
{
    const avatar &u = get_avatar();
    static const activity_id ACT_TRY_SLEEP( "ACT_TRY_SLEEP" );
    if( u.activity.id() == ACT_TRY_SLEEP || !calendar::once_every( 1_hours ) ) {
        return {};
    }
    const char *need = u.get_thirst() > 240 ? "drink" :
                       u.get_hunger() >= 300 && u.get_stored_kcal() < u.get_healthy_kcal() * 8 / 10 ? "eat" :
                       u.get_sleepiness() >= sleepiness_levels::DEAD_TIRED ? "sleep" : nullptr;
    return need ? string_format( "You should %s before going on.", need ) : std::string();
}

void report_error( const std::string &text )
{
#if defined(__GLIBC__)
    std::array<void *, 40> frames;
    const int count = backtrace( frames.data(), static_cast<int>( frames.size() ) );
    char **const names = backtrace_symbols( frames.data(), count );
    std::string stack;
    for( int i = 1; names && i < count; ++i ) {
        stack += string_format( "\n    %s", names[i] );
    }
    free( names ); // NOLINT( cppcoreguidelines-no-malloc )
    DebugLog( D_ERROR, D_MAIN ) << "call stack:" << stack;
#endif
    if( g ) {
        add_msg( m_bad, "Error in the game itself: %s", text );
    }
}

void turn_passes()
{
    if( running && ( running->name == "goto" || running->name == "travel" ) && in_game() ) {
        notice( *running );
        watch_the_way( *running );
    }
    if( !film.dir.empty() && in_game() && calendar::turn >= film.due ) {
        film_frame();
    }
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
        if( running->wades && running->done < 5000 && category() == "YESNO" ) {
            ++running->done;
            running->timeouts = 0;
            pending_action = "YES";
            has_pending_action = true;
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
        if( cmd.target_omt && cmd.stopped.empty() && in_game() &&
            get_avatar().pos_abs_omt() != *cmd.target_omt ) {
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
            if( !cmd.note.empty() ) {
                json.member( "note", cmd.note );
            }
            if( !cmd.noticed.empty() ) {
                json.member( "noticed" );
                json.start_array();
                for( const auto &[at, name] : cmd.noticed ) {
                    json.start_object();
                    json.member( "x", at.x() );
                    json.member( "y", at.y() );
                    json.member( "z", at.z() );
                    json.member( "name", name );
                    json.end_object();
                }
                json.end_array();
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

talk_scope::talk_scope( std::string with, std::string looks, std::string opinion, std::string said,
                        std::vector<answer> answers, int &selected ) :
    with( std::move( with ) ), looks( std::move( looks ) ), opinion( std::move( opinion ) ),
    said( std::move( said ) ), answers( std::move( answers ) ), selected( selected ), previous( talk )
{
    talk = this;
}

talk_scope::~talk_scope()
{
    talk = previous;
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

int quiet_every()
{
    return 1;
}

void report_error( const std::string & ) {}

void turn_passes() {}

std::string pressing_need()
{
    return {};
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

talk_scope::talk_scope( std::string, std::string, std::string, std::string, std::vector<answer>,
                        int &selected ) : selected( selected ), previous( nullptr ) {}
talk_scope::~talk_scope() = default;
void record_window( const catacurses::window & ) {}

#endif // CATA_AGENT_INTERFACE

} // namespace agent
