/* (Wonder, Switch 2 main ec47e6f8) The Cheats tab's Yoshi & Nabbit damage, in the game. The lifted code calls these
   (nx2/oot_patches.py, patch_wonder_player_damage); what to do with a hit is host/wonder_damage.h's. Nothing is written
   to the save: the state is here, per player, and gone with the process.

   The game's layout used here: a damage component's actor at +0x10; its health at +0x38 (s16); the pending hit's cost at
   +0x90 (s16), reaction +0x9c, death type +0xa0, table switch +0xa8. An actor's components at +0x210 (count +0x208):
   PlayerComponent 0x24, damage reaction 0x2b. PlayerComponent: player number +0xc8, character type +0xd0. The player
   manager ([global]+0x50) keeps a death flag per player number at +0xf68, two bytes each. */
#include "hos.h"
#include "wonder_damage.h"
#include "../gpu/vk/vk_api.h"   /* (HOS_OPT_WONDER_PLAYER_DAMAGE) */
#include <windows.h>
#include <string.h>

int rx_option(int id, int otherwise);
int hos_wonder_online_now(void);   /* (host/nn_vi.c) */
extern volatile uint64_t hos_step_info_addr;   /* (host/mkw_glue.c: the frame's step) */

static SRWLOCK wd_lock = SRWLOCK_INIT;
static WdPlayer wd_players[WD_PLAYERS];
static volatile int wd_dirty;   /* (some state may be left: clear it when the cheat goes off) */

static int wd_mode(void) {
    /* (never while online play is active, whatever the menu holds) */
    const int mode = hos_wonder_online_now() ? WD_OFF : rx_option(HOS_OPT_WONDER_PLAYER_DAMAGE, WD_OFF);
    if (mode == WD_ONE_HIT || mode == WD_TWO_HITS) return mode;
    if (wd_dirty) {
        AcquireSRWLockExclusive(&wd_lock);
        memset(wd_players, 0, sizeof wd_players);
        wd_dirty = 0;
        ReleaseSRWLockExclusive(&wd_lock);
    }
    return WD_OFF;
}

/* The Yoshi or Nabbit this damage component belongs to: its player number, or -1 */
static int wd_owner(Ctx *c, uint64_t component, int *who) {
    const uint64_t actor = component ? recomp_load64(c, component + 0x10) : 0;
    const uint64_t list = actor ? recomp_load64(c, actor + 0x210) : 0;
    if (!list || recomp_load32(c, actor + 0x208) <= 0x2b || recomp_load64(c, list + 0x2b * 8) != component) return -1;
    const uint64_t player = recomp_load64(c, list + 0x24 * 8);
    if (!player) return -1;
    const uint32_t number = (uint32_t)recomp_load32(c, player + 0xc8);
    *who = wd_character((uint32_t)recomp_load32(c, player + 0xd0));
    return number < WD_PLAYERS && *who ? (int)number : -1;
}

static float wd_step(Ctx *c) {
    const uint64_t at = hos_step_info_addr;
    const uint32_t bits = at ? (uint32_t)recomp_load32(c, at) : 0;
    float step = 1.0f;
    if (bits) memcpy(&step, &bits, 4);
    return step > 0.0f && step <= 4.0f ? step : 1.0f;
}

void hos_wonder_damage_tick(Ctx *c, uint64_t component, uint64_t manager_global) {
    const int mode = wd_mode();
    int who, n;
    if (mode == WD_OFF || (n = wd_owner(c, component, &who)) < 0) return;
    const uint64_t holder = recomp_load64(c, manager_global);
    const uint64_t manager = holder ? recomp_load64(c, holder + 0x50) : 0;
    const int dead = manager ? (int)recomp_load8(c, manager + 0xf68 + 2 * (uint64_t)n) & 1 : 0;
    const int health = (int16_t)recomp_load16(c, component + 0x38);
    AcquireSRWLockExclusive(&wd_lock);
    if (wd_players[n].hurt && (dead || health <= 0)) hos_log("damage: player %d died: full again", n + 1);
    wd_tick(&wd_players[n], mode, component, dead, health, wd_step(c));
    wd_dirty = 1;
    ReleaseSRWLockExclusive(&wd_lock);
}

void hos_wonder_damage_hit(Ctx *c, uint64_t component) {
    const int mode = wd_mode();
    int who, n;
    if (mode == WD_OFF || (n = wd_owner(c, component, &who)) < 0) return;
    WdHit hit = {(int16_t)recomp_load16(c, component + 0x90), (int)recomp_load32(c, component + 0x9c),
                 (int)recomp_load32(c, component + 0xa0), (int)recomp_load32(c, component + 0xa8)};
    const WdHit was = hit;
    const int health = (int16_t)recomp_load16(c, component + 0x38);
    AcquireSRWLockExclusive(&wd_lock);
    const WdResult result = wd_hit(&wd_players[n], mode, who, health, &hit);
    wd_dirty = 1;
    ReleaseSRWLockExclusive(&wd_lock);
    if (result != WD_UNTOUCHED) {
        recomp_store16(c, component + 0x90, (uint16_t)hit.damage);
        recomp_store32(c, component + 0x9c, (uint32_t)hit.reaction);
        recomp_store32(c, component + 0xa0, (uint32_t)hit.death);
        recomp_store32(c, component + 0xa8, (uint32_t)hit.transition);
    }
    /* (every hit the game applies to them, counted or not: a test run's log tells which kinds arrive. An empty request,
       cost 0 and no reaction, is not one) */
    static volatile LONG said;
    if (result != WD_SWALLOWED && (was.damage > 0 || was.reaction > WD_IGNORE) && InterlockedIncrement(&said) <= 400)
        hos_log("damage: player %d (%s) cost %d reaction %d death %d table %d health %d: %s", n + 1,
                who == WD_YOSHI ? "Yoshi" : "Nabbit", was.damage, was.reaction, was.death, was.transition, health,
                result == WD_KILL ? "lethal" : result == WD_HURT ? "first of two" : "the game's");
}

void hos_wonder_damage_reset(Ctx *c, uint64_t component) {
    (void)c;
    if (!wd_dirty) return;
    AcquireSRWLockExclusive(&wd_lock);
    for (int n = 0; n < WD_PLAYERS; n++)
        if (wd_players[n].component == component) wd_clear(&wd_players[n]);
    ReleaseSRWLockExclusive(&wd_lock);
}

/* The standard power-ups' actors (the Koopa fights' copies included). Not the Super Star or the 1-Up. */
static int wd_power_up(const char *name) {
    static const char *const names[] = {"ItemKinoko", "ItemKinokoKoopaJr", "ItemFireFlower", "ItemElephantSuit",
                                        "ItemElephantSuitKoopa", "ItemKoopalingsElephantSuit", "ItemDrillSuit",
                                        "ItemAwaFlower", "ItemAwaFlowerKoopa", "ItemFlowerPlayerFlower",
                                        "ItemKoopalingsFlowerPot"};
    for (unsigned i = 0; i < sizeof names / sizeof *names; i++)
        if (!strcmp(name, names[i])) return 1;
    return 0;
}

/* IsReciveMessagePlayerGetItem, an item's own AI node: +0x40 a player's "got it" arrived, +0x44 which player */
void hos_wonder_item_get(Ctx *c, uint64_t node) {
    if (wd_mode() != WD_TWO_HITS || !(recomp_load8(c, node + 0x40) & 1)) return;
    const uint32_t n = (uint32_t)recomp_load32(c, node + 0x44);
    if (n >= WD_PLAYERS) return;
    const uint64_t ai = recomp_load64(c, node + 8);
    const uint64_t actor = ai ? recomp_load64(c, ai + 8) : 0;
    const uint64_t at = actor ? recomp_load64(c, actor + 0x138) : 0;
    const char *const name = at ? (const char *)GP(at) : "";
    const int heals = wd_power_up(name);
    AcquireSRWLockExclusive(&wd_lock);
    const int was_hurt = wd_players[n].hurt;
    if (heals) wd_heal(&wd_players[n]);
    ReleaseSRWLockExclusive(&wd_lock);
    if (was_hurt) hos_log("damage: player %u got %.40s: %s", n + 1, name, heals ? "full again" : "no healing");
}
