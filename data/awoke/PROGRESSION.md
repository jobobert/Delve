# Awoke - Progression Chart

What unlocks what, in order. Story and reasons are in [STORY_BIBLE.md](STORY_BIBLE.md).
Numbers are first drafts to be tuned in play.

## 1. The spine

```mermaid
flowchart TD
  A[Deck 6: lamp, pry bar, crank] -->|stairs open| B[Deck 3: Ives, power cell]
  B -->|10% power, PERI| C[Deck 5: scanner, scent gland]
  C -->|needs solvent| D[Deck 4: spirits, home base]
  D -->|repellent| E[Deck 7: fungus, suppressant]
  E -->|pumps cleared| F[Deck 8: heat torch, cracked regulator, badge]
  F --> G[Deck 9: repaired regulator, heat suit]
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
| 2.6 | Answer the voice | Talking to PERI, Terminal Room | power_10 | wrist_unit, deck5_open, deck4_open |
| 3.1 | Get the scanner from your lab | Reaching Your Lab | deck5_open | scanner_trail |
| 3.2 | Recover the scanner | Taking it, Isolation Cells | scanner_trail | scanner |
| 3.3 | Scan a drone | Scanning the body, Morgue | scanner | knowledge_1 |
| 3.4 | Take a scent gland | Cutting it from the body | knowledge_1 | scent_gland |
| 3.5 | Get the spirits | Taking them, The Long Night | scent_gland, deck4_open | spirits |
| 3.6 | Make the repellent | Using the synthesizer | scent_gland, spirits | repellent |
| 4.1 | Cross the nursery | Reaching the Control Station | repellent | regulator_location |
| 4.2 | Find out why the pumps stopped | Scanning the Pump Intake | regulator_location, scanner | fungus_needed |
| 4.3 | Get the fungus | Taking it, Fungus House | fungus_needed | fungus |
| 4.4 | Make suppressant | Using the Greenhouse Lab bench | fungus | suppressant |
| 4.5 | Clear the intake | Using suppressant on the roots | suppressant | deck8_drained |
| 4.6 | Reach the Ice Vault | Arriving at its door | deck8_drained | vault_frozen |
| 4.7 | Find a way to thaw it | Taking the heat torch, Filter Workshop | vault_frozen | heat_torch |
| 4.8 | Open the vault | Using the torch | heat_torch | vault_open, knowledge_2 |
| 4.9 | Take the regulator | Picking it up | vault_open | cracked_regulator, brandt_badge |
| 4.10 | Read the ice report | Reading it, Water Testing Lab | cracked_regulator | report_page_1, deck9_route |
| 5.1 | Get past the robots | Reaching the Control Booth | cracked_regulator, deck9_route | override_found |
| 5.2 | Cancel Brandt's order | Using his badge | override_found, brandt_badge | fabricator |
| 5.3 | Find repair alloy | Taking it, Foundry | fabricator | alloy |
| 5.4 | Repair the regulator | Using the fabricator | fabricator, alloy, cracked_regulator | regulator |
| 5.5 | Get protection from the heat | Taking the heat suit, Suit Workshop | regulator | heat_suit |
| 5.6 | Install the regulator | Using it, Coolant Gallery | regulator, heat_suit | reactor_ready |
| 5.7 | Restart the reactor | Using the Control Room console | reactor_ready | power_50, rupture_record, attack_1 |
| 5.8 | Decide where the power goes | Using the Distribution Room | power_50 | power_choice |
| 5.9 | Study a hunter | Scanning one, or the body in the Heat Shafts | power_choice, scanner | knowledge_3 |
| 5.10 | Take its scent gland | Cutting it from a dead hunter | knowledge_3 | hunter_gland |
| 5.11 | Make a scent mask | Using the Deck 5 lab | hunter_gland | scent_mask |
| 6.1 | Find the missing sleepers | Reaching the Hall of Hundreds | scent_mask, power_50 | sleepers_found |
| 6.2 | Learn what the cocoons do | Scanning one | sleepers_found, scanner | knowledge_4 |
| 6.3 | Find the captain | Reaching the First Cocoon | knowledge_4 | captain_found |
| 6.4 | Get the bridge codes | Taking and playing the recorder | captain_found | bridge_codes |
| 7.1 | Get past the turrets | Reaching the Security Office | bridge_codes | turret_console |
| 7.2 | Shut them down | Entering the codes | turret_console, bridge_codes | deck2_safe |
| 7.3 | Find PERI's missing memory | Reaching PERI's Core | deck2_safe | bridge_open |
| 7.4 | Reach the Bridge | Arriving there | bridge_open | final_warning |
| 7.5 | Restore PERI | Using the command console | final_warning | power_75, full_truth, attack_3 |
| 7.6 | Decide the ship's fate | Committing to a plan | full_truth | ending |

**4.10 is new.** The report was in an ordinary side room, which players could walk past, yet
every player must see it. The way down to Deck 9 now runs past the Water Testing Lab.

## 3. What keeps each deck shut

| Deck | Blocked by | Opened by | Lift from |
|---|---|---|---|
| 6 | Start | - | 10% |
| 3 | Crank-operated stair door | 1.8 | 10% |
| 5, 4 | Power-locked doors | 2.6 | 10% |
| 7 | Nursery growth (the rest of the deck is open from 10%) | 3.6 | 50% |
| 8 | Flooding | 4.5 | 50% |
| 9 | Way down past the Testing Lab | 4.10 | 50% |
| 10 | Stairs from Deck 9; reactor wing by heat | 5.2; 5.5 | 50% |
| 11 | Hive has sealed the stairs; hunters at the cargo lift | 5.7 and 5.11 | 50% (cargo lift) |
| 12 | Reached only through Deck 11 | 6.1 | 50% (cargo lift) |
| 2 | Captain's codes | 6.4 | 75% |
| 1 | PERI's lock | 7.3 | 75% |

## 4. If the player does things early

A big open ship means players will find things out of order. In these cases the quest must
**skip ahead**, never wait for a trigger that has already fired.

| They already have | Before | What should happen |
|---|---|---|
| Crank (1.7) | Finding the stair door or the note | Go straight to 1.8 |
| Power cell (2.4) | Meeting Ives | Ives sees it; go to 2.5 |
| Scanner (3.2) | Visiting the lab | Go to 3.3 |
| Spirits (3.5) | Needing solvent | Go to 3.6 |
| Fungus (4.3) | Scanning the intake | Scan, then go to 4.4 |
| Heat torch (4.7) | Seeing the vault | Go to 4.8 on arrival |
| Ice report (4.10) | Taking the regulator | Go to 5.1 when it is taken |
| Alloy or heat suit (5.3, 5.5) | Repairs | Skip that step |
| Recorder (6.4) | Scanning a cocoon | Must still scan first: silk seals the First Cocoon |

## 5. Items that must never run out

| Item | How it is replaced |
|---|---|
| Heat packs | Warming Room, Deck 6 |
| Repellent | Synthesizer keeps the scent pattern; the bar keeps spirits |
| Suppressant | Greenhouse Lab bench; the fungus regrows |
| Scent mask | Synthesizer keeps the hunter pattern |

Quest items (pry bar, crank, scanner, regulator, badge, torch, suit, codes) cannot be dropped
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
| 6 | Battery: the twelve, or a shock weapon | Clinic, or a costlier healing machine |
| 3 | Lean toward Ives or PERI | Crawlways and confession, or scans and maps |
| 5/6 | Which three to revive | See Story Bible, section 4 |
| 4 | Found a base or not | Supplies and help, or alone |
| 7 | Eggs: burn, chill, leave | Growth; Queen's attitude; more hunters |
| 8 | Fans: clean, suppressant, leave alone | Base health; growth; exposure |
| 9 | Robots: guard, repair, scrap | Defense; repairs; best weapon |
| 10 | Power: pods, Commons, defenses | Some sleepers die unless you choose the pods |
| 11 | Free or leave the captain | Leader and attack 2, or the Queen's respect |
| 12 | Ice: return, keep, jettison | Trust; nothing; the Queen's anger |
| any | Forgive Ives or not | His place in the ending |
| 1 | Your answer to PERI | Who leads afterward |

## 8. Growth budget (0-100, starts at 10)

| Source | Change |
|---|---|
| 10% / 50% / 75% power (forced) | +10 / +20 / +15 |
| Clearing the Pump Intake (forced) | -5 |
| Deck 3 vents ignored | +5 |
| Drone Nest cleared by fighting | -5 |
| Mimics cleared from the Market Hall | -5 |
| Eggs: burn / chill / leave | -20 / 0 / +15 |
| Fans: suppressant / clean / leave alone | -15 / 0 / +5 |
| Extra suppressant, once each on Decks 7, 8, 10, 11 | -5 each |

**Forced total: 50.** Worst case 75, best case 0. **"Under control" means below 60** when you
commit to an ending.

## 9. Exposure budget (0-100, starts at 5)

Each source counts once. Wearing the mask gives nothing and leaves the source for later.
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
| any | Fans left alone 10; growth 60+ on reaching Deck 11, 10 | 20 |

**Without the last row the maximum is 90**, so Voice is possible on a careful, low-growth run,
but only by seeking out almost everything. High growth makes it easier, which is the intended
trade.

## 10. What each ending needs

| Ending | Requirement | Where it comes from |
|---|---|---|
| Awakening | Voice (75+), **or** Ives's trust | Section 9; Decks 3 onward |
| | 4 of 6 insights | Decks 5, 6, 7, 11 and Ives |
| | Heated Sealed Hold | Shuttle heat core (Deck 12), or ship power at the cost of some pods |
| | Growth below 60 | Section 8 |
| | If the eggs were burned: ice returned | Deck 12 |
| Reclaimed | Strong weapon | Arc cutter (Deck 9 fabricator), or robot scrap weapon |
| | Someone to hold the line | Ives, Jonah **or** the guard robots |
| | Sleepers warmed first | Heater Controls (Deck 11); outer vents (Deck 12) save more |
| Purge | Nothing | Vent Controls, by remote from the Bridge |
| Joined | Voice and fewer than 4 insights | Your choice |
| Overrun | Attempting the first two unprepared | PERI warns you first |

After 7.4 the player can still leave to prepare. Only 7.5 brings the final attack, and only 7.6
is the point of no return.

## 11. Engine notes for conversion

Checked against the engine and `wct/WORLD_MANUAL.md`:

- **Works now:** Power, Growth and Exposure fit `[[player_attrs]]`, with `adjust_attr` and
  `if_attr`. Repeating conversations, status effects, moving NPCs and scripted spawns exist.
- **Hidden Exposure needs a small engine change.** The stats screen shows every world attribute;
  there is no hidden option.
- **Exits cannot check attributes.** `show_if` supports flags, items, level and skills, so each
  power milestone should also set a flag such as `power_10`.
- **One deck = one zone**, named so decks sort in order.
- **Config is not updated yet:** it defines only `ship_power`.

## 12. Build order

1. Settle the open questions in Story Bible section 11.
2. Build Deck 6 complete, then playtest it.
3. Build Deck 3 and Deck 5, with the parts of Deck 4 the main path needs.
4. Add the home base and survivors.
5. Continue deck by deck in story order, running `tools/validate.py` and
   `tools/critical_path.py` after each.
