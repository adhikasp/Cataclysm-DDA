#include "storyteller.h"

#include <sstream>

// OpenSSL defines SCT as a typedef which conflicts with the game's SCT variable
// in output.h. We rename OpenSSL's SCT to avoid the conflict.
#ifdef CPPHTTPLIB_OPENSSL_SUPPORT
#define SCT OPENSSL_SCT
#include "third-party/httplib/httplib.h"
#undef SCT
#else
#include "third-party/httplib/httplib.h"
#endif

#include "avatar.h"
#include "calendar.h"
#include "character.h"
#include "creature.h"
#include "creature_tracker.h"
#include "game.h"
#include "map_scale_constants.h"
#include "memory_fast.h"
#include "map.h"
#include "messages.h"
#include "monster.h"
#include "mtype.h"
#include "npc.h"
#include "options.h"
#include "overmap.h"
#include "overmapbuffer.h"
#include "weather.h"
#include "weather_type.h"

namespace storyteller
{

// Cached narration text
static std::string cached_narration;

// Turn when last narration was generated
static time_point last_narration_turn = calendar::turn_zero;

// Build JSON payload for OpenRouter API
static std::string build_api_payload( const std::string &system_prompt,
                                      const std::string &user_prompt,
                                      const std::string &model )
{
    // Manual JSON construction to avoid dependency issues
    // Escape special characters in strings
    auto escape_json = []( const std::string & s ) -> std::string {
        std::string result;
        result.reserve( s.size() + 10 );
        for( char c : s )
        {
            switch( c )
            {
                case '"':
                    result += "\\\"";
                    break;
                case '\\':
                    result += "\\\\";
                    break;
                case '\n':
                    result += "\\n";
                    break;
                case '\r':
                    result += "\\r";
                    break;
                case '\t':
                    result += "\\t";
                    break;
                default:
                    result += c;
            }
        }
        return result;
    };

    std::ostringstream json;
    json << "{";
    json << "\"model\":\"" << escape_json( model ) << "\",";
    json << "\"messages\":[";
    json << "{\"role\":\"system\",\"content\":\"" << escape_json( system_prompt ) << "\"},";
    json << "{\"role\":\"user\",\"content\":\"" << escape_json( user_prompt ) << "\"}";
    json << "],";
    json << "\"max_tokens\":150,";
    json << "\"temperature\":0.8";
    json << "}";

    return json.str();
}

// Parse the response from OpenRouter API to extract the message content
static std::string parse_api_response( const std::string &response )
{
    // Simple JSON parsing for the response
    // Looking for: {"choices":[{"message":{"content":"..."}}]}

    const std::string content_key = "\"content\":\"";
    size_t pos = response.find( content_key );
    if( pos == std::string::npos ) {
        return "";
    }

    pos += content_key.length();
    std::string result;

    // Parse the escaped string content
    while( pos < response.size() ) {
        char c = response[pos];
        if( c == '"' ) {
            // End of string
            break;
        } else if( c == '\\' && pos + 1 < response.size() ) {
            // Escape sequence
            char next = response[pos + 1];
            switch( next ) {
                case 'n':
                    result += '\n';
                    break;
                case 'r':
                    result += '\r';
                    break;
                case 't':
                    result += '\t';
                    break;
                case '"':
                    result += '"';
                    break;
                case '\\':
                    result += '\\';
                    break;
                default:
                    result += next;
            }
            pos += 2;
        } else {
            result += c;
            pos++;
        }
    }

    return result;
}

// Get a mysterious hint about a creature type without revealing too much
static std::string get_creature_hint( const Creature &critter )
{
    // Check if it's a monster
    const monster *mon = dynamic_cast<const monster *>( &critter );
    if( mon ) {
        const mtype &type = *mon->type;
        // Use size and general category for hints
        if( type.size == creature_size::tiny ) {
            return "something small skittering";
        } else if( type.size == creature_size::small ) {
            return "a small shape moving";
        } else if( type.size == creature_size::medium ) {
            return "a humanoid figure lurking";
        } else if( type.size == creature_size::large ) {
            return "something large shifting";
        } else if( type.size == creature_size::huge ) {
            return "a massive presence looming";
        }
    }

    // Check if it's an NPC
    const npc *np = dynamic_cast<const npc *>( &critter );
    if( np ) {
        return "someone nearby";
    }

    return "something stirring";
}

// Gather player status summary
static std::string get_player_status_summary( const avatar &player )
{
    std::ostringstream status;

    // Health status
    int hp_percent = ( player.get_hp() * 100 ) / player.get_hp_max();
    if( hp_percent >= 90 ) {
        status << "healthy";
    } else if( hp_percent >= 60 ) {
        status << "lightly wounded";
    } else if( hp_percent >= 30 ) {
        status << "injured";
    } else {
        status << "critically wounded";
    }

    // Stamina
    int stamina_percent = ( player.get_stamina() * 100 ) / player.get_stamina_max();
    if( stamina_percent < 30 ) {
        status << ", exhausted";
    } else if( stamina_percent < 60 ) {
        status << ", tired";
    }

    // Hunger (via satiation)
    int hunger = player.get_hunger();
    if( hunger > 200 ) {
        status << ", starving";
    } else if( hunger > 100 ) {
        status << ", hungry";
    }

    // Thirst
    int thirst = player.get_thirst();
    if( thirst > 200 ) {
        status << ", dehydrated";
    } else if( thirst > 100 ) {
        status << ", thirsty";
    }

    // Pain
    int pain = player.get_perceived_pain();
    if( pain > 50 ) {
        status << ", in severe pain";
    } else if( pain > 20 ) {
        status << ", in pain";
    }

    return status.str();
}

game_context gather_context( const avatar &player )
{
    game_context ctx;

    // Location name
    const tripoint_abs_omt player_omt = player.pos_abs_omt();
    const oter_id &terrain = overmap_buffer.ter( player_omt );
    ctx.location_name = terrain->get_name( om_vision_level::full );

    // Weather
    const weather_manager &weather = get_weather();
    ctx.weather_description = weather.weather_id->name.translated();

    // Time of day
    const time_point now = calendar::turn;
    const int hour = to_hours<int>( time_past_midnight( now ) );
    if( hour >= 5 && hour < 7 ) {
        ctx.time_of_day = "dawn";
    } else if( hour >= 7 && hour < 12 ) {
        ctx.time_of_day = "morning";
    } else if( hour >= 12 && hour < 14 ) {
        ctx.time_of_day = "midday";
    } else if( hour >= 14 && hour < 17 ) {
        ctx.time_of_day = "afternoon";
    } else if( hour >= 17 && hour < 20 ) {
        ctx.time_of_day = "evening";
    } else if( hour >= 20 && hour < 22 ) {
        ctx.time_of_day = "dusk";
    } else {
        ctx.time_of_day = "night";
    }

    // Player status
    ctx.player_status = get_player_status_summary( player );

    // Visible creatures
    std::vector<Creature *> visible = player.get_visible_creatures( MAX_VIEW_DISTANCE );
    for( const Creature *critter : visible ) {
        if( critter ) {
            ctx.visible_creatures.push_back( critter->get_name() );
        }
    }

    // Fog of war hints - creatures just outside view range
    creature_tracker &tracker = get_creature_tracker();
    const int sight_range = player.sight_range( g->light_level( player.posz() ) );

    // Check for creatures in the "danger zone" just outside vision
    for( const shared_ptr_fast<monster> &mon_ptr : tracker.get_monsters_list() ) {
        if( !mon_ptr ) {
            continue;
        }
        const monster &mon = *mon_ptr;
        int dist = rl_dist( player.pos_abs(), mon.pos_abs() );
        // Creatures just outside sight range but within danger proximity
        if( dist > sight_range && dist <= sight_range + 10 ) {
            // Only add hints for hostile creatures
            if( mon.attitude_to( player ) == Creature::Attitude::HOSTILE ) {
                ctx.nearby_hints.push_back( get_creature_hint( mon ) );
            }
        }
    }

    // Recent messages/events
    auto recent = Messages::recent_messages( 10 );
    for( const auto &msg : recent ) {
        ctx.recent_events.push_back( msg.first );
    }

    return ctx;
}

std::string generate_narration( const game_context &ctx )
{
    // Check if enabled and has API key
    if( !is_enabled() ) {
        return "";
    }

    std::string api_key = get_option<std::string>( "STORYTELLER_API_KEY" );
    std::string model = get_option<std::string>( "STORYTELLER_MODEL" );

    if( api_key.empty() ) {
        return "[Storyteller: No API key configured]";
    }

    // Build system prompt
    std::string system_prompt =
        "You are a dramatic narrator for Cataclysm: Dark Days Ahead, a post-apocalyptic survival game. "
        "Narrate what's happening in 2-3 atmospheric sentences. Be concise but evocative. "
        "Use present tense. Don't reveal information the player wouldn't know. "
        "Focus on mood, tension, and survival themes.";

    // Build user prompt with context
    std::ostringstream user_prompt;
    user_prompt << "Current situation:\n";
    user_prompt << "- Location: " << ctx.location_name << "\n";
    user_prompt << "- Time: " << ctx.time_of_day << "\n";
    user_prompt << "- Weather: " << ctx.weather_description << "\n";
    user_prompt << "- Survivor status: " << ctx.player_status << "\n";

    if( !ctx.visible_creatures.empty() ) {
        user_prompt << "- Visible threats: ";
        for( size_t i = 0; i < ctx.visible_creatures.size() && i < 5; i++ ) {
            if( i > 0 ) {
                user_prompt << ", ";
            }
            user_prompt << ctx.visible_creatures[i];
        }
        if( ctx.visible_creatures.size() > 5 ) {
            user_prompt << " and others";
        }
        user_prompt << "\n";
    }

    if( !ctx.nearby_hints.empty() ) {
        user_prompt << "- Sensed nearby (unseen): ";
        for( size_t i = 0; i < ctx.nearby_hints.size() && i < 3; i++ ) {
            if( i > 0 ) {
                user_prompt << ", ";
            }
            user_prompt << ctx.nearby_hints[i];
        }
        user_prompt << "\n";
    }

    if( !ctx.recent_events.empty() ) {
        user_prompt << "- Recent events: ";
        for( size_t i = 0; i < ctx.recent_events.size() && i < 5; i++ ) {
            if( i > 0 ) {
                user_prompt << "; ";
            }
            user_prompt << ctx.recent_events[i];
        }
        user_prompt << "\n";
    }

    user_prompt << "\nNarrate this moment:";

    // Build API payload
    std::string payload = build_api_payload( system_prompt, user_prompt.str(), model );

    // Make HTTP request to OpenRouter
#ifdef CPPHTTPLIB_OPENSSL_SUPPORT
    httplib::Client cli( "https://openrouter.ai" );
    cli.set_connection_timeout( 30 );
    cli.set_read_timeout( 60 );

    httplib::Headers headers = {
        { "Authorization", "Bearer " + api_key },
        { "Content-Type", "application/json" },
        { "HTTP-Referer", "https://github.com/CleverRaven/Cataclysm-DDA" },
        { "X-Title", "CDDA Storyteller" }
    };

    auto res = cli.Post( "/api/v1/chat/completions", headers, payload, "application/json" );

    if( res && res->status == 200 ) {
        return parse_api_response( res->body );
    } else if( res ) {
        return "[Storyteller: API error " + std::to_string( res->status ) + "]";
    } else {
        return "[Storyteller: Connection failed]";
    }
#else
    return "[Storyteller: HTTPS not available - rebuild with OpenSSL support]";
#endif
}

std::string get_current_narration()
{
    return cached_narration;
}

bool request_narration()
{
    if( !g ) {
        return false;
    }

    avatar &player = get_avatar();
    game_context ctx = gather_context( player );
    std::string narration = generate_narration( ctx );

    if( !narration.empty() ) {
        cached_narration = narration;
        mark_narrated();
        return true;
    }

    return false;
}

bool is_enabled()
{
    return get_option<bool>( "STORYTELLER_ENABLED" );
}

bool should_auto_narrate()
{
    if( !is_enabled() ) {
        return false;
    }

    int interval = get_option<int>( "STORYTELLER_AUTO_INTERVAL" );
    if( interval <= 0 ) {
        return false;
    }

    time_duration since_last = calendar::turn - last_narration_turn;
    return to_turns<int>( since_last ) >= interval;
}

void mark_narrated()
{
    last_narration_turn = calendar::turn;
}

time_point get_last_narration_turn()
{
    return last_narration_turn;
}

} // namespace storyteller

