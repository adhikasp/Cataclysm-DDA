#pragma once
#ifndef CATA_SRC_AGENT_INTERFACE_H
#define CATA_SRC_AGENT_INTERFACE_H

#include <string>
#include <vector>

class input_context;
class uilist;

namespace catacurses
{
class window;
} // namespace catacurses

/**
 * Lets another program (an AI agent, a script) play the game over a unix socket.
 *
 * Everything runs on the main thread: whenever the game would wait for the
 * keyboard it waits for a command here instead, so a reply always describes a
 * game that is standing still. One text line in, one JSON line out.
 * The protocol is documented in doc/AGENT_INTERFACE.md.
 */
namespace agent
{

/** Start listening on @p socket_path. Call once, before the first input wait. */
void init( const std::string &socket_path );
bool enabled();
/** Whether the action just given is the first step of a walk whose route must be kept. */
bool starts_walk();

/** Once a turn: on a walk the survivor looks around for food and ripe plants, and a film gets its next picture. */
void turn_passes();

enum class wait_result : int {
    /** Nothing to hand over yet; pump window events and call again. */
    idle,
    /** Return a timeout from the input wait, so animations and menus advance. */
    timeout,
    /** Keys were queued as window events. */
    keys,
};

/**
 * Called by the input wait while it has no input.
 * @param inputdelay the wait's timeout in ms, negative when it blocks.
 */
wait_result wait_for_command( int inputdelay );

/** What the game is reading input for right now. */
struct reading_context {
    input_context *ctxt;
    const std::string *category;
    const std::vector<std::string> *actions;
};

/** Tells the interface which context is reading input, for the scope's lifetime. */
class context_scope
{
    public:
        context_scope( input_context &ctxt, const std::string &category,
                       const std::vector<std::string> &actions );
        ~context_scope();
        context_scope( const context_scope & ) = delete;
        context_scope &operator=( const context_scope & ) = delete;
    private:
        const reading_context *previous;
        reading_context current;
};

/** Same for the list menu being shown. */
class menu_scope
{
    public:
        explicit menu_scope( uilist &menu );
        ~menu_scope();
        menu_scope( const menu_scope & ) = delete;
        menu_scope &operator=( const menu_scope & ) = delete;
    private:
        uilist *previous;
};

/** Lets `state` read what the other one said and `pick` choose an answer, for as long as it exists. */
class talk_scope
{
    public:
        struct answer {
            std::string text;
            bool enabled = true;
        };
        /** @p selected is the answer the game takes on CONFIRM. */
        talk_scope( std::string with, std::string looks, std::string opinion, std::string said,
                    std::vector<answer> answers, int &selected );
        ~talk_scope();
        talk_scope( const talk_scope & ) = delete;
        talk_scope &operator=( const talk_scope & ) = delete;

        std::string with;
        std::string looks;
        std::string opinion;
        std::string said;
        std::vector<answer> answers;
        int &selected;
    private:
        talk_scope *previous;
};

/** An action the agent asked for by name, or nullptr. Cleared by the call. */
const std::string *take_action();
/** Whether the last input was such an action, so that no key event goes with it. */
bool action_given();

/** Once an hour: what he should see to before going on with something long, or an empty text. */
std::string pressing_need();

/** Remember the text of a curses window that was just drawn. */
void record_window( const catacurses::window &w );

/** Tells of an error in the game without waiting for a key; the call stack goes to debug.log. */
void report_error( const std::string &text );

/**
 * Quiet turns: while he sleeps or works at something long and nothing goes on
 * around him, the costly parts of a turn (vision, fields, items, vehicles, body
 * temperature) run only every CDDA_QUIET turns and then count for all of them.
 */
struct quiet_turns {
    /** How many turns the pass under way counts for; 1 unless turns were left out. */
    int step = 1;
    /** Set by such a pass when something in it acts by the turn, so that none may be left out. */
    bool busy_fields = false;
    bool busy_items = false;
    bool busy_vehicles = false;
    /** This turn leaves the costly parts out. */
    bool skipping = false;
};
extern quiet_turns quiet;
/** Every how many turns the costly parts run, from CDDA_QUIET; 1 means always. */
int quiet_every();

/** Set by the SDL front end: queue one key press as real window events. */
extern bool ( *push_key )( const std::string &name );

} // namespace agent

#endif // CATA_SRC_AGENT_INTERFACE_H
