#pragma once
#ifndef CATA_SRC_NIGHT_LIGHT_H
#define CATA_SRC_NIGHT_LIGHT_H

#include "coords_fwd.h"

class Character;

// Ground under a lamp at night, as far as @p who can see it: walkers there are seen from afar.
bool is_lit_at_night( const Character &who, const tripoint_bub_ms &p );

#endif // CATA_SRC_NIGHT_LIGHT_H
