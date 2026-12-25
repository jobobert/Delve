"""Ops for fights.

The first three belong in an NPC's round_script. The rest belong in a fighting style's
passives (on_activate): they change the hit being made, through ctx.combat_ctx, and do
nothing anywhere else.
"""

from __future__ import annotations

from engine.ops import op


@op("if_combat_round")
def if_combat_round(run, min=0):
    """This is round N or later."""
    return run.ctx.round >= min


@op("if_npc_hp")
def if_npc_hp(run, max=0):
    """The creature being fought has this much HP or less."""
    return (run.ctx.npc.get("hp", 0) if run.ctx.npc else 0) <= max


@op("end_combat")
def end_combat(run):
    """Stop the fight. The creature survives."""
    run.ctx.end_combat = run.ctx.npc is not None


# ── Passives ──────────────────────────────────────────────────────────────────

@op("block_damage")
def block_damage(run):
    if (hit := run.ctx.combat_ctx) is not None:
        hit["hit_damage"] = 0
        hit["blocked"]    = True


@op("bonus_damage")
def bonus_damage(run, amount=0):
    if (hit := run.ctx.combat_ctx) is not None:
        hit["hit_damage"] = max(0, hit["hit_damage"] + int(amount))


@op("multiply_damage")
def multiply_damage(run, multiplier=1.0):
    if (hit := run.ctx.combat_ctx) is not None:
        hit["hit_damage"] = int(hit["hit_damage"] * float(multiplier))


@op("reduce_damage")
def reduce_damage(run, percent=0):
    if (hit := run.ctx.combat_ctx) is not None:
        hit["hit_damage"] = max(0, int(hit["hit_damage"] * (1.0 - float(percent) / 100.0)))


@op("counter_damage")
def counter_damage(run, multiplier=0.5):
    """Hit back, for this share of the attacker's own attack."""
    if (hit := run.ctx.combat_ctx) is not None:
        hit["counter_damage"] = hit.get("counter_damage", 0) + max(
            1, int(int(hit.get("attacker_atk", 0)) * float(multiplier)))


@op("heal_self")
def heal_self(run, multiplier=0.33):
    """Heal for this share of the counter_damage done to this hit."""
    if (hit := run.ctx.combat_ctx) is not None:
        hit["counter_heal"] = max(1, int(hit.get("counter_damage", 0) * float(multiplier)))


@op("skip_npc_attack")
def skip_npc_attack(run):
    """The creature misses its attack this round."""
    if (hit := run.ctx.combat_ctx) is not None:
        hit["skip_npc_turn"] = True


@op("apply_combat_bleed")
def apply_combat_bleed(run):
    """1-3 damage each round from here on."""
    if (hit := run.ctx.combat_ctx) is not None:
        hit["apply_bleed"] = True
