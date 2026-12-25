"""Ops that change the player: flags, gold, XP, HP, status effects, skills and so on."""

from __future__ import annotations

import engine.prestige as pr
import engine.world_config as wc
from engine import styles
from engine.msg import Tag
from engine.ops import op
from engine.skills import apply_growth, roll_check


# ── Flags ─────────────────────────────────────────────────────────────────────

@op("set_flag")
def set_flag(run, flag=""):
    if flag:
        run.player.flags.add(flag)


@op("clear_flag")
def clear_flag(run, flag=""):
    run.player.flags.discard(flag)


# ── Gold, XP, HP ──────────────────────────────────────────────────────────────

@op("give_gold")
def give_gold(run, amount=0):
    amount = int(amount)
    run.player.gold += amount
    if amount:
        run.emit(Tag.REWARD_GOLD, f"  You receive {amount} {wc.CURRENCY_NAME}. "
                                  f"({run.player.gold} {wc.CURRENCY_NAME} total)")


@op("take_gold")
def take_gold(run, amount=0, silent=False):
    """Takes nothing, and says so, when the player has less than this."""
    amount = int(amount)
    if run.player.gold < amount:
        run.emit(Tag.ERROR, f"  You don't have enough {wc.CURRENCY_NAME}! "
                            f"(need {amount}, have {run.player.gold})")
        return
    run.player.gold -= amount
    if not silent:
        run.emit(Tag.REWARD_GOLD, f"  You pay {amount} {wc.CURRENCY_NAME}.")


@op("give_xp")
def give_xp(run, amount=0, silent=False):
    amount  = int(amount)
    leveled = run.player.gain_xp(amount)
    if not silent:
        run.emit(Tag.REWARD_XP, f"  You gain {amount} XP.")
    if leveled:
        run.emit(Tag.REWARD_XP,
                 f"✦ Level up! You are now level {run.player.level}. HP fully restored.")


@op("heal")
def heal(run, amount=0):
    p = run.player
    p.heal(int(amount))
    run.emit(Tag.SYSTEM, f"  You feel better. ({p.hp}/{p.effective_max_hp} HP)")


@op("set_hp")
def set_hp(run, amount=None):
    p = run.player
    if amount is not None:
        p.hp = min(p.effective_max_hp, max(0, int(amount)))


@op("damage")
def damage(run, amount=0, message="", silent=False):
    """silent hides the line with the numbers, not the message."""
    p = run.player
    p.hurt(int(amount))
    if message:
        run.emit(Tag.COMBAT_RECV, message)
    if not silent:
        run.emit(Tag.COMBAT_RECV,
                 f"  You take {int(amount)} damage. ({p.hp}/{p.effective_max_hp} HP)")


@op("temp_stat")
def temp_stat(run, stat="", amount=0, duration=1, silent=False):
    """Change attack, defense or max_hp for some turns; -1 lasts until rest or defeat."""
    amount, duration = int(amount), int(duration)
    if stat not in ("attack", "defense", "max_hp") or not amount or not duration:
        return
    run.player.temp_stats.append({"stat": stat, "amount": amount, "turns": duration})
    if not silent:
        run.emit(Tag.SYSTEM, f"  {stat.replace('_', ' ').title()} "
                             f"{'+' if amount >= 0 else ''}{amount} "
                             f"for {duration} turn{'s' if duration != 1 else ''}.")


# ── Status effects ────────────────────────────────────────────────────────────
# target = "npc" means the creature being fought, and does nothing outside a fight.

def _effects_on(run, target: str) -> dict:
    if target != "npc":
        return run.player.status_effects
    return run.ctx.npc.setdefault("status_effects", {}) if run.ctx.npc is not None else {}


@op("apply_status")
def apply_status(run, effect="", duration=3, target="player"):
    """duration is in turns; -1 is permanent."""
    if not effect or (target == "npc" and run.ctx.npc is None):
        return
    _effects_on(run, target)[effect] = int(duration)
    known = wc.get_status_effect(effect)
    if target == "npc":
        run.emit(Tag.COMBAT_HIT, f"  {run.ctx.npc.get('name', 'The enemy')} is "
                                 f"{known['label'] if known else effect}.")
    else:
        run.emit(Tag.SYSTEM, known["apply_msg"] if known else f"You are now {effect}.")


@op("clear_status")
def clear_status(run, effect="", target="player"):
    _effects_on(run, target).pop(effect, None)


@op("if_status")
def if_status(run, effect="", target="player"):
    return effect in _effects_on(run, target)


# ── Skills and styles ─────────────────────────────────────────────────────────

@op("skill_check")
def skill_check(run, skill="", dc=10, on_pass=(), on_fail=(), silent=False, grow=True):
    """Roll the skill against dc, then run on_pass or on_fail.

    Without on_pass the check also trains the skill; with it, use skill_grow."""
    p  = run.player
    dc = int(dc)
    passed, roll, bonus = roll_check(p.skills.get(skill, 0.0), dc)
    if not silent:
        run.emit(Tag.SYSTEM, f"  [{skill.capitalize()} check: {roll + bonus} vs DC {dc} "
                             f"— {'success' if passed else 'failure'}]")
    run.do(on_pass if passed else on_fail)
    if grow and skill in p.skills and not on_pass:
        p.skills[skill], tier = apply_growth(p.skills[skill], passed)
        if tier:
            run.emit(Tag.SYSTEM, f"  Your {wc.SKILLS.get(skill, skill.title())} "
                                 f"skill reaches {tier}!")


@op("skill_grow")
def skill_grow(run, skill="", amount=1):
    skills = run.player.skills
    if skill in skills:
        old = skills[skill]
        skills[skill] = min(100.0, old + float(amount))
        if int(skills[skill]) > int(old):
            run.emit(Tag.REWARD_XP,
                     f"  {skill.capitalize()} {int(old)} → {int(skills[skill])}")


@op("if_skill")
def if_skill(run, skill="", min=0):
    return int(run.player.skills.get(skill, 0.0)) >= int(min)


@op("teach_style")
def teach_style(run, style_id=""):
    style = styles.get(style_id)
    if not style:
        run.emit(Tag.ERROR, f"  [Script error: style '{style_id}' not found]")
    elif style_id not in run.player.known_styles:
        run.player.known_styles.append(style_id)
        run.emit(Tag.REWARD_XP, f"  ✦ You have learned the {style['name']} style!")


# ── Prestige ──────────────────────────────────────────────────────────────────

@op("prestige")
def prestige(run, amount=0, reason=""):
    p      = run.player
    amount = int(amount)
    old    = p.prestige
    p.prestige = pr.clamp(old + amount)
    run.emit(Tag.SYSTEM, f"  Prestige: {'+' if amount >= 0 else ''}{amount}"
                         f"{f' — {reason}' if reason else ''}  ({old:+} → {p.prestige:+})")
    if pr.tier_name(old) != pr.tier_name(p.prestige):
        run.emit(Tag.REWARD_XP, f"  ✦ Prestige standing changed: "
                                f"{pr.tier_name(old)} → {pr.tier_name(p.prestige)}")


@op("if_prestige")
def if_prestige(run, min=None, max=None):
    return _between(run.player.prestige, min, max)


@op("add_affinity")
def add_affinity(run, tag=""):
    if tag and tag not in run.player.prestige_affinities:
        run.player.prestige_affinities.append(tag)
        run.emit(Tag.SYSTEM, f"  You are now known as: {tag.replace('_', ' ').title()}")


@op("remove_affinity")
def remove_affinity(run, tag=""):
    if tag in run.player.prestige_affinities:
        run.player.prestige_affinities.remove(tag)


@op("if_affinity")
def if_affinity(run, tag=""):
    return tag in run.player.prestige_affinities


# ── The world's own attributes ([[player_attrs]] in config.toml) ──────────────

def _attribute(name: str) -> dict | None:
    return next((a for a in wc.PLAYER_ATTRS if a.get("id") == name), None)


def _attribute_value(run, attribute: dict) -> int:
    return run.player.world_attrs.get(attribute["id"], int(attribute.get("default", 0)))


def _set_attribute(run, attribute: dict, value: int) -> None:
    low, high = int(attribute.get("min", 0)), int(attribute.get("max", 100))
    run.player.world_attrs[attribute["id"]] = max(low, min(high, value))


@op("set_attr")
def set_attr(run, name="", value=0):
    """Kept between the attribute's min and max."""
    if attribute := _attribute(name):
        _set_attribute(run, attribute, int(value))


@op("adjust_attr")
def adjust_attr(run, name="", amount=0):
    """Kept between the attribute's min and max."""
    if attribute := _attribute(name):
        _set_attribute(run, attribute, _attribute_value(run, attribute) + int(amount))


@op("if_attr")
def if_attr(run, name="", min=None, max=None):
    """Runs neither branch if the world has no such attribute."""
    if attribute := _attribute(name):
        return _between(_attribute_value(run, attribute), min, max)
    return None


def _between(value: int, low, high) -> bool:
    return (low is None or value >= int(low)) and (high is None or value <= int(high))


# ── Eyesight and bank ─────────────────────────────────────────────────────────

@op("set_vision")
def set_vision(run, amount=3):
    """The light level below which the player is blind."""
    run.player.vision_threshold = max(0, int(amount))


@op("adjust_vision")
def adjust_vision(run, amount=0):
    run.player.vision_threshold = max(0, run.player.vision_threshold + int(amount))


@op("bank_expand")
def bank_expand(run, tier=10):
    """Never makes the account smaller."""
    if int(tier) > run.player.bank_slots:
        run.player.bank_slots = int(tier)
        run.emit(Tag.REWARD_GOLD, f"Your bank account has been expanded to {int(tier)} slots.")
    else:
        run.emit(Tag.SYSTEM, f"Your account already has {run.player.bank_slots} slots.")
