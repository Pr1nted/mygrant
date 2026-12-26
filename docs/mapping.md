# What crosses the bridge

Mygrant translates what both games already have. It adds no mechanic to either
one; where one game has no form for an order, the player is told and the rest
of the turn goes through.

## OD client -> GD5 host (`odmcl`)

| OD order | GD5 command |
|---|---|
| army move | `unit_order` MOVE along a province path |
| recruit | `province_queue` `unit_queue` (1000 men = one health point of the matching unit) |
| industry / building upgrade | `province_queue` building |
| ship move | `unit_order` MOVE (sea path) |
| engage a ship | `unit_order` MOVE onto the target's position (GD5 fleets fight by moving) |
| research pick | `research_queue` (max 3), through `data/research_lines.json` |
| diplomacy | GD5 diplomacy draft |
| claims | `claim_draft` |
| embark / disembark | none: GD5 armies cross with an ordinary move, order the moves directly |
| specialization | none |

## GD5 client -> OD host (`gdmcl`)

| GD5 command | OD order |
|---|---|
| `province_queue` unit | `pendingRecruitments` (health x 1000 men) |
| `province_queue` building | `pendingUpgrades` |
| `unit_order` MOVE / DISBAND | army move / disband |
| `research_queue` | research group pick |
| diplomacy draft | diplomatic action |
| `claim_draft` | claim |
| `puppet_draft`, `volunteer_draft`, faction rename, ratification | none: OD has no player puppets or volunteers |

## State coming back

OD host -> GD5 client: ownership and units per province (armies as
"Infantry Type 2000", health = men / 1000; ships by their position).

GD5 host -> OD client: roster, turn, provinces, and the seat's research, which
is mirrored into OD as completed nodes through a Snapshot (a Delta cannot carry
completed research).

## Verified live

- gdmcl: a GD5 client recruiting 1000 men in province 833 gives one US
  `Infantry Type 2000` (health 1) there after the OD host resolves the turn.
- gdmcl: research pick `resource_refining` becomes OD `ind_res`, active for the
  USA with points invested after resolution.
- odmcl: OD GUI client against a real headless GD5 host; research panel mirrors
  the GD5 seat; Resource Focus reaches GD5 as `research_queue`.
