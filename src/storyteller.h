#pragma once
#ifndef CATA_SRC_STORYTELLER_H
#define CATA_SRC_STORYTELLER_H

#include <string>
#include <vector>

#include "calendar.h"

class avatar;

namespace storyteller
{

// Game context structure for LLM prompt
struct game_context {
    std::string location_name;
    std::string weather_description;
    std::string time_of_day;
    std::string player_status;
    std::vector<std::string> visible_creatures;
    std::vector<std::string> nearby_hints;  // Fog of war hints
    std::vector<std::string> recent_events;
};

// Gather current game context for narration
game_context gather_context( const avatar &player );

// Generate a narration string using the LLM
// Returns empty string on failure
std::string generate_narration( const game_context &ctx );

// Get the current cached narration text
std::string get_current_narration();

// Request a new narration (blocking call to LLM API)
// Returns true on success, false on failure
bool request_narration();

// Check if storyteller is enabled and configured
bool is_enabled();

// Check if it's time for automatic narration based on turn interval
bool should_auto_narrate();

// Mark that a narration was just generated (resets auto-timer)
void mark_narrated();

// Get the last turn when narration was generated
time_point get_last_narration_turn();

} // namespace storyteller

#endif // CATA_SRC_STORYTELLER_H

