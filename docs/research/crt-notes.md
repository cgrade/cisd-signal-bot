# Candle Range Theory (CRT): research notes

Sources are auto-generated YouTube captions saved in this folder. They're paraphrased here, not quoted.
Captions can mis-hear words, so treat these notes as a reading, not a transcript.

- `romeo-what-is-crt.txt`: Romeotpt, "What is CRT? Why do all other trading strategies suck?"
  (video UUq_wKQ61Wo). Romeo is widely credited with popularising CRT; I couldn't verify that he
  originated it.
- `smartrisk-crt-trading-model.txt`: Smart Risk, "Candle Range Theory (CRT) Trading Model" (lGwCPn0i6ic).
- `fluxcharts-only-crt-video.txt`: Flux Charts, "The ONLY CRT Trading Strategy Video You'll EVER Need!"
  (aGa6M83u014). This one also advertises the channel's own indicator.

## What all three agree on

1. **Every candle is a range.** Its high (CRH, candle range high) and low (CRL, candle range low)
   are where liquidity rests.
2. **What the next candle can do.** It can only:
   - **break out**: close beyond the range, meaning continuation; or
   - **turtle-soup**: wick beyond the range and close back inside, meaning reversal toward the
     other side.
3. **The 3-candle model.**
   - **C1** is the range (accumulation).
   - **C2** sweeps one side (manipulation).
   - **C3** delivers to the other side (distribution).
   - If C2 *closes* beyond the swept side, the setup is invalid.
4. **Target.** The opposite end of C1's range. Romeo also names C1's 50% level as the first
   target, where traders take partial profit.
5. **Entry.** Taken on a lower timeframe after the sweep, only once the reversal has shown itself.
   - Romeo describes "model 1": the candle that stabbed into the old high or low, then a body close
     back beyond that candle. This is the same CISD idea Techriz teaches.
   - Smart Risk and Flux Charts use a lower-timeframe FVG or order block that forms after the sweep.
6. **Location matters.**
   - Romeo summarises the setup as "open → key level → turtle soup → decline", and the reverse
     for buys.
   - Flux Charts found that many losers fired into a higher-timeframe order block or FVG of the
     opposite direction. Their filter: only take a CRT buy if the sweep happens at a bullish order
     block or FVG, and a sell only at a bearish one.

## Where the sources differ

- **Timeframe pairing.**
  - Romeo pairs monthly→4h, weekly→1h, daily→15m and 4h→5m, and says there's no fixed rule.
  - The owner's pairing is 4h→15m, daily→1h and weekly→4h. **The owner's pairing is used.**
- **When to enter.**
  - Romeo: during C2 (the advanced entry) or in C3.
  - Smart Risk: wait for C2 to close back inside the range.
  - The owner's rule, entering on the CISD once price digs into the key level, is an entry during
    C2. If C2 then closes outside the range, the setup is invalid.
- **Trend filter.** Smart Risk only trades CRT with the trend. Romeo doesn't require it.

## Model the bot uses: owner's rules plus these notes

For each profile (CRT timeframe → entry timeframe: 4h→15m, daily→1h, weekly→4h):

1. **C1** is the last closed CRT-timeframe candle. **C2** is the current one.
2. **Sweep into a key level.**
   - A sell setup starts when C2 trades above C1's high *and* into a fresh bearish key level
     (FVG, order block or swing high) on the CRT timeframe. A buy setup is the mirror.
   - This is the moment price "digs into the liquidity / key level".
3. **Confirmation.** On the entry timeframe, the bot waits for the CISD exactly as before: a body
   close back beyond the candle that dug in, or a break of sub-structure.
4. **Stop.** Beyond the sweep extreme, plus a 1-pip buffer.
5. **Take profit.** Exactly 3R. The trade is taken only if that 3R take-profit lies at or before
   C1's opposite end (the CRT target). If it doesn't fit, the trade is skipped.
6. **Invalidation.** The setup is cancelled if:
   - C2 closes beyond the swept side before the CISD; or
   - price closes through the far side of the key level.
