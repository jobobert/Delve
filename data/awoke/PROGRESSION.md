# Awoke - Progression Chart

What unlocks what, in order. Story and reasons are in [STORY_BIBLE.md](STORY_BIBLE.md),
and three complete runs are told in [WALKTHROUGH.md](WALKTHROUGH.md).
Numbers are first drafts to be tuned in play.

## 1. The spine

```mermaid
flowchart TD
  A[Deck 6: lamp, pry bar, crank] -->|stairs open| B[Deck 3: Ives, power cell]
  B -->|10% power, PERI| C[Deck 5: scanner, scalpel, scent gland]
  C -->|needs solvent| D[Deck 4: spirits, home base]
  D -->|repellent, made on Deck 5| E[Deck 7: fungus, suppressant]
  E -->|pumps cleared| F[Deck 8: heat torch, cracked regulator, badge]
  F -->|Overflow Tunnel| G[Deck 9: repaired regulator, heat suit]
  G --> H[Deck 10: reactor]
  H -->|50% power, attack 1| I[Hunter gland, scent mask]
  I --> J[Deck 11: sleepers, recorder, codes]
  J -.optional.-> K[Deck 12: heat core, vents, ice]
  J --> L[Deck 2: turrets, PERI's Core]
  K -.-> L
  L --> M[Deck 1: 75% power, attack 3, ending]
```

## 2. Main path

One row per objective. **Needs** lists what must already be held or done; **Gives** is what
completing it provides. "Completed by" is the trigger that advances the quest, so it shows the
*next* objective, as the quest rule in CLAUDE.md requires.

| ID | Objective | Completed by | Needs | Gives |
|---|---|---|---|---|
| 1.1 | Open your pod | Pulling the manual release | - | pod_open |
| 1.2 | Find a light | Taking the lamp, Attendant's Station | pod_open | lamp |
| 1.3 | Find something to force the bay door | Taking the pry bar, Locker Room | lamp | pry_bar |
| 1.4 | Force the door | Using the pry bar, Overgrown Vestibule | pry_bar | deck6_ring |
| 1.5 | Find a way off the deck | Reaching the Core | deck6_ring | crank_needed |
| 1.6 | Get the crank | Searching the Coolant Closet | crank_needed | ives_note |
| 1.7 | Search Bay C | Taking the crank, Drone Nest | ives_note | crank |
| 1.8 | Open the stairs | Using the crank at the Core | crank | stairs |
| 2.1 | Follow the tapping | Reaching the Galley | stairs | vent_trail |
| 2.2 | Open the vent | Using the pry bar, Port Corridor | vent_trail, pry_bar | crawlway |
| 2.3 | Talk to the person hiding there | Hearing Ives out | crawlway | cell_location |
| 2.4 | Get the power cell | Taking it, Chief Engineer's Cabin | cell_location | power_cell |
| 2.5 | Restart backup power | Installing the cell | power_cell | power_10 |
| 2.6 | Answer the voice | Talking to PERI, Terminal Room | power_10 | main_goal, wrist_unit, deck5_open, deck4_open |
| 3.1 | Get the scanner from your lab | Reaching Your Lab | deck5_open | scanner_trail |
| 3.2 | Recover the scanner | Taking it, Isolation Cells | scanner_trail | scanner_found |
| 3.3 | Scan a drone | Scanning the body, Morgue | scanner | knowledge_1 |
| 3.4 | Take a scent gland | Cutting it out with the Morgue scalpel | knowledge_1 | scalpel, gland_taken |
| 3.5 | Get the spirits | Taking them, The Long Night | scent_gland, deck4_open | spirits_found |
| 3.6 | Make the repellent | `mix` at the synthesizer | gland_taken, spirits_found | repellent_made |
| 4.1 | Cross the nursery | Reaching the Control Station | repellent | regulator_location |
| 4.2 | Find out why the pumps stopped | Scanning the Pump Intake | regulator_location, scanner | fungus_needed |
| 4.3 | Get the fungus | Taking it, Fungus House | fungus_needed | fungus |
| 4.4 | Make suppressant | Using the Greenhouse Lab bench | fungus | suppressant |
| 4.5 | Clear the intake | Using suppressant on the roots | suppressant | deck8_drained |
| 4.6 | Reach the Ice Vault | Arriving at its door | deck8_drained | vault_frozen |
| 4.7 | Find a way to thaw it | Taking the heat torch, Filter Workshop | vault_frozen | heat_torch |
| 4.8 | Open the vault | Using the torch | heat_torch | vault_open, knowledge_2 |
| 4.9 | Take the regulator | Picking it up | vault_open | cracked_regulator, brandt_badge |
| 4.10 | Find another way down | Using the tunnel hatch console, Water Testing Lab | cracked_regulator | report_page_1, deck9_route |
| 5.1 | Get past the robots | Reaching the Control Booth | cracked_regulator, deck9_route | override_found |
| 5.2 | Cancel Brandt's order | Using his badge | override_found, brandt_badge | fabricator |
| 5.3 | Find repair alloy | Taking it, Foundry | fabricator | alloy |
| 5.4 | Repair the regulator | Using the fabricator | fabricator, alloy, cracked_regulator | regulator |
| 5.5 | Get protection from the heat | Taking the heat suit, Suit Workshop | regulator | heat_suit |
| 5.6 | Install the regulator | Using it, Coolant Gallery | regulator, heat_suit | reactor_ready |
| 5.7 | Restart the reactor | Using the Control Room console | reactor_ready | power_50, rupture_record, attack_1 |
| 5.8 | Decide where the power goes | Using the Distribution Room | power_50 | power_choice |
| 5.9 | Study a hunter | Scanning one, or the body in the Heat Shafts | power_choice, scanner | knowledge_3 |
| 5.10 | Take its scent gland | Cutting it from a dead hunter | knowledge_3, scalpel | hunter_gland |
| 5.11 | Make a scent mask | Using the Deck 5 lab | hunter_gland | scent_mask |
| 6.1 | Find the missing sleepers | Reaching the Hall of Hundreds | scent_mask, power_50 | sleepers_found |
| 6.2 | Learn what the cocoons do | Scanning one | sleepers_found, scanner | knowledge_4 |
| 6.3 | Find the captain | Reaching the First Cocoon | knowledge_4 | captain_found |
| 6.4 | Get the bridge codes | Taking the recorder from the cocoon's outer silk and playing it | captain_found | bridge_codes |
| 7.1 | Get past the turrets | Reaching the Security Office | bridge_codes | turret_console |
| 7.2 | Shut them down | Entering the codes | turret_console, bridge_codes | deck2_safe |
| 7.3 | Find PERI's missing memory | Reaching PERI's Core | deck2_safe | bridge_open |
| 7.4 | Reach the Bridge | Arriving there | bridge_open | final_warning |
| 7.5 | Restore PERI | Using the command console | final_warning | power_75, full_truth, attack_3 |
| 7.6 | Decide the ship's fate | Committing to a plan | full_truth | ending_quest |

**The main goal (2.6).** PERI states it plainly: the last 2,100 pods are failing, only the reactor
can save them, and its regulator was last logged in Hydroponics, beyond the nest. Everything from
step 3 to step 5 serves that goal.

**The ice report (4.10)** must be seen by every player. Brandt welded the main stairs shut below
Deck 8, so the only way down is the Overflow Tunnel. Its hatch console is in the Water Testing Lab
and opens on the report. The weld can be cut from the Deck 9 side with the heat torch, making a
shortcut back.

**Attack 1 (5.7)** resolves when the player goes home or completes 5.8, whichever is first. PERI
gives the advance warning at 5.6, before anything irreversible.

### Side quest: Somewhere to Come Back To (built)

The home base and the survivors. The main story never needs it.

| ID | Objective | Completed by | Needs | Gives |
|---|---|---|---|---|
| B1 | Clear the Market Hall | `fight` (three, one at a time), `clear` or `queue` | `raise` the shutter, twice | market_clear |
| B2 | Shut the way they came in | `seal vent` | market_clear | market_sealed, growth -5 |
| B3 | See what the Kitchens and Storage have | Searching the Cold Store | market_clear | three revival doses |
| B4 | Decide who to wake | Using the third dose, Revival Ward, Deck 6 | market_sealed, doses | woke_3 |
| B5 | Go home | Entering the Kitchens | woke_3 | The first supper |

`clear` needs repellent, so it comes after 3.6. `queue` always works with Ives's grease, and otherwise takes
a Stealth check. Each survivor gives something at once: Priya improves one weapon, Jonah teaches Holdfast
and practices with you, Lian makes meals last twice as long, Sam teaches Perception and points out things
you missed.

### Final quests

Step 7.6 starts one of these. Attack 3 is under way, so each opens with holding it off or calling
it off.

| ID | Ending | Objective | Completed by |
|---|---|---|---|
| A1 | Awakening | Ask the Queen to stop | Speaking to her, or having Ives speak, Queen's Chamber |
| A2 | | Warm her new home | Installing the shuttle heat core, or diverting ship power, Sealed Hold |
| A3 | | Lead her there | Reaching the Sealed Hold with her |
| A4 | | Bring the sleepers home | Starting the return to their pods, Heater Controls |
| R1 | Reclaimed | Hold the line | Posting Ives, Jonah or the robots, or arming the turrets, Hall of Hundreds |
| R2 | | Free the sleepers safely | Warming the cocoons, Heater Controls |
| R3 | | Vent the hive's wing | Using the Vent Controls |
| R4 | | Bring the sleepers home | Starting the return to their pods, Hall of Hundreds |
| P1 | Purge | Seal the bridge | Closing the bridge doors |
| P2 | | Vent the holds | Using Emergency Control, Deck 1 |
| J1 | Joined | Go to her | Reaching the Queen's Chamber |
| J2 | | Stay | Choosing to stay |

**Purge stays available** until another ending is complete, so a failing plan is never a dead end.
Being cocooned during the finale
costs people, not the run: you wake and the plan can go on, or fall back. Overrun has no quest: it is what happens if A or R is attempted unprepared and the player still
refuses to fall back to Purge.

## 3. What keeps each deck shut

| Deck | Blocked by | Opened by | Lift from |
|---|---|---|---|
| 6 | Start | - | 10% |
| 3 | Deck 6's crank-operated stair door. Deck 3's own door is wedged open by Ives's wrench | 1.8 | 10% |
| 5, 4 | Power-locked doors | 2.6 | 10% |
| 7 | Power-locked stair door; then the nursery, by growth | 2.6; 3.6 | 50% |
| 8 | Flooding | 4.5 | 50% |
| 9 | Main stairs welded shut by Brandt; Overflow Tunnel hatch | 4.10 | 50% |
| 10 | Stairs from Deck 9; reactor wing by heat | 5.2; 5.5 | 50% |
| 11 | Stairs sealed by silk, so lift only; hunters wait at the lift doors | 5.7 and 5.11 | 50% |
| 12 | Stairs down from Deck 11 | 6.1 | 50%, after a first visit |
| 2 | Captain's codes | 6.4 | 75% |
| 1 | PERI's lock | 7.3 | 75% |

**Also gated:** the four pod bays and the wings of Deck 6 open with the pry bar. Bay D needs 50%
power. The reactor wing stays behind blast doors that have kept the hive out.

**No forced backtracking through danger:** the Control Station has a one-way door from the nursery
to Deck 7's Aft Corridor.

### Waking up cocooned

The Doctor never dies. Defeat returns the player to the **last safe room entered**, or to Your Pod
Row if there is none yet. Every deck has one:

| Deck | Safe room | Deck | Safe room |
|---|---|---|---|
| 1 | Ready Room | 7 | Beekeeper's Hut |
| 2 | Officers' Lounge | 8 | Filter Workshop |
| 3 | Terminal Room | 9 | Suit Workshop |
| 4 | Storage, once the Market Hall is cleared | 10 | Break Room |
| 5 | Treatment Ward | 11 | Old Loading Bay |
| 6 | Warming Room | 12 | Suit Room |

No step on the main path requires winning a fight, so repeated defeat can never block the story.

## 4. If the player does things early

A big open ship means players will find things out of order. In these cases the quest must
**skip ahead**, never wait for a trigger that has already fired.

| They already have | Before | What should happen |
|---|---|---|
| Crank (1.7) | Finding the stair door or the note | Go straight to 1.8 |
| Power cell (2.4) | Meeting Ives | Ives sees it; go to 2.5 |
| Scanner (3.2) | Visiting the lab | Go to 3.3 |
| Spirits (3.5) | Needing solvent | Go to 3.6 when the gland is cut |
| A finished quest 2, from before quest 3 was built | 3.1 | PERI's wrist unit, or arriving on Deck 3, 4 or 5, starts it |
| Fungus (4.3) | Scanning the intake | Scan, then go to 4.4 |
| Heat torch (4.7) | Seeing the vault | Go to 4.8 on arrival |
| Ice report (4.10) | Taking the regulator | Go to 5.1 when it is taken |
| Doses found before the vent is sealed | B2 | PERI will not wake anybody yet; `seal` goes straight to B4 |
| Mimics met without the scanner | 3.2 | Perception, or their missing breath, exposes them |
| Alloy or heat suit (5.3, 5.5) | Repairs | Skip that step |
| Recorder (6.4) | Scanning a cocoon | Must still scan first: silk seals the First Cocoon |

## 5. Items that must never run out

| Item | How it is replaced |
|---|---|
| Heat packs | Warming Room, Deck 6 |
| Repellent | Synthesizer keeps the scent pattern; the first bottle fills its solvent tank for good |
| Suppressant | Greenhouse Lab bench; the fungus regrows |
| Scent mask | Synthesizer keeps the hunter pattern |

Quest items (pry bar, crank, scanner, scalpel, regulator, badge, torch, suit, codes) cannot be dropped
or sold.

## 6. Skills: no check is ever the only way

| Skill | Main uses | Without it |
|---|---|---|
| Perception | Spot mimics; find crawlways; notice "Page 1 of 2" | Scanner; Ives shows you; told later |
| Stealth | Drone Nest; husks; hunters | Heat packs; slower route; scent mask |
| Survival | Cold, venom, swimmers | Suit, medicine, dry route |
| Athletics | Climb over the nursery; hull crossing | Repellent; tether, using more air |
| Alien Biology | Chill the eggs; insights; safer sampling | Lian helps, or take another choice |

Each skill should be useful by Deck 5, so no early investment feels wasted.

## 7. Permanent choices

| Deck | Choice | Later effect |
|---|---|---|
| 6 | Battery: the twelve, or the dead shock baton from the Locker Room | Clinic, or a costlier healing machine |
| 3 | Lean toward Ives or PERI | Crawlways and confession, or scans and maps |
| 5/6 | Which three to revive | Anyone not revived dies at the reactor restart (5.7) |
| 4 | Found a base or not | Supplies and help, or alone |
| 7 | Eggs: burn (spare spirits), chill (Control Station), leave | Growth; Queen's attitude; more hunters |
| 8 | Fans: clean, suppressant, leave alone | Base health; growth; exposure |
| 9 | Robots: guard, repair, scrap | Hold base or Holds; repairs; best weapon |
| 10 | Power: pods, Commons, defenses | About 400 sleepers die unless you choose the pods. Commons helps the captain live; defenses can hold the line for Reclaimed |
| 11 | Free or leave the captain | Attack 2, and a leader if she lives (two of clinic, clean air, powered Commons); or the Queen's respect |
| 12 | Ice: return, keep, jettison | Trust; nothing; the Queen's anger |
| any | Forgive Ives or not | Unforgiven, he helps but does not survive |
| 1 | Your answer to PERI | Who leads afterward |

## 8. Growth budget (0-100, starts at 30)

| Source | Change |
|---|---|
| 10% / 50% / 75% power (forced) | +10 / +20 / +15 |
| Clearing the Pump Intake (forced) | -5 |
| Deck 3 vents ignored | +5 |
| Drone Nest cleared by fighting | -5 |
| Market Hall cleared and its vent sealed | -5 |
| Eggs: burn / chill / leave | -20 / 0 / +15 |
| Fans: suppressant / clean / leave alone | -15 / 0 / +5 |
| Extra suppressant, once each on Decks 7, 8, 10, 11 | -5 each |

**Forced total: 70.** Worst case 95, best case 5. **"Under control" means below 80** when you
commit to an ending. Even the worst case can recover to 75 with the four extra suppressants.

## 9. Exposure budget (0-100, starts at 5)

Each source counts once. Wearing the mask gives nothing and leaves the source for later, except for
the "any" row, which the mask cannot stop. Leftover traces remain if the eggs are burned or hatch.
Traces 0-24, Whispers 25-49, Echoes 50-74, **Voice 75+**.

| Deck | Sources | Total |
|---|---|---|
| 6 | Silk Row 3, Drone Nest 4 | 7 |
| 3 | Crawlway 2 | 2 |
| 4 | Mimics 3 | 3 |
| 5 | Isolation Cells 4 | 4 |
| 7 | Forest 4, Silk Arch 5, Egg Gallery 6, Warm Pools 6, Broodmother 6, first venom 3 | 30 |
| 8 | Ice Vault 4 | 4 |
| 10 | Heat Shafts 5, observing a live hunter 4 | 9 |
| 11 | Cocoon halls 4, Breathing Tunnel 6, Memory Chamber 8, Queen 8 | 26 |
| any | Fans left alone 10; growth 75+ on reaching Deck 11, 10; being cocooned, 3 each for the first three times | 29 |

**Without the last row the maximum is 90**, so Voice is possible on a careful, low-growth run,
but only by seeking out almost everything. High growth makes it easier, which is the intended
trade.

## 10. What each ending needs

| Ending | Requirement | Where it comes from |
|---|---|---|
| Awakening | Voice (75+), **or** Ives's trust | Section 9; Decks 3 onward |
| | 4 of 6 insights | Decks 5, 6, 7, 11 and Ives |
| | Heated Sealed Hold | Shuttle heat core (Deck 12), or ship power at the cost of some pods |
| | Growth below 80 | Section 8 |
| | If the eggs were burned: ice returned | Deck 12 |
| Reclaimed | Strong weapon | Arc cutter (Deck 9 fabricator), or robot scrap weapon |
| | Someone to hold the line | Ives, Jonah, the guard robots **or** powered turrets |
| | Sleepers warmed first | Heater Controls (Deck 11); outer vents (Deck 12) cut losses from about 600 to 200 |
| Purge | Nothing | Emergency Control, on the Bridge deck |
| Joined | Voice and fewer than 4 insights | Your choice |
| Overrun | Attempting the first two unprepared | PERI warns you first |

**Why Awakening needs a heated hold:** at 75% power the 1,900 can return to their pods. The hive
then loses their body heat and must have another source.

After 7.4 the player can still leave to prepare. Only 7.5 brings the final attack, and only 7.6
is the point of no return.

## 11. Engine notes for conversion

Checked against the engine and `wct/WORLD_MANUAL.md`:

- **Works now:** Power, Growth and Exposure fit `[[player_attrs]]`, with `adjust_attr` and
  `if_attr`. Repeating conversations, status effects, moving NPCs and scripted spawns exist.
- **Hidden Exposure (built).** `hidden_until = "exposure_revealed"` in the config. The Medical scan
  on Deck 5 must set that flag.
- **Exits cannot check attributes.** `show_if` supports flags, items, level and skills, so each
  power milestone should also set a flag such as `power_10`.
- **One deck = one zone**, named so decks sort in order.
- **No currency (built).** `use_currency = false` in the config. Do not add shops or gold rewards.
- **Being cocooned (built).** The `[defeat]` table in the config. Every way of reaching 0 HP wakes the
  player in the last room flagged `town`, so **each deck's safe room needs that flag**. Left-behind gear
  never decays, and the first three times raise Exposure by 3. Quest items need `no_drop = true`.
- **Non-combat XP** works now through `give_xp`; **style teachers** through `teach_style`.
- **Config is up to date** with Power, Growth, Exposure, defeat and no currency.

**Learned while building Deck 6** (apply to every deck):

- Room descriptions never change. Describe anything the player can alter through an item or a script.
- `set_room_light` and moved or script-spawned creatures **are saved** now. (They were not when Decks 6 and
  3 were first built, so a few scripts there still repeat them. That does no harm.)
- Give creatures in a group their own ids when scripts must tell them apart, as in the Drone Nest.
- `pull`, `push`, `climb`, `enter` and other movement words cannot be item commands.
- `advance_quest` can move a quest backward. Guard it with flags wherever things can be done out of order.
- Deck 6 flags later decks can use: `twelve_saved`, `twelve_lost`, `insight_silk`, `nest_cleared`,
  `stairs_open`. If the battery was never used, neither of the first two is set.

**Learned while building Deck 3** (apply to every deck):

- **A character exists only once their room has been prepared.** To move someone out of a room the
  player has not visited, run `set_room_light` on that room first, with the light it already has.
- **PERI is one shared conversation**, `shared/peri.toml`. Give each deck's terminal its own NPC with
  `dialogue_file = "shared/peri.toml"`.
- One dialogue condition can hold one `flag`, one `not_flag` and one `item`. For two flags, use a list:
  `condition = [ { flag = "a" }, { flag = "b" } ]`. All must pass.
- Sounds that carry on while exploring are in `processes.toml`. They cannot tell which deck the player is
  on, so stop them on the exits.
- Verbs on carried items win over verbs on scenery, so the wrist unit only has `call`.
- Deck 3 flags later decks can use: `power_10`, `sided_ives` or `sided_peri` (exactly one),
  `ives_afraid`, `ives_friend`, `ives_told`, `ives_has_drawing`, `ives_treated`, `ives_twelve`,
  `told_truth_twelve`, `vents_sealed`, `vents_ignored`, `deck4_open`, `deck5_open`, `main_goal`.

**Learned while building Decks 5 and 4** (apply to every deck):

- **Scripts used in several places are files in `scripts/`**, run with
  `{ op = "run_script_file", path = "scripts/..." }`. A `fail` inside one stops the caller too. The lift, the
  start of quest 3 and leaving Deck 3 all work this way.
- **The lift.** Each core has Lift Doors with `ride` (which buttons are lit) and one command for each deck
  number. To add Deck N: write `scripts/lift_N.toml`, add its verb to every Lift Doors, and add it to
  `scripts/lift_panel.toml`. On Deck 3 each button runs `scripts/leave_deck3.toml` first.
- **Stairs past a locked deck.** The exit leads to the next deck, and its `on_exit` teleports the player on to
  the one after while the deck is locked. See `d6_core` up and `d3_core` down.
- **Starting a quest that older saves should also get:** put the start in a script file with its own flag, and
  run it from several places. See `scripts/start_know_your_enemy.toml`.
- **The mask.** Every place that raises Exposure by breathing starts with
  `if_not_flag mask_on`, then `if_not_flag exp_<place>`. `mask_on` is a flag because a script cannot ask what
  is worn. Being cocooned ignores the mask.
- **Repellent** is a status, like the grease. Where a script checks `greased` for drones, check `repellent` as
  well. Husks ignore both.
- **Supplies that never run out** are scenery with an `on_get`: heat packs, masks, spirits.
- **Exits that a script opens or shuts** need the long form, even when they start open:
  `south = { to = "...", locked = false, desc = "..." }`.
- **PERI's advice** by wrist unit is `scripts/peri_advice.toml`: add a line for each step of the main quest.
- Flags later decks can use: `exposure_revealed`, `knowledge_1`, `insight_voss`, `repellent_made`,
  `spirits_found`, `saw_missing_page`, `read_register` and `saw_fountain` (the two dates), `heard_voss`,
  `husks_lured`, `husks_shut`, `both_husks_dead`, `killed_mimic`, `heard_cold_come`, `saw_deck4`, `saw_deck5`.
- **Fights, from full health at level 3:** both husks together are won about half the time with a pry bar, 9
  in 10 with either the bone saw or Ives's ductwork style, and nearly always with both. One mimic is safe.

**Learned while building the home base:**

- **`market_sealed` is the home base flag.** Survivors: `priya_awake`, `jonah_awake`, `lian_awake`,
  `sam_awake` (three at most). `woke_1`, `woke_2` and `woke_3` count them.
- **Who is where:** Jonah in the Market Hall; Lian, PERI and Ives in the Kitchens; Priya and Sam in Storage.
  The Market Hall allows fighting, so attacks can happen there. Jonah has the `spar` tag, so he can never be
  killed in an ordinary fight. An attack that costs a life has to do it by script.
- **At 5.7** whoever is left on the rail dies. PERI has already said so (`told_about_rail`).
- **When a deck adds a weapon,** add it to Priya's `weapon` node. When it adds something optional, add a clue
  to Sam's `noticed` node.
- **Room flags cannot change during play.** Put the safe room behind the danger.
- **Commands on scenery stay listed for good,** so hide those that only matter for a while
  (`visible = false`) and let `on_enter` mention them.
- Several fights in one room: each `kill_script` brings on the next (`scripts/market_next.toml`).
- **Food:** `well_fed` is a status, +2 attack and +2 defense, from `eat` in the Kitchens.
- Other flags later decks can use: `insight_ives` (insight 4), `ives_at_base`, `ives_asked_lian`,
  `lian_and_ives`, `market_shopped` and the `tin_apple` it gives (the Queen should notice it),
  `jonah_knows_baton`, `sam_knows_twins` or `sam_lied_twins`, `heard_fungus`, `heard_rationing`.
- **Three mimics in a row, at level 3:** with a pry bar and no rest, won 9 times in 10 or better. With a rest
  between them, always.

**The dead** (every deck with aliens):

- The engine hides a creature at 0 HP. To leave a body, start its `kill_script` with
  `{ op = "spawn_item", item_id = "..." }`. The body is scenery with a `study` command, and it is saved.
- Studying works once for each body: Alien Biology +1, 5 XP and a journal field note. Keep the reward
  small, so killing never teaches more than looking.
- Each body teaches one small, true fact. Keep the six insights, scent and the glands for their own steps.
- A verb runs on the first match in the room, whatever name is typed. Where several bodies can lie in one
  room, give them one shared script that moves on to the next, as in the Drone Nest.
- Flags: `studied_curled`, `studied_stiff`, `studied_climbing`, `studied_scarred`, `studied_pale`,
  `studied_huge`, `studied_mess`, `studied_laundry`, `studied_bunks`, `studied_stitched`, `studied_tall`,
  `studied_worn`, `studied_mimic`.

## 12. Build order

1. ~~Make the three engine changes and update the config.~~ Done.
2. ~~Build Deck 6.~~ Done, and tested by script. The user has tried it.
3. ~~Build Deck 3.~~ Done, and tested by script. It still needs a person to play it.
4. ~~Build Deck 5, with the parts of Deck 4 the main path needs, and the lift.~~ Done, and tested by script.
   It still needs a person to play it.
5. ~~Add the home base and survivors.~~ Done, and tested by script. It still needs a person to play it.
6. Build Deck 7. Start quest 4 at the end of `mix` (`d5_synthesizer`) and remove the "not been built yet" line
   there. The starboard and aft wings of Deck 4 can wait until the story needs them.
7. Continue deck by deck in story order, running `tools/validate.py` and
   `tools/critical_path.py` after each.
