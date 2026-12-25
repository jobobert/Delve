"""Output, conditions, flow control, quests and the journal."""

from __future__ import annotations

import engine.content as content
from engine.msg import Tag
from engine.ops import ScriptAbort, op


# ── Output ────────────────────────────────────────────────────────────────────

@op("say")
def say(run, text=""):
    """Speech, in quotes."""
    run.emit(Tag.DIALOGUE, f'  "{text}"  ')


@op("message")
def message(run, text="", tag="system"):
    """Any text. tag is a name from engine/msg.py and decides the colour."""
    run.emit(getattr(Tag, tag.upper(), Tag.SYSTEM), text)


@op("pause")
def pause(run, seconds=0.5):
    """A beat in a cutscene. The frontend does the waiting."""
    run.emit(Tag.PAUSE, str(float(seconds)))


@op("journal_entry")
def journal_entry(run, title="Entry", text=""):
    run.player.journal.append({"title": title, "text": text})
    run.emit(Tag.JOURNAL, f"[Journal] {title} recorded.")


@op("comment")
def comment(run, text=""):
    """A note for world builders. Does nothing."""


# ── Conditions ────────────────────────────────────────────────────────────────

@op("if", "if_flag")
def if_flag(run, flag=""):
    return flag in run.player.flags


@op("if_not_flag")
def if_not_flag(run, flag=""):
    return flag not in run.player.flags


@op("if_item")
def if_item(run, item_id=""):
    """The player carries or wears the item."""
    return any(i.get("id") == item_id for i in run.player.inventory)


@op("if_quest")
def if_quest(run, quest_id="", step=0):
    return run.quests.at_step(quest_id, int(step))


@op("if_quest_active")
def if_quest_active(run, quest_id=""):
    """Started and not yet complete."""
    return run.quests.is_active(quest_id)


@op("if_quest_complete")
def if_quest_complete(run, quest_id=""):
    return run.quests.is_complete(quest_id)


# ── Flow control ──────────────────────────────────────────────────────────────

@op("fail")
def fail(run):
    """Stop the whole script here."""
    raise ScriptAbort()


@op("require_tag")
def require_tag(run, tag="", fail_message=""):
    """Stop the whole script unless the player has an item with this tag."""
    if not any(tag in item.get("tags", []) for item in run.player.inventory):
        run.emit(Tag.ERROR, fail_message or f"You need an item with the '{tag}' tag.")
        raise ScriptAbort()


@op("run_script_file")
def run_script_file(run, path=""):
    """Run the ops in a file. path is relative to the world folder."""
    if path:
        run.do(content.current.script_ops(path))


# ── Quests ────────────────────────────────────────────────────────────────────

@op("advance_quest")
def advance_quest(run, quest_id="", step=1):
    """Show step N: the player has just finished step N-1. Step 1 starts the quest."""
    run.quests.advance(quest_id, int(step), ctx=run.ctx)


@op("complete_quest")
def complete_quest(run, quest_id=""):
    run.quests.complete(quest_id, ctx=run.ctx)
