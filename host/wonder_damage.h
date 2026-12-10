/* (Wonder) The Cheats tab's Yoshi & Nabbit damage: the decisions, apart from the guest (host/wonder_damage.c), so
   tests/test_wonder_damage.py runs them. A hit is what the game's damage component is about to apply: its cost in health,
   its reaction (the game's ReactionType, by index), its death type and the reaction table it switches to (-1: none). */
#ifndef WONDER_DAMAGE_H
#define WONDER_DAMAGE_H
#include <stdint.h>

enum { WD_OFF, WD_ONE_HIT, WD_TWO_HITS };
enum { WD_NOBODY, WD_YOSHI, WD_NABBIT };
/* ReactionType's indices in the Switch 2 main module's own hash table */
enum { WD_IGNORE = 1, WD_ONLY_EFFECT = 3, WD_KNOCKBACK_SMALL = 16, WD_SHRINK = 24, WD_ELECTRIC = 30 };
enum { WD_PLAYERS = 12 };   /* (the game's PlayerNo) */
#define WD_RECOVERY 120.0f  /* the invulnerability after the first of two hits, in 60 Hz frames of game time */

typedef struct { uint64_t component; float recovery; int hurt, was_dead; } WdPlayer;
typedef struct { int damage, reaction, death, transition; } WdHit;
typedef enum { WD_UNTOUCHED, WD_SWALLOWED, WD_HURT, WD_KILL } WdResult;

/* the character types 8..11 are the four Yoshis, 7 is Nabbit */
static inline int wd_character(uint32_t type) {
    return (type & ~3u) == 8u ? WD_YOSHI : type == 7u ? WD_NABBIT : WD_NOBODY;
}

/* A hit the game would take from Mario but only shows on Yoshi or Nabbit. Yoshi's damaging entries knock back and switch
   to the no-damage table; his harmless knockbacks (bumps) switch to none. Nabbit's only play the effect. */
static inline int wd_qualifies(int who, const WdHit *hit) {
    if (hit->damage > 0) return 0;   /* (it costs health already: an instant-death hazard stays the game's) */
    if (hit->reaction == WD_SHRINK || hit->reaction == WD_ELECTRIC) return 1;
    if (who == WD_YOSHI) return hit->reaction == WD_KNOCKBACK_SMALL && hit->transition >= 0;
    return who == WD_NABBIT && hit->reaction == WD_ONLY_EFFECT;
}

static inline void wd_heal(WdPlayer *p) { p->hurt = 0; }
static inline void wd_clear(WdPlayer *p) { p->hurt = 0; p->recovery = 0; }

/* A player got an item. power_up: one of the actors that heal (wonder_damage.c's list). stock: the "may go to the item
   reserve" flag of the message that gives it. A pickup that heals is used up, so it goes to no reserve; any other keeps
   the game's flag. Returns 1 when it healed. */
static inline int wd_pickup(WdPlayer *p, int mode, int who, int power_up, uint8_t *stock) {
    if (mode != WD_TWO_HITS || who == WD_NOBODY || !power_up || !p->hurt) return 0;
    wd_heal(p);
    *stock = 0;
    return 1;
}

/* A new component starts fresh. The manager's death flag belongs to the slot, not the component. */
static inline void wd_bind(WdPlayer *p, uint64_t component) {
    if (p->component == component) return;
    wd_clear(p);
    p->component = component;
}

/* Once per update of a player's damage component. dead: the game's death flag for this player. step: 60 Hz frames.
   A still-set flag from a death we already handled must not clear a fresh hit after a same-level respawn. */
static inline int wd_tick(WdPlayer *p, int mode, uint64_t component, int dead, int health, float step) {
    wd_bind(p, component);
    const int died = health <= 0 || (dead && !p->was_dead);
    p->was_dead = dead;
    if (died || mode != WD_TWO_HITS) wd_clear(p);
    if (p->recovery > 0 && step > 0) p->recovery = p->recovery > step ? p->recovery - step : 0;
    return died;
}

/* Before the game applies a hit; may rewrite it */
static inline WdResult wd_hit(WdPlayer *p, int mode, int who, int health, WdHit *hit) {
    if (mode == WD_OFF || who == WD_NOBODY || health <= 0) return WD_UNTOUCHED;
    if (hit->damage >= health) { wd_clear(p); return WD_UNTOUCHED; }
    if (!wd_qualifies(who, hit)) return WD_UNTOUCHED;
    if (mode == WD_TWO_HITS && p->recovery > 0) {
        hit->damage = 0, hit->reaction = WD_IGNORE, hit->death = -1, hit->transition = -1;
        return WD_SWALLOWED;
    }
    if (mode == WD_ONE_HIT || p->hurt) {
        wd_clear(p);
        hit->damage = health;
        return WD_KILL;
    }
    p->hurt = 1;
    p->recovery = WD_RECOVERY;
    /* (Nabbit gets Yoshi's knockback. Not his table switch: Nabbit's tables are in another order) */
    if (who == WD_NABBIT) hit->reaction = WD_KNOCKBACK_SMALL;
    return WD_HURT;
}
#endif
