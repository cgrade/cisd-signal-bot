# Technical Specification & System Prompt: Advanced Forex Trading Masterclass Algorithmic Bot Engine

This document provides a comprehensive, source-grounded technical specification for building an automated signal and trading bot based on the **Advanced Forex Trading Masterclass** curriculum. It translates institutional price action, Smart Money Concepts (SMC), multi-timeframe liquidity dynamics, order block mechanics, and Change in State of Delivery (CISD) entry models into deterministic algorithmic rules, state machine transitions, and explicit pseudo-code designed for LLM execution (Claude 3.5 Sonnet / Claude 3 Opus) and quantitative trading systems.

---

## 1. Algorithmic Architecture & System State Engine

The trading bot operates as a deterministic multi-timeframe finite state machine (FSM). It continuously evaluates price data across five operational timeframes ($M_{15}$, $H_1$, $H_4$, $D_1$, $W_1$) to establish structural bias, locate valid Points of Interest (POIs), verify liquidity inducements, and trigger execution based on Change in State of Delivery (CISD) confirmations.

### State Engine Overview

1. **State 0: BIAS_EVALUATION**
   - Evaluates higher timeframe ($D_1 / H_4$) market structure to establish directional orientation (BULLISH, BEARISH, or RANGING).
   - Identifies External Range Liquidity (ERL) target levels.

2. **State 1: KEY_LEVEL_IDENTIFICATION**
   - Scans for unmitigated Internal Range Liquidity (IRL) Points of Interest (POIs) in Premium (for Sells) or Discount (for Buys).
   - Evaluates POIs against the Priority Hierarchy: Fair Value Gap (FVG) > Order Block (OB) / Hidden Block > Old Highs/Lows.

3. **State 2: INDUCEMENT_AUDIT**
   - Validates that a valid inducement (liquidity trap) exists prior to the POI.
   - If no inducement exists, flags the setup as HIGH_RISK / ENGINEERED_LIQUIDITY_EXPECTED and halts limit order placement.

4. **State 3: CORRELATING_CISD_CONFIRMATION**
   - Monitors the corresponding lower timeframe for a Change in State of Delivery (CISD) upon price entering the HTF Key Level.
   - Evaluates candle closes, source candle sweeps, and engulfing bars.

5. **State 4: ENTRY_MODEL_VALIDATION**
   - Validates execution parameters against one of the 5 A+ Entry Models (Fifth Rule, Three-Break Rule, Inverse Head & Shoulders, Inducement + POI, Engineered Liquidity).
   - Enforces a minimum Risk-to-Reward Ratio ($RR \ge 1:3$).

6. **State 5: EXECUTION_AND_MANAGEMENT**
   - Dispatches market or limit orders with predefined stop loss (above/below protected invalidation level) and take profit (at ERL draw on liquidity).

---

## 2. Market Structure & Trend Identification Rules

Market structure determines the overall direction of price. Algorithmic trade execution must strictly align with market structure; counter-trend trades are prohibited unless executing specific short-term retracement models into HTF POIs.

### Trend Taxonomy
- **Uptrend**: Price continuously forms Higher Highs (HH) and Higher Lows (HL).
  $$P_{\text{HH}, n} > P_{\text{HH}, n-1} \quad \text{and} \quad P_{\text{HL}, n} > P_{\text{HL}, n-1}$$
- **Downtrend**: Price continuously forms Lower Highs (LH) and Lower Lows (LL).
  $$P_{\text{LH}, n} < P_{\text{LH}, n-1} \quad \text{and} \quad P_{\text{LL}, n} < P_{\text{LL}, n-1}$$
- **Ranging / Consolidation**: Price oscillates between fixed Horizontal Highs and Lows without establishing new structural HHs or LLs.

### Structural Shift Mechanics
1. **Break of Structure (BOS)**:
   - Occurs when price breaks and closes with a candle body beyond a previous structural swing point (HH in an uptrend, LL in a downtrend).
   - **Function**: Confirms continuation of the prevailing trend.
   - **Validation Requirement**: A wick sweep beyond a swing point does NOT constitute a BOS; body closure is strictly required. Wick-only breaks are classified as Liquidity Sweeps / Stop Hunts.

2. **Change of Character (CHoCH)**:
   - Occurs when price breaks and closes with a candle body beyond a protected structural swing point in the opposite direction (e.g., breaking below the protected Higher Low in an uptrend).
   - **Function**: Signals the termination of the current trend and the initiation of a trend reversal.

3. **Three Structural Shift Behaviors**:
   - **Failure Swing (FS) / Shift of Market Structure (SMS)**:
     In an uptrend, price fails to swing above the previous HH, forming a lower high, and subsequently breaks below the previous HL. Highest probability shift mechanism.
   - **Reduced Momentum Shift**:
     Price expansion momentum decelerates near a HTF POI; price sweeps the final swing high/low with a wick, followed by a body close below/above the immediate minor swing point.
   - **News / Expansion Break**:
     High-volume, large-range displacement candles impulsively slice through protected structural levels.

### Major vs. Minor Sub-Structure Mapping
- **Major Structure**: Established on higher operational timeframes ($D_1 / H_4$). Determines macro directional bias and protected levels.
- **Minor / Sub-Structure**: Internal price action within a major swing leg ($H_1 / M_{15}$). Sub-structure trends serve exclusively to deliver price to HTF POIs.

---

## 3. Supply/Demand Zones & Equilibrium Pricing Engine

Supply and Demand zones establish the macro boundaries within which internal points of interest are evaluated.

### Zone Boundaries
- **Demand Zone (Uptrend)**: The entire price range measured from the highest point before a structural break to the lowest point of the impulse leg.
  $$\text{Demand Zone} = [P_{\text{Lowest Point}}, P_{\text{Highest Point Before Break}}]$$
- **Supply Zone (Downtrend)**: The entire price range measured from the lowest point before a structural break to the highest point of the impulse leg.
  $$\text{Supply Zone} = [P_{\text{Lowest Point Before Break}}, P_{\text{Highest Point}}$$

### Equilibrium & Premium/Discount Rules
Equilibrium is defined as the 50% midpoint ($P_{\text{eq}}$) of the structural swing leg, calculated via Gann Box or Fibonacci retracement tools:
$$P_{\text{eq}} = P_{\text{Swing Low}} + 0.50 \times (P_{\text{Swing High}} - P_{\text{Swing Low}})$$

| Price Zone | Price Range Condition | Trade Validity |
| :--- | :--- | :--- |
| **Premium Zone** | $P > P_{\text{eq}}$ (Above 50% Midline) | Sells Only |
| **Discount Zone** | $P < P_{\text{eq}}$ (Below 50% Midline) | Buys Only |

- **Sell Execution Rule**: Sells MUST be executed strictly in the Premium Zone ($P > P_{\text{eq}}$). Sells attempted in Discount are INVALID.
- **Buy Execution Rule**: Buys MUST be executed strictly in the Discount Zone ($P < P_{\text{eq}}$). Buys attempted in Premium are INVALID.
- **Exception**: Premium/Discount filtering may be bypassed only if no unmitigated POIs exist in the primary zone or if SMT divergence with a correlated asset confirms immediate delivery.

---

## 4. Points of Interest (POI) Taxonomy & Priority Hierarchy

When price retraces into a Supply or Demand zone, entry orders must be mapped to specific Points of Interest (POIs).

### Key Level vs. POI Distinction
- **Key Level**: A broad reference area on a higher timeframe that contains one or more specific POIs. Key Levels are NOT limit-order entry points; they serve as interaction zones where lower-timeframe confirmations must occur.
- **POI**: A precise price structure (specific candle or gap) within a Key Level.

### Priority Hierarchy of POIs
When multiple POIs exist within a single swing leg, the bot prioritizes them according to the following strict hierarchy:

$$\text{Priority 1: Fair Value Gap (FVG)} \quad > \quad \text{Priority 2: Order Block (OB) / Hidden Block} \quad > \quad \text{Priority 3: Old Highs / Lows}$$

1. **Fair Value Gap (FVG)**: Highest priority magnet and primary driver of price continuation during trend legs.
2. **Order Block (OB) / Hidden Block**: Secondary priority; primary catalyst for major trend reversals and structural shifts.
3. **Old Highs and Lows**: Liquidity pools that act as reversal targets or sweep levels when FVGs and OBs are absent or fully mitigated.

---

## 5. Order Block (OB) Classification & Detection Algorithms

An Order Block represents a specific candle structure where institutional orders were accumulated prior to an impulsive displacement.

### General OB Rules & Validation Conditions
1. **Liquidity Pool Engagement**: A valid OB MUST dig into a Liquidity Pool (HTF POI, Old High/Low, or Session Liquidity).
2. **Displacement / BOS**: The impulse move originating from the OB MUST cause a body-close BOS on the local timeframe.
3. **Mitigation Status**: An OB is **Unmitigated** if subsequent price action has not touched its open/body range. Once price touches the open/body, the OB is classified as **Mitigated**. Mitigated OBs lose order-holding capacity and act as liquidity/inducement.

### Order Block Taxonomy

#### A. Standard Order Block
- **Bullish Standard OB**: The last bearish candle prior to a bullish impulse that causes a BOS.
- **Bearish Standard OB**: The last bullish candle prior to a bearish impulse that causes a BOS.
- **Bounding Box**: Measured from the high wick to the low wick of the source candle.

#### B. Morning Star / Evening Star Order Block
A 3-candle high-precision reversal order block structure:
- **Candle 1 (Source Candle)**: Dives into a HTF liquidity pool.
- **Candle 2 (Liquidity Clearing Candle)**: Small spinning top/pin bar that sweeps Candle 1's low/high and closes inside the range.
- **Candle 3 (Engulfing Candle)**: Strong expansion candle that engulfs the range.
- **Entry Logic**:
  - If Candle 3 closes above Candle 1's Open: Set entry at Candle 1's Open.
  - If Candle 3 fails to close above Candle 1's Open: Set entry at the Morning Star OB wick/open midpoint.

#### C. Techriz Order Block (Engulfed Inverse Pin Bar)
- **Structure**: An inverse pin bar (inverted hammer or shooting star showing directional rejection) that is immediately engulfed by a strong opposing candle.
- **Logic**: Sellers/Buyers attempted to push price, but opposing institutional capital completely absorbed the liquidity and flipped price.
- **Entry**: Placed directly on the rejection wick of the inverse pin bar.

#### D. Continuation Order Block
- Formed during an active expansion leg when price creates sub-structure breaks. Serves as a re-entry zone when FVGs are absent.

#### E. Hidden Order Block
- **Identification**: On higher timeframes ($D_1 / W_1$), two consecutive candles of the same color whose wicks overlap/align at the exact same horizontal level.
- **Mechanism**: Lower timeframe inspection ($H_1 / M_{15}$) reveals an unmitigated FVG and Order Block embedded within the overlapping wick range.

---

## 6. Fair Value Gap (FVG) Imbalance Mechanics

A Fair Value Gap is a 3-candle inefficiency representing a one-sided liquidity imbalance where price moved too rapidly for opposing orders to match.

### Quantitative FVG Detection Logic
For a bullish 3-candle sequence ($C_1, C_2, C_3$):
$$\text{Bullish FVG Present} \iff \text{Low}(C_3) > \text{High}(C_1)$$
$$\text{Gap Range} = [\text{High}(C_1), \text{Low}(C_3)]$$

For a bearish 3-candle sequence ($C_1, C_2, C_3$):
$$\text{Bearish FVG Present} \iff \text{High}(C_3) < \text{Low}(C_1)$$
$$\text{Gap Range} = [\text{Low}(C_3), \text{High}(C_1)]$$

### Invalid FVG Rule
If the wick of $C_3$ extends into $C_1$'s range by more than 50% of $C_2$'s body:
$$\text{Overlap} > 0.50 \times |\text{Close}(C_2) - \text{Open}(C_2)| \implies \text{FVG is INVALID (Reclassified as Standard OB)}$$

### High-Probability FVG Rules
1. **Continuation FVGs**: Formed during strong trend expansion legs. Price taps the top of the FVG and immediately expands without reaching the underlying OB.
2. **Reversal Catalysts**: Weekly and Daily FVGs possess enough institutional volume to trigger multi-hundred-pip trend reversals.
3. **OB Validation Catalyst**: An unmitigated FVG resting directly in front of an unmitigated Order Block significantly increases the probability of the OB holding.

---

## 7. Liquidity Profiling & Inducement Validation System

Market liquidity is the fundamental fuel for all institutional price movements. Price moves continuously in a cycle from Internal Range Liquidity (IRL) to External Range Liquidity (ERL).

### Liquidity Categorization
- **Internal Range Liquidity (IRL)**: POIs located inside the active structural swing range (OBs, FVGs, Hidden Blocks).
- **External Range Liquidity (ERL)**: Major structural swing highs and lows residing outside the current range. These represent the primary **Draw on Liquidity (DOL)** and target levels.

$$\text{Universal Market Law: Price moves from } \text{IRL} \longrightarrow \text{ERL} \quad \text{and from } \text{ERL} \longrightarrow \text{IRL}$$

### Three Forms of Liquidity Traps
1. **Horizontal Liquidity**:
   Equal Highs (EQH) or Equal Lows (EQL), double tops/bottoms, and support/resistance levels tested more than 2 times.
   *Algorithmic Rule*: NEVER place entry orders on levels with $> 2$ touches. They represent retail liquidity traps and will be swept.
2. **Diagonal Liquidity**:
   Accumulation of orders along trendlines.
3. **Mitigated POI Liquidity**:
   A POI that has already been tested. Subsequent retests will fail and be swept as liquidity.

### Inducement (Trap) Rules
An **Inducement** is a minor swing high/low formed prior to an unmitigated HTF POI designed to trap premature market orders.

- **Valid Inducement Rule**:
  An internal swing low/high inside the leg that successfully broke the local swing point that created it before price retraced into the main POI.
- **No Inducement Policy**:
  A POI lacking an inducement is classified as **HIGH_RISK**. The bot must NOT place limit orders on POIs without inducement.
- **Engineered Liquidity**:
  When price approaches a POI without prior inducement, it will construct a synthetic bounce (engineered liquidity) near the POI, sweep those orders into the POI, and then execute the real trend expansion.

---

## 8. Five Institutional A+ Entry Models

The bot evaluates price action against 5 distinct institutional entry models. A setup must match at least one model to authorize trade execution.

| Model ID | Name | Primary Application | Structural Mechanics |
| :--- | :--- | :--- | :--- |
| **M1** | **Fifth Rule** | Breakout & Retest / Trend Shift | Level tested 4 times; 5th touch causes BOS and retest for expansion. |
| **M2** | **Three-Break Rule** | Retracement Leg Completion | Retracement leg forms 3 minor BOS legs; 3rd BOS feeds directly into HTF POI for reversal. |
| **M3** | **Inverse Head & Shoulders** | High-Precision Reversals (Gold/Forex) | Left Shoulder, Head (deeper sweep), Right Shoulder mitigating Left Shoulder POI/OB. |
| **M4** | **Inducement + POI** | Standard Confirmation Entry | Price taps HTF POI, forms LTF inducement, sweeps inducement into LTF OB, expands. |
| **M5** | **Engineered Liquidity** | No-Inducement Scenarios | Price creates fake bounce near POI, sweeps fake bounce into unmitigated OB, expands. |

### Model Specifications

#### Model M1: The Fifth Rule (Breakout & Retest)
- **Algorithm**:
  1. Count distinct price touches ($N$) at a horizontal boundary.
  2. If $N = 4$, mark the boundary as "PREPARE_BREAKOUT".
  3. $N = 5$ triggers a structural breakout (BOS).
  4. Wait for a single retest of the broken boundary / newly formed OB.
  5. Execute in the direction of the breakout.

#### Model M2: The Three-Break Rule (3-B BOS)
- **Algorithm**:
  1. Confirm HTF structural BOS.
  2. Track the retracement leg on the lower timeframe.
  3. Count sub-structure breaks ($B_1, B_2, B_3$) against the macro trend.
  4. If Count $< 3$, DO NOT trade reversal; retracement is incomplete.
  5. Upon completion of $B_3$, price interacts with the HTF POI. Expect immediate CHoCH reversal.

#### Model M3: Inverse Head & Shoulders
- **Algorithm**:
  1. Left Shoulder ($LS$): Forms initial low and retraces.
  2. Head ($H$): Sweeps below $LS$ into a HTF liquidity pool / POI.
  3. Impulse Break: Price breaks above the $LS$ neckline.
  4. Right Shoulder ($RS$): Price retraces to mitigate the OB/POI embedded in the $LS$ range.
  5. Execute Buy at $RS$ mitigation with Stop Loss below $H$.

#### Model M4: Inducement + HTF POI Confirmation
- **Algorithm**:
  1. Price enters HTF POI.
  2. Lower timeframe forms an internal impulse and pullback.
  3. Price sweeps the internal pullback low (inducement).
  4. Price tags the unmitigated LTF OB located below the inducement.
  5. Execute entry upon lower-timeframe body close above the source candle.

#### Model M5: Engineered Liquidity Model
- **Algorithm**:
  1. Identify HTF POI lacking prior inducement.
  2. Monitor price approaching the POI.
  3. Price forms a minor premature bounce, creating a new local swing low.
  4. Price sweeps the local swing low directly into the unmitigated HTF OB.
  5. Execute entry immediately upon liquidity sweep and rejection wick closure.

---

## 9. Change in State of Delivery (CISD) & Multi-Timeframe Matrix

Change in State of Delivery (CISD) is the lower-timeframe confirmation that proves institutional order flow has flipped direction at a HTF Key Level.

### Timeframe Correlation Matrix
To prevent timeframe noise and ensure alignment, Key Levels must be paired strictly with their corresponding CISD confirmation timeframes:

| Higher Timeframe Key Level | Correlating CISD Confirmation Timeframe | Secondary Refinement Timeframe |
| :--- | :--- | :--- |
| **Monthly ($M_1$)** | **Daily ($D_1$)** | $H_4$ |
| **Weekly ($W_1$)** | **4-Hour ($H_4$)** | $H_1$ |
| **Daily ($D_1$)** | **1-Hour ($H_1$)** | $M_{15}$ |
| **4-Hour ($H_4$)** | **15-Minute ($M_{15}$)** | $M_5$ |
| **1-Hour ($H_1$)** | **5-Minute ($M_5$)** *(Requires Kill Zone Session)* | $M_1$ |

### CISD Confirmation Detection Algorithms
A CISD confirmation is established on the correlating lower timeframe via one of three valid structural triggers:

1. **Source Candle Sweep & Rejection**:
   The candle that stabs into the Key Level (Source Candle) has its low/high swept by a subsequent candle, which then closes back inside the range with a strong body.
2. **Engulfing Candle Closure**:
   Price produces a full body-close engulfing candle beyond the open/high/low of the Source Candle.
3. **Sub-structure CHoCH**:
   On the correlating timeframe, price breaks and closes beyond the most recent internal swing point within the Key Level.

---

## 10. Market Profiles & Price Efficiency Engine (EPA/IPA)

Price behavior transitions between 5 distinct market profiles. The bot must identify the active profile to contextualize price delivery.

### The 5 Market Profiles
1. **Ranging Profile (RP)**: Consolidation within a boundary. Do not execute trades inside RP unless manipulating into a HTF Key Level.
2. **Expansion Profile (EP)**: Impulsive trend leg following a breakout or manipulation. Primary profile for trade execution.
3. **Manipulation Profile (MP)**: Liquidity sweep in the opposite direction of the true move, stabbing directly into a HTF Key Level.
4. **Retracement Profile (RTP)**: Corrective pullback leg moving toward an internal POI.
5. **Reversal Profile (RVSP)**: Rapid directional flip occurring directly upon HTF Key Level interaction.

### Efficient Price Action (EPA) vs. Inefficient Price Action (IPA)
- **Rule**: *"No EPA, No Trade."* Price must establish efficiency before high-probability expansion can continue.
- **EPA Type 1**: Price breaks structure and immediately executes a deep retracement into the local Demand/Supply zone before expanding.
- **EPA Type 2**: Price breaks structure on a higher timeframe, but lower timeframe inspection ($M_{15} / M_5$) reveals a minor, immediate touch/retest of the demand/supply zone prior to expansion.
- **Inefficient Price Action (IPA)**: Price produces a large, continuous displacement candle (dildo candle) with zero zone contact across all timeframes. Price is inefficient and MUST eventually return to rebalance the IPA range.

---

## 11. Session Liquidity & Time-of-Day Execution Filters

Time-of-day filters ensure trades are executed only during peak institutional liquidity windows (Kill Zones).

| Session / Kill Zone | Time Window (UTC) | Institutional Function & Execution Logic |
| :--- | :--- | :--- |
| **Asian Session** | 00:00 - 08:00 UTC | Establishes Asian Range High ($P_{\text{AsiaHigh}}$) and Low ($P_{\text{AsiaLow}}$). Forms liquidity boundary. |
| **London Kill Zone** | 08:00 - 12:00 UTC | **Peak CISD Window**: Sweeps $P_{\text{AsiaHigh}}$ or $P_{\text{AsiaLow}}$ into HTF Key Level; forms primary daily CISD reversal. |
| **New York Kill Zone** | 12:00 - 17:00 UTC | **Distribution Window**: Drives trend expansion toward daily ERL target (Draw on Liquidity). |

---

## 12. Risk Management, Trade Lifecycle & Bot Implementation Specification

### Algorithmic Execution Logic

```python
# Pseudocode Execution Engine for Forex Masterclass Trading Bot

def evaluate_trade_setup(symbol, current_time):
    # 1. Check Session Filter
    if not is_in_kill_zone(current_time):
        return "HOLD: Outside Kill Zone Window"

    # 2. Higher Timeframe Bias & ERL Target
    htf_bias = get_market_structure_bias(symbol, timeframe="D1")
    erl_target = get_external_range_liquidity(symbol, timeframe="D1", bias=htf_bias)

    # 3. Locate Key Level & Premium/Discount Alignment
    key_level = find_unmitigated_key_level(symbol, timeframe="H4", bias=htf_bias)
    if not is_price_in_premium_or_discount(key_level, htf_bias):
        return "REJECT: Price not in Premium (for Sells) or Discount (for Buys)"

    # 4. Inducement Verification
    has_inducement = verify_inducement_exists(symbol, key_level)
    if not has_inducement:
        if not is_engineered_liquidity_present(symbol, key_level):
            return "REJECT: No Inducement and No Engineered Liquidity"

    # 5. Correlating Timeframe CISD Confirmation Check
    cisd_confirmed = check_cisd_confirmation(symbol, key_level, cisd_tf="M15")
    if not cisd_confirmed:
        return "HOLD: Awaiting Lower Timeframe CISD Confirmation"

    # 6. Validate A+ Entry Model
    active_model = match_entry_model(symbol, key_level)
    if active_model is None:
        return "REJECT: Setup does not match any A+ Entry Model"

    # 7. Risk-to-Reward (RR) Calculation
    entry_price = calculate_entry_price(cisd_confirmed)
    stop_loss = calculate_protected_stop_loss(cisd_confirmed, buffer_pips=10)
    take_profit = erl_target.price

    rr_ratio = calculate_risk_reward(entry_price, stop_loss, take_profit)
    if rr_ratio < 3.0:
        return f"REJECT: Risk-to-Reward Ratio ({rr_ratio:.2f}) < Minimum 1:3 Requirement"

    # 8. Dispatch Execution Order
    dispatch_order(
        symbol=symbol,
        order_type="LIMIT" if active_model.requires_limit else "MARKET",
        entry=entry_price,
        sl=stop_loss,
        tp=take_profit,
        risk_percent=1.0
    )
    return "SUCCESS: Trade Dispatched"
```

### Risk & Order Management Parameters
- **Minimum Risk-to-Reward Ratio**: Strictly $RR \ge 1:3$. Setups yielding $< 1:3$ are rejected automatically.
- **Stop Loss Placement**: Placed strictly beyond the invalidation level (the extreme wick of the CISD source candle or protected structural swing point) with a minimum 10-pip buffer on lower timeframes ($M_{15} / M_5$).
- **Take Profit Mapping**: Mapped directly to the primary External Range Liquidity (ERL) draw on liquidity (untested structural swing high/low).
- **Position Invalidation / Break-Even Adjustment**:
  - Move Stop Loss to Break-Even ($SL = P_{\text{entry}}$) ONLY after price achieves a 1:2 RR expansion AND completes a secondary sub-structure BOS in the trade direction.
  - If a trade is stopped out at $SL$, the setup is invalidated; re-entry is prohibited unless a completely new HTF Key Level and CISD form.
