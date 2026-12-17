# top10_cost: ladder and rank-order terms (written 2026-12-17, before measuring)

**Status:** board 2c91eac2, from Ultron's 2026-12-16 methods review of `choose_policy`.
Everything from "The hole" on was written and saved before the terms were computed on the
2026 prices. The dated Result line just below was added after measuring and is the only
exception. Results go in NEXT.md ("LADDER AND ORDER TERMS"), not here, so this file stays
the record of what was promised.

**Result, 2026-12-17:** spec test 1 (made-up top ten) passed; tests 2 and 3 on 2026
FAILED (flat top: candidate cost 13.60, half-compressed: 9.17, starter: 23.08). The terms
were not adopted: `top10_cost` stays mae + |bias|, the pick stays starter. Recorded only,
in `main` as `6f55c57`; numbers in NEXT.md "LADDER AND ORDER TERMS".

## The hole

`top10_cost = top10_mae + |top10_bias|` has no term for the spread or the order of the
top of the board. A board that puts every top player at the same price, centred on the
average price paid (a flat top), has bias 0 and a mae equal to the spread of the prices
paid. It can beat a board that ranks and spaces the top correctly but sits a few dollars
high. That is harmless while `POLICIES` is (starter, draftable). It is a trap the day a
"calibrated" policy or a new curve round joins the comparison.

## The two terms (fixed here, not tuned later)

Both are in dollars and both use the rule's own top set: the ten players `score_fit`
already takes by price paid. With `m` the board's dollars and `a` the price paid for
those ten:

1. **Ladder** (`top10_ladder`): sort `m` descending and `a` descending; subtract each
   one's own mean; take the mean absolute difference position by position. It measures
   only the shape of the top, ignoring who is where and any uniform shift, so it does not
   charge bias a third time. A board that is the prices paid plus a constant scores 0. A
   flat top scores the mean absolute deviation of the prices paid.
2. **Rank order** (`top10_order`): take the prices paid in the board's order (highest
   `m` first) and compare with the prices paid sorted descending; take the mean absolute
   difference. It is the dollar cost of putting the right prices on the wrong players,
   and it ignores the board's scale. **Ties in `m` get no credit:** tied players are put
   in the worst order (the cheaper paid price first), so a flat top scores as badly as a
   reversed board.

`top10_cost = top10_mae + |top10_bias| + top10_ladder + top10_order`, each with weight 1.
The weight on |bias| is Jeff's open call (board 4247bd79) and is not touched here. The
k table (`policy_k_record`, mae + |bias|) is not changed: it exists for that call.

## Acceptance (any failure means the terms are not adopted)

1. **Synthetic:** on a made-up top ten, a board with the right order and spacing but
   shifted up beats (a) a flat top at the average price paid, (b) the same board
   compressed by half around the average paid, and (c) the same board reversed. Under
   the old cost, (a) and (b) beat it; the test shows that too.
2. **2026, flat top:** on the 2026 prices and current curves, a flat top (each of the
   rule's ten set to their mean price paid) costs more than starter.
3. **2026, compressed and recentred:** starter's top ten compressed by half around their
   own mean and moved so the bias is 0 costs more than starter.
4. **No flip:** the 2026 pick stays `starter`. If the terms change the pick, they are
   not adopted, and the numbers go to Jeff with board 4247bd79.

If 2 or 3 fails with weight 1 on both terms, the weights are not tuned to make it pass.
The result goes back to Ultron and Jeff as is.

## Amendment, same day, before any 2026 number was computed

While writing test 1 by hand, I found a property the text above missed. For a board in
the right order that is only compressed around the average price (bias 0), the ladder
term equals its mae, so its cost is 2 x mae. A board that is only shifted costs 2 x
shift. **The new cost charges compression twice, the same way it already charges
one-way bias twice**, and noise once. So a compressed board beats a shifted one exactly
when its mae is less than the shift. That is a fair trade, not a hole. Test 1's single
"shifted up" board cannot do both jobs, so it uses one shift per case, each chosen to
show the hole under the old cost:

- (a) flat top: shifted board +$5 (old cost: the flat top wins; new cost: it loses);
- (b) compressed by half: shifted board +$3 (old: the compressed board wins; new: it
  loses), plus a test that at equal mae the shifted and compressed boards tie;
- (c) reversed: loses under both.

Test 3 on 2026 (starter compressed by half and recentred) stays as written. If it fails,
the reason is this property, and it is reported as a result, not tuned.

## Recorded

`diagnostics.policies` gets `top10_ladder` and `top10_order` for both policies, and
`top10_cost` (and the margin) include them. `fit-market` prints them.
