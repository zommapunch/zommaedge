"""
GF / PW / CW - jo logic live pipeline me chalta hai (NSE option chain -> levels)

Ye file naya method nahi hai. Ye wahi code hai jo chalta hua pipeline use karta hai:
  - `nifty_alert_v3.py` ka `compute_levels()` - NIFTY ke 8:15 / 8:50 brief, alert kit,
    aur 4 AM / 4 PM set refresh, sab isi se aate hain.
  - Dashboard ke baaki symbols (BANKNIFTY, stocks) bhi isi function se chalte hain, bas
    window per-symbol hoti hai (neeche "Window" dekho).

Ek hi jagah, padhne layak, rakha gaya hai. Maths me kuch badla nahi gaya.

Is file me kya hai:
  1. Neeche 8 steps me poora logic - kaunse number kahan se aate hain, kaunsa formula
     lagta hai, aur kya rule hai. Code me bhi wahi 8 steps comments me hain.
  2. `compute_levels()` - asli function, jaisa pipeline me hai.
  3. `trace_levels()` - wahi function ka result leke har step ke asli numbers chhaapta hai.
  4. "LIVE EXAMPLE" section (neeche) - 17-Dec-2026 ke asli chain pe poora trace, verbatim.
     Wo numbers code chalake nikle hain, type nahi kiye.

Chalane ka tarika:
    python3 gex_levels.py option-chain-ED-NIFTY-22-Dec-2026.csv
    python3 gex_levels.py option-chain-ED-NIFTY-22-Dec-2026.csv --days-to-expiry 5 --trace

--------------------------------------------------------------------------------------
TEEN LEVELS (ek line me)
--------------------------------------------------------------------------------------
GF  (gamma flip)  = jahan total net GEX zero cross karta hai jab spot ko hilate hain
                    (gamma har naye spot pe dobara compute, IV aur OI fix). True flip.
CW  (call wall)   = jis strike pe net GEX sabse zyada positive hai.
PW  (put wall)    = jis strike pe net GEX sabse zyada negative hai.
proxy 0-X         = spot fix rakh ke net GEX curve ka zero crossing (fallback/reference,
                    GF nahi).

--------------------------------------------------------------------------------------
POORA LOGIC - 8 STEP
--------------------------------------------------------------------------------------
STEP 1  INPUT - NSE option chain CSV
    Har row ek strike hai: us strike ka call OI, call IV, call LTP, aur put LTP, put IV,
    put OI. Columns fixed hain (neeche "INPUT" section me list).
    IV kahin se guess nahi hoti: call side ke liye usi row ka CALLS IV column, put side ke
    liye usi row ka PUTS IV column. Koi ATM IV bhar ke nahi daali jaati, koi interpolation
    nahi. Jo CSV me hai wahi.
    Agar kisi strike pe IV 0 (ya blank) hai to us strike ka us side ka gamma 0 maan liya
    jaata hai - us strike ka wo side GEX me kuch nahi jodta. (Deep ITM strikes pe NSE aksar
    IV blank chhod deti hai; un rows ka wahi hota hai.)

STEP 2  TIME - T saal me
    T = max(dte, 0.25) / 365
    dte = expiry - as-of (din me). Expiry day pe dte 0 hota hai, usse gamma formula me
    divide-by-zero chala jaata, isliye 0.25 din ka floor hai.
    r = 0 (pipeline rate 0 pe chalti hai - isliye formula me r ka term hai par 0 hai).

STEP 3  WINDOW - kaunsi strikes hisaab me aati hain
    atm  = round(spot / 50) * 50
    band = atm +/- 20 * 50   (= +/- 1000 points)
    strikes = band ke andar wali, aur sirf 100 ke multiple wali (NIFTY ka GEX grid).
    Poore chain pe levels nahi bante - sirf isi window pe. Window badalne se GF halka
    move karta hai (walls aur proxy flip nahi hilte, wo per-strike hain).
    5 se kam strikes mile to function error deta hai, chupchap kuch nahi maanta.

STEP 4  GAMMA - Black-Scholes gamma, har strike ka
    sigma = IV / 100            (NSE chain IV % me hoti hai)
    d1    = (ln(S/K) + (r + sigma^2/2) * T) / (sigma * sqrt(T))
    gamma = phi(d1) / (S * sigma * sqrt(T)),   phi = exp(-d1^2/2) / sqrt(2*pi)
    IV 0 ho to gamma = 0.

STEP 5  GEX - per strike, spot fix
    call_gex[k] = gamma(spot, k, call_iv) * call_oi * spot^2 * lot / 1e9
    put_gex[k]  = gamma(spot, k, put_iv)  * put_oi  * spot^2 * lot / 1e9
    net_gex[k]  = call_gex[k] - put_gex[k]
    lot = 65 (NIFTY lot), /1e9 sirf scale hai. Scale se crossing (zero) aur argmax/argmin
    nahi badalte - isliye units se level ka number nahi badalta.

STEP 6  TOTAL - spot hilane pe total net GEX
    tot(S) = sum over window strikes of
             ( gamma(S, k, call_iv) * call_oi - gamma(S, k, put_iv) * put_oi )
             * S^2 * lot / 1e9
    Yahan S badalta hai, aur gamma me S do jagah aata hai: d1 ke andar ln(S/K) me, aur
    bahar 1/S me. K, IV, OI, T sab fix rehte hain - matlab "agar spot S hota to aaj ke
    OI/IV pe net GEX kya hota".

STEP 7  GF - zero crossing
    tot(S) ko window ke do kinaron ke beech (ks[0] se ks[-1]) 300 barabar points pe
    compute karte hain. Jahan do lagatar samples ka sign badalta hai, wahan seedhi line
    se crossing nikalte hain:
        x = x_i + (0 - y_i) * (x_{i+1} - x_i) / (y_{i+1} - y_i)
    Ek se zyada crossing mil sakti hain. Rule: spot ke sabse kareeb wali jeet ti hai.
    Koi crossing na mile to GF = None - koi number assume nahi hota, wall pe clamp nahi
    hota. Us case me proxy 0-X reference level hota hai.

STEP 8  CW / PW - walls
    CW = us strike ka number jahan net_gex sabse zyada positive hai   (argmax net_gex)
    PW = us strike ka number jahan net_gex sabse zyada negative hai   (argmin net_gex)
    Ye `highest_call_gex_strike` / `highest_put_gex_strike` se ALAG hain: wo do sirf
    ek-ek side ka max hain (call side ka max, put side ka max). Wall NET (call minus put)
    se banta hai - isliye call wall wahi strike hoti hai jahan calls puts ko sabse zyada
    dabate hain.

    Ek catch: agar max/min net GEX window ke sabse pehle ya sabse aakhri strike pe girta
    hai to wo wall window ka artifact hai, market ka level nahi (bahar dekho to shayad
    usse bhi bada ho). Pipeline ise `band_edge_wall` flag se mark karti hai. Is file me
    flag compute nahi hota (wo multi_gex.py ka kaam hai), par window edge pe wall aaye to
    use window ke bahar mat padho.

--------------------------------------------------------------------------------------
PROXY FLIP ("Proxy 0-X")
--------------------------------------------------------------------------------------
    Spot fix rakh ke per-strike net GEX ka curve banate hain (STEP 5 ka net_gex, strike
    ke saath). Jahan do lagatar strikes ke net GEX ka sign badalta hai, wahan linear
    interpolation se crossing nikalte hain:
        x = K_i + (0 - net_i) * (K_{i+1} - K_i) / (net_{i+1} - net_i)
    Ye GF NAHI hai: GF me spot hilta hai aur gamma dobara compute hota hai, proxy me
    sirf strikes ke beech line khinchti hai. Isliye naam alag hai. Screener isi ko
    "proxy bullish / proxy bearish" bolta hai.

--------------------------------------------------------------------------------------
DO JAGAH, EK HI MATHS - ek chhota farq
--------------------------------------------------------------------------------------
GF ka core (upar wala) dono jagah same hai, lekin publish karne se pehle dashboard wala
path ek filter lagata hai:

  NIFTY brief / alert  (nifty_alert_v3 -> bot.py -> process())
      GF = spot ke sabse kareeb wala crossing. Koi band filter nahi. compute_levels jo
      deta hai wahi chhapta hai (8:15 / 8:50 brief, alert kit, 4 AM / 4 PM set refresh).

  Dashboard set  (multi_gex.py -> run())
      Same compute_levels, phir saari crossings me se sirf wo rakhta hai jo KDE density
      band [KDE PW, KDE CW] ke andar hain (KDE modes gex_chart.py deta hai). Band ke
      andar koi crossing na ho to GF null - wall pe clamp nahi karta. Jis symbol pe window
      spot ka +/-% hai aur crossing nahi mila, wahan window poore chain tak chaudi ho
      jaati hai (levels JSON me `widened_to_full_chain`).

Matlab: jab spot ke sabse kareeb wala crossing KDE band ke andar hota hai, dono jagah ek
hi number aata hai. Alag tab hote hain jab nearest crossing band ke bahar ho - tab brief
number deta hai aur dashboard null. Isliye ek hi chain pe do jagah GF alag dikh sakta hai.

--------------------------------------------------------------------------------------
WINDOW (kaunsi strikes andar aati hain)
--------------------------------------------------------------------------------------
Levels poore chain pe nahi bante - ek window pe bante hain, aur window badalne se GF
halka move karta hai (walls aur proxy flip nahi hilte).

NIFTY (default, yahi is file me hai):
    step  = 50   -> atm = round(spot / 50) * 50
    grid  = 100  -> sirf 100 ke multiple wali strikes
    side  = 20   -> atm se +/- 20 * 50 = +/- 1000 points

Dashboard ke baaki symbols: window per-symbol hoti hai - kuch pe fixed side (strikes ki ginti),
kuch pe spot ka +/- % (jaise 10%), kuch pe poora chain. Window badalne pe bhi function wahi
rehta hai - sirf `strikes_each_side` / `only_multiple_of` badalte hain. Jo exact window aaj
chal rahi hai wo levels JSON ke `window` block me likhi hoti hai.

--------------------------------------------------------------------------------------
INPUT
--------------------------------------------------------------------------------------
NSE option-chain CSV (jo NSE se download hoti hai, ya jo pipeline NSE API se banata hai).
Row me 22 columns, ye positions padhi jaati hain:
    col 1  = call OI          col 4  = call IV (%)     col 5  = call LTP
    col 11 = STRIKE
    col 17 = put LTP          col 18 = put IV (%)      col 21 = put OI
Header rows (spot / "As on" date) optional hain - mile to spot wahan se, warna put-call
parity se.

Run:
    python3 gex_levels.py option-chain-ED-NIFTY-22-Dec-2026.csv
"""

import csv
import glob
import hashlib
import math
import os
import re
import sys
from datetime import datetime

# ================= CONFIG (nifty_alert_v3.py ke wahi values) =================
LOT_SIZE = 65             # NIFTY lot (NSE bhavcopy se; badalta rehta hai)
STRIKE_STEP_CSV = 50      # atm rounding ke liye step
ONLY_MULTIPLE_OF = 100    # sirf 100 ke multiple wali strikes
STRIKES_EACH_SIDE = 20    # atm +/- (20 x 50) = +/- 1000 points
RISK_FREE_RATE = 0.0      # r = 0 (pipeline isi pe chalti hai)
VEX_CONTRACT_MULT = 100
BW_FACTOR = 1.8           # sirf chart ke KDE ke liye
MIN_DTE_DAYS = 0.25       # expiry day pe div-by-zero se bachne ke liye floor
CROSS_SAMPLES = 300       # tot(S) curve kitne points pe sample hota hai (STEP 7)
# ============================================================================


# ----------------------- CSV parsing -----------------------

def _num(x):
    x = (x or "").replace(",", "").strip()
    try:
        return float(x)
    except ValueError:
        return 0.0


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_chain_csv(path):
    """
    NSE option-chain CSV parse karta hai.
    Returns (chain, meta):
      chain: {strike: {c_oi, c_iv, c_ltp, p_ltp, p_iv, p_oi}}
      meta:  {spot_hint, asof_date, expiry_from_name}
    Data rows auto-detect hote hain (col 11 = STRIKE), fixed row-skip nahi.
    """
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))

    meta = {"spot_hint": None, "asof_date": None, "expiry_from_name": None}

    # header rows me spot + snapshot date dhoondo
    head = " | ".join(" ".join(r) for r in rows[:5])
    m = re.search(r"NIFTY\s+([\d,]+(?:\.\d+)?)", head)
    if m:
        meta["spot_hint"] = _num(m.group(1))
    m = re.search(r"As on\s+([A-Za-z]{3}\s+\d{1,2},\s*\d{4})", head)
    if m:
        try:
            meta["asof_date"] = datetime.strptime(m.group(1).replace("  ", " "), "%b %d, %Y").date()
        except ValueError:
            pass

    # expiry filename se: option-chain-ED-NIFTY-22-Dec-2026.csv
    m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", os.path.basename(path))
    if m:
        try:
            meta["expiry_from_name"] = datetime.strptime("-".join(m.groups()), "%d-%b-%Y").date()
        except ValueError:
            pass

    chain = {}
    for r in rows:
        if len(r) >= 22:
            k = _num(r[11])
            if k > 0:
                chain[k] = dict(
                    c_oi=_num(r[1]), c_iv=_num(r[4]), c_ltp=_num(r[5]),
                    p_ltp=_num(r[17]), p_iv=_num(r[18]), p_oi=_num(r[21]),
                )
    if not chain:
        raise ValueError(f"{path}: koi option-chain row nahi mili (STRIKE col detect fail)")
    return chain, meta


def derive_spot(chain, spot_hint=None):
    """
    Spot: 1) CSV header hint  2) put-call parity median: S ~ K + C - P
    (liquid strikes pe, jahan dono side LTP > 0 ho)
    """
    if spot_hint and spot_hint > 0:
        return spot_hint
    fwds = [k + d["c_ltp"] - d["p_ltp"]
            for k, d in chain.items() if d["c_ltp"] > 0 and d["p_ltp"] > 0]
    if not fwds:
        raise ValueError("Spot derive nahi hua: header hint nahi aur parity ke liye liquid strikes nahi. --spot do.")
    fwds.sort()
    return fwds[len(fwds) // 2]


def pick_newest_csv(csv_dir="data"):
    paths = glob.glob(os.path.join(csv_dir, "*.csv"))
    if not paths:
        raise FileNotFoundError(f"'{csv_dir}' me koi CSV nahi.")
    return max(paths, key=os.path.getmtime)


# ----------------------- GF / CW / PW (yahi asli maths hai) -----------------------

def compute_levels(chain, spot, days_to_expiry,
                   lot=LOT_SIZE, step=STRIKE_STEP_CSV,
                   only_multiple_of=ONLY_MULTIPLE_OF,
                   strikes_each_side=STRIKES_EACH_SIDE,
                   rate=RISK_FREE_RATE):
    """Chain + spot + DTE -> GF, CW, PW (aur baaki levels jo pipeline chhap deta hai).

    Neeche ke STEP numbers docstring ke 8 steps se match karte hain.
    """

    # STEP 2 - T saal me. Expiry day pe 0 nahi rakhte, warna gamma blow up karta hai.
    T = max(days_to_expiry, MIN_DTE_DAYS) / 365.0
    R = rate

    # STEP 3 - window: atm ke aas paas, sirf grid wali strikes
    atm = round(spot / step) * step
    ks = [k for k in sorted(chain)
          if atm - strikes_each_side * step <= k <= atm + strikes_each_side * step
          and k % only_multiple_of == 0]
    if len(ks) < 5:
        raise ValueError(f"ATM {atm} ke aas-paas sirf {len(ks)} strikes mili, chain check karo.")

    # STEP 4 - Black-Scholes gamma. IV % me aati hai (NSE chain me wahi hai), isliye /100.
    # S yahan badalta hai (hypothetical spot), K/IV/T fix.
    def g(S, K, iv):
        """gamma = phi(d1) / (S * sigma * sqrt(T))"""
        if iv <= 0:
            return 0.0
        s = iv / 100.0
        sq = math.sqrt(T)
        d1 = (math.log(S / K) + (R + 0.5 * s * s) * T) / (s * sq)
        return math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) / (S * s * sq)

    def v(S, K, iv):
        """Vanna (vanna flip ke liye; GF/CW/PW me iska role nahi)."""
        if iv <= 0:
            return 0.0
        s = iv / 100.0
        sq = math.sqrt(T)
        d1 = (math.log(S / K) + (R + 0.5 * s * s) * T) / (s * sq)
        d2 = d1 - s * sq
        return -math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) * d2 / s

    D = chain

    # STEP 5 - per-strike GEX: gamma x OI x S^2 x lot, /1e9.
    # IV strike ke apne side se: call ke liye c_iv + c_oi, put ke liye p_iv + p_oi.
    cg = [g(spot, k, D[k]["c_iv"]) * D[k]["c_oi"] * spot ** 2 * lot / 1e9 for k in ks]
    pg = [g(spot, k, D[k]["p_iv"]) * D[k]["p_oi"] * spot ** 2 * lot / 1e9 for k in ks]
    ng = [a - b for a, b in zip(cg, pg)]           # net GEX per strike

    # STEP 6 - total net GEX agar spot S hota (gamma dobara compute, IV/OI fix)
    def tot(S):
        return sum((g(S, k, D[k]["c_iv"]) * D[k]["c_oi"]
                    - g(S, k, D[k]["p_iv"]) * D[k]["p_oi"]) * S * S * lot / 1e9 for k in ks)

    # STEP 7 ka tool - [lo, hi] pe N barabar points, sign badle wahan linear interpolation.
    # keep diya ho to samples usme rakh dete hain (sirf trace ke liye, maths pe asar nahi).
    def cross(f, lo, hi, N=CROSS_SAMPLES, keep=None):
        xs = [lo + i * (hi - lo) / (N - 1) for i in range(N)]
        ys = [f(x) for x in xs]
        if keep is not None:
            keep.append((xs, ys))
        out = []
        for i in range(N - 1):
            a, b = ys[i], ys[i + 1]
            if a * b < 0:
                out.append(xs[i] + (0 - a) * (xs[i + 1] - xs[i]) / (b - a))
        return out

    # STEP 7 - GF (gamma flip)
    tot_samples = []
    cr = cross(tot, ks[0], ks[-1], keep=tot_samples)
    # Kai crossing ho to spot ke sabse kareeb wali. Koi na mile to None (assume nahi).
    true_gamma_flip = min(cr, key=lambda f: abs(f - spot)) if cr else None

    # proxy flip - net GEX curve (spot fixed) ka zero crossing, strikes ke beech
    pc = []
    for i in range(len(ks) - 1):
        a, b = ng[i], ng[i + 1]
        if a * b < 0:
            pc.append(ks[i] + (0 - a) * (ks[i + 1] - ks[i]) / (b - a))
    proxy_flip = min(pc, key=lambda f: abs(f - spot)) if pc else None

    # STEP 8 - CW / PW: net GEX ke extremes
    i_cn = max(range(len(ng)), key=lambda i: ng[i])   # sabse zyada positive net GEX -> CW
    i_pn = min(range(len(ng)), key=lambda i: ng[i])   # sabse zyada negative net GEX -> PW
    i_cg = max(range(len(cg)), key=lambda i: cg[i])   # sirf call side ka max (CW se alag)
    i_pg = max(range(len(pg)), key=lambda i: pg[i])   # sirf put side ka max (PW se alag)

    # vanna flip band (GF/CW/PW nahi; pipeline ise sath me chhapta hai)
    VM = VEX_CONTRACT_MULT

    def vl(S, K, iv, oi):
        return v(S, K, iv) * oi * VM * S * 0.01 / 1e9

    nv = [vl(spot, k, D[k]["c_iv"], D[k]["c_oi"]) - vl(spot, k, D[k]["p_iv"], D[k]["p_oi"]) for k in ks]

    def tv(S):
        return sum(vl(S, k, D[k]["c_iv"], D[k]["c_oi"]) - vl(S, k, D[k]["p_iv"], D[k]["p_oi"]) for k in ks)

    vc = cross(tv, ks[0], ks[-1])
    # Vanna do jagah cross kar sakta hai aur dono spot se lagbhag barabar door ho sakte hain,
    # isliye dono edges publish hote hain (band), ek number nahi.
    vanna_flip_low = max([x for x in vc if x <= spot], default=None)
    vanna_flip_high = min([x for x in vc if x >= spot], default=None)
    vanna_flip = min(vc, key=lambda f: abs(f - spot)) if vc else None

    # Trace ke liye beech ke numbers. Ye block sirf padhne/chhapne ke liye hai -
    # GF/CW/PW ke numbers isse nahi aate, isliye maths pe koi asar nahi.
    detail = {
        "T": T,
        "atm": atm,
        "window_band": (atm - strikes_each_side * step, atm + strikes_each_side * step),
        "chain_strikes": len(chain),
        "c_iv": [D[k]["c_iv"] for k in ks],
        "c_oi": [D[k]["c_oi"] for k in ks],
        "p_iv": [D[k]["p_iv"] for k in ks],
        "p_oi": [D[k]["p_oi"] for k in ks],
        "c_gamma": [g(spot, k, D[k]["c_iv"]) for k in ks],
        "p_gamma": [g(spot, k, D[k]["p_iv"]) for k in ks],
        "tot_xs": tot_samples[0][0] if tot_samples else [],
        "tot_ys": tot_samples[0][1] if tot_samples else [],
    }

    return {
        "spot": spot,
        "atm": atm,
        "strikes": ks,
        "call_gex": cg,
        "put_gex": pg,
        "net_gex": ng,
        "net_vex": nv,
        "gamma_flip": true_gamma_flip,      # GF
        "all_gamma_flips": cr,              # saari crossings (window ke andar)
        "proxy_flip": proxy_flip,           # "Proxy 0-X"
        "vanna_flip": vanna_flip,
        "vanna_flip_low": vanna_flip_low,
        "vanna_flip_high": vanna_flip_high,
        "all_vanna_flips": vc,
        "call_wall": ks[i_cn],              # CW
        "put_wall": ks[i_pn],               # PW
        "highest_call_gex_strike": ks[i_cg],
        "highest_put_gex_strike": ks[i_pg],
        "total_net_gex": sum(ng),
        "total_net_vex": sum(nv),
        "detail": detail,
    }


# ----------------------- trace: har step ke asli numbers -----------------------

def trace_levels(chain, r, csv_path=None, dte=None, expiry=None, asof=None):
    """compute_levels ke result se har step ke numbers chhaapta hai.

    Kuch re-compute nahi karta - jo compute_levels ne nikala wahi chhapta hai (sirf
    detail block se beech ke gamma/samples uthata hai).
    """
    d = r["detail"]
    ks, cg, pg, ng = r["strikes"], r["call_gex"], r["put_gex"], r["net_gex"]
    spot = r["spot"]

    def f2(x):
        return "none" if x is None else f"{x:,.2f}"

    def f6(x):
        return "none" if x is None else f"{x:,.6f}"

    print("=" * 88)
    print("TRACE - har step ke asli numbers (yahi code, yahi chain)")
    print("=" * 88)
    if csv_path:
        print(f"chain file    : {os.path.basename(csv_path)}")
        print(f"chain sha256  : {_sha256(csv_path)}")

    print()
    print("STEP 1  input")
    print(f"  chain me strikes : {d['chain_strikes']} rows")
    print(f"  spot             : {spot:,.2f}   (CSV header se)")
    print(f"  as-of            : {asof}    expiry : {expiry}")

    print()
    print("STEP 2  time")
    print(f"  dte = {dte:g} din   ->   T = {dte:g}/365 = {d['T']:.10f} saal     r = {RISK_FREE_RATE}")

    print()
    print("STEP 3  window")
    print(f"  atm   = round({spot:,.2f} / {STRIKE_STEP_CSV}) * {STRIKE_STEP_CSV} = {d['atm']:,.0f}")
    print(f"  band  = {d['window_band'][0]:,.0f} .. {d['window_band'][1]:,.0f}"
          f"   (atm +/- {STRIKES_EACH_SIDE} x {STRIKE_STEP_CSV})")
    print(f"  grid  = sirf {ONLY_MULTIPLE_OF} ke multiples")
    print(f"  window = {len(ks)} strikes: {ks[0]:,.0f} .. {ks[-1]:,.0f}")

    print()
    print("STEP 4 + 5  har strike ka IV, gamma, GEX (spot fix)")
    print("  strike    c_iv    c_oi     c_gamma     c_gex   p_iv    p_oi     p_gamma     p_gex    net_gex")
    for i, k in enumerate(ks):
        print(f"  {k:>7,.0f} {d['c_iv'][i]:>6.2f} {d['c_oi'][i]:>7,.0f} {d['c_gamma'][i]:>11.3e}"
              f" {cg[i]:>+8.3f} {d['p_iv'][i]:>6.2f} {d['p_oi'][i]:>7,.0f} {d['p_gamma'][i]:>11.3e}"
              f" {pg[i]:>+8.3f} {ng[i]:>+8.3f}")

    print()
    print("STEP 6  total net GEX (spot fix, window ka jod)")
    print(f"  total = {r['total_net_gex']:+,.2f}")

    print()
    print("STEP 7  tot(S) curve - spot hila ke gamma dobara")
    xs, ys = d["tot_xs"], d["tot_ys"]
    print(f"  samples = {len(xs)} points, {xs[0]:,.0f} -> {xs[-1]:,.0f}"
          f"   (step {xs[1] - xs[0]:.4f} pts)")
    brackets = [(i, ys[i], ys[i + 1]) for i in range(len(ys) - 1) if ys[i] * ys[i + 1] < 0]
    print(f"  sign changes = {len(brackets)}")
    for i, a, b in brackets:
        print(f"  bracket : S={xs[i]:,.2f} -> {a:+.4f} ;  S={xs[i + 1]:,.2f} -> {b:+.4f}")
        print(f"  crossing = {xs[i]:,.2f} + (0 - ({a:+.4f})) * ({xs[i + 1]:,.2f} - {xs[i]:,.2f})"
              f" / ({b:+.4f} - ({a:+.4f}))")
        print(f"           = {xs[i] + (0 - a) * (xs[i + 1] - xs[i]) / (b - a):,.4f}")
    print(f"  crossings = {[round(c, 4) for c in r['all_gamma_flips']]}")
    if r["gamma_flip"] is None:
        print("  GF = none (window me koi crossing nahi - koi number assume nahi karte)")
    else:
        print(f"  GF = {r['gamma_flip']:,.4f}   (spot se {abs(r['gamma_flip'] - spot):,.2f} pts door)")

    print()
    print("STEP 8  CW / PW - per-strike net GEX ke extremes")
    order = sorted(range(len(ng)), key=lambda i: ng[i])
    top3 = order[::-1][:3]
    bot3 = order[:3]
    print("  sabse zyada positive net GEX : "
          + " | ".join(f"{ks[i]:,.0f} {ng[i]:+.2f}" for i in top3))
    print(f"  CW (argmax) = {r['call_wall']:,.0f}")
    print("  sabse zyada negative net GEX : "
          + " | ".join(f"{ks[i]:,.0f} {ng[i]:+.2f}" for i in bot3))
    print(f"  PW (argmin) = {r['put_wall']:,.0f}")
    print(f"  (highest call GEX strike {r['highest_call_gex_strike']:,.0f},"
          f" highest put GEX strike {r['highest_put_gex_strike']:,.0f} - CW/PW se alag)")

    print()
    print("PROXY 0-X - net GEX curve (spot fix) ka zero crossing")
    for i in range(len(ks) - 1):
        a, b = ng[i], ng[i + 1]
        if a * b < 0:
            print(f"  pair : {ks[i]:,.0f} -> {a:+.4f} ;  {ks[i + 1]:,.0f} -> {b:+.4f}")
            print(f"  crossing = {ks[i]:,.0f} + (0 - ({a:+.4f})) * ({ks[i + 1]:,.0f} - {ks[i]:,.0f})"
                  f" / ({b:+.4f} - ({a:+.4f}))")
    print(f"  proxy flip = {f2(r['proxy_flip'])}")

    print()
    print("VANNA BAND (GF/CW/PW nahi, sath me chhapta hai)")
    print(f"  crossings = {[round(c, 2) for c in r['all_vanna_flips']]}")
    print(f"  band = {f2(r['vanna_flip_low'])} / {f2(r['vanna_flip_high'])}")

    print()
    print("RESULT")
    print(f"  spot {spot:,.2f}  ->  GF {f2(r['gamma_flip'])}  |  CW {r['call_wall']:,.0f}"
          f"  |  PW {r['put_wall']:,.0f}   (proxy 0-X {f2(r['proxy_flip'])})")
    print(f"  GF full precision : {f6(r['gamma_flip'])}")
    print(f"  net GEX total     : {r['total_net_gex']:+.6f}")
    print("=" * 88)


# =====================================================================================
# LIVE EXAMPLE - 17-Dec-2026 ka asli NSE chain, isi code se chalake
# =====================================================================================
# Chain : option-chain-ED-NIFTY-22-Dec-2026.csv  (as-of 17-Dec-2026 15:45 IST, exp 22-Dec-2026)
# sha256: 9104d2175b81babfa732b5c53f4c5b5a7e98d0e3de5accdfa3a0bb171fe78e79
#         (yahi chain jisse 18-Dec 08:15 ka levels.json bana tha)
# Command: python3 gex_levels.py option-chain-ED-NIFTY-22-Dec-2026.csv --days-to-expiry 5 --trace
#
# Neeche us command ka poora output hai, jaisa aaya waisa (# ke saath), ek line bhi
# badle bina. Ye type nahi kiya gaya - file ka output paste kiya gaya hai. Wahi command
# dobara chalao to bilkul yahi numbers aate hain. levels.json ne isi chain pe jo likha tha:
#   gamma_flip 25588.092981794856 | call_wall 26000.0 | put_wall 25500.0
#   proxy_flip 25665.21732141064 | total_net_gex 5549.548005996591
#   vanna_flip_low 25009.210277247854 | vanna_flip_high 26255.396163326233
#
# >>> LIVE-EXAMPLE-TRACE
# ========================================================================================
# TRACE - har step ke asli numbers (yahi code, yahi chain)
# ========================================================================================
# chain file    : option-chain-ED-NIFTY-22-Dec-2026.csv
# chain sha256  : 9104d2175b81babfa732b5c53f4c5b5a7e98d0e3de5accdfa3a0bb171fe78e79
#
# STEP 1  input
#   chain me strikes : 118 rows
#   spot             : 25,660.25   (CSV header se)
#   as-of            : None    expiry : 2026-12-22
#
# STEP 2  time
#   dte = 5 din   ->   T = 5/365 = 0.0136986301 saal     r = 0.0
#
# STEP 3  window
#   atm   = round(25,660.25 / 50) * 50 = 25,650
#   band  = 24,650 .. 26,650   (atm +/- 20 x 50)
#   grid  = sirf 100 ke multiples
#   window = 20 strikes: 24,700 .. 26,600
#
# STEP 4 + 5  har strike ka IV, gamma, GEX (spot fix)
#   strike    c_iv    c_oi     c_gamma     c_gex   p_iv    p_oi     p_gamma     p_gex    net_gex
#    24,700  25.95     195   2.283e-04   +1.905  17.60  45,287   1.334e-04 +258.521 -256.616
#    24,800  22.64     271   2.520e-04   +2.923  16.53 102,459   1.671e-04 +732.874 -729.951
#    24,900  15.20     315   2.062e-04   +2.780  15.74  72,090   2.193e-04 +676.583 -673.803
#    25,000  21.76   4,328   3.568e-04  +66.099  14.96 124,799   2.893e-04 +1545.467 -1479.368
#    25,100  19.68     796   4.217e-04  +14.367  14.37 111,809   3.863e-04 +1848.705 -1834.338
#    25,200  18.26   1,886   5.036e-04  +40.653  13.84 102,178   5.095e-04 +2228.071 -2187.418
#    25,300  17.03   3,945   6.022e-04 +101.677  13.37  76,417   6.559e-04 +2145.119 -2043.442
#    25,400  16.28   7,064   7.035e-04 +212.695  12.96  69,370   8.136e-04 +2415.534 -2202.839
#    25,500  15.54  40,988   8.030e-04 +1408.678  12.77 129,807   9.497e-04 +5276.318 -3867.640
#    25,600  15.02  73,921   8.754e-04 +2769.705  12.51  96,648   1.047e-03 +4330.738 -1561.033
#    25,700  14.80 112,355   8.946e-04 +4301.920  12.19  74,772   1.084e-03 +3469.366 +832.554
#    25,800  14.49 176,801   8.732e-04 +6607.752  11.91  56,173   1.037e-03 +2492.090 +4115.661
#    25,900  14.28 124,723   8.005e-04 +4273.037  11.45  27,859   9.161e-04 +1092.301 +3180.736
#    26,000  14.27 202,677   6.871e-04 +5960.544  10.65  42,469   7.195e-04 +1307.723 +4652.821
#    26,100  14.33 102,143   5.596e-04 +2446.221   0.00  12,382   0.000e+00   +0.000 +2446.221
#    26,200  14.44 133,239   4.353e-04 +2482.529   0.00   6,940   0.000e+00   +0.000 +2482.529
#    26,300  14.61 112,957   3.263e-04 +1577.543   0.00   4,386   0.000e+00   +0.000 +1577.543
#    26,400  14.85 113,208   2.383e-04 +1154.571   0.00   1,519   0.000e+00   +0.000 +1154.571
#    26,500  15.62 179,908   1.832e-04 +1410.532   0.00  18,214   0.000e+00   +0.000 +1410.532
#    26,600  16.27  89,155   1.396e-04 +532.829   0.00     586   0.000e+00   +0.000 +532.829
#
# STEP 6  total net GEX (spot fix, window ka jod)
#   total = +5,549.55
#
# STEP 7  tot(S) curve - spot hila ke gamma dobara
#   samples = 300 points, 24,700 -> 26,600   (step 6.3545 pts)
#   sign changes = 1
#   bracket : S=25,583.28 -> -360.2117 ;  S=25,589.63 -> +115.1331
#   crossing = 25,583.28 + (0 - (-360.2117)) * (25,589.63 - 25,583.28) / (+115.1331 - (-360.2117))
#            = 25,588.0930
#   crossings = [25588.093]
#   GF = 25,588.0930   (spot se 72.16 pts door)
#
# STEP 8  CW / PW - per-strike net GEX ke extremes
#   sabse zyada positive net GEX : 26,000 +4652.82 | 25,800 +4115.66 | 25,900 +3180.74
#   CW (argmax) = 26,000
#   sabse zyada negative net GEX : 25,500 -3867.64 | 25,400 -2202.84 | 25,200 -2187.42
#   PW (argmin) = 25,500
#   (highest call GEX strike 25,800, highest put GEX strike 25,500 - CW/PW se alag)
#
# PROXY 0-X - net GEX curve (spot fix) ka zero crossing
#   pair : 25,600 -> -1561.0330 ;  25,700 -> +832.5535
#   crossing = 25,600 + (0 - (-1561.0330)) * (25,700 - 25,600) / (+832.5535 - (-1561.0330))
#   proxy flip = 25,665.22
#
# VANNA BAND (GF/CW/PW nahi, sath me chhapta hai)
#   crossings = [25009.21, 26255.4]
#   band = 25,009.21 / 26,255.40
#
# RESULT
#   spot 25,660.25  ->  GF 25,588.09  |  CW 26,000  |  PW 25,500   (proxy 0-X 25,665.22)
#   GF full precision : 25,588.092982
#   net GEX total     : +5549.548006
# ========================================================================================
#
# Dhyan do: 26,100 se upar put IV 0.00 hai (NSE ne OTM puts pe IV blank chhodi thi),
# isliye wahan put gamma 0 aur put GEX 0.000 hai. Yahi STEP 1 ka rule hai - IV
# kahin se bhari nahi jaati. Isi wajah se 26,000 ka CW net GEX me pura call side
# hi dikhta hai.
# <<< LIVE-EXAMPLE-TRACE


# ----------------------- CLI -----------------------

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    spot_arg = None
    dte_arg = None
    want_trace = False
    if "--trace" in argv:
        i = argv.index("--trace")
        del argv[i]
        want_trace = True
    if "--spot" in argv:
        i = argv.index("--spot")
        spot_arg = float(argv[i + 1])
        del argv[i:i + 2]
    if "--days-to-expiry" in argv:
        i = argv.index("--days-to-expiry")
        dte_arg = float(argv[i + 1])
        del argv[i:i + 2]

    csv_path = argv[0] if argv else pick_newest_csv("data")
    chain, meta = parse_chain_csv(csv_path)
    spot = spot_arg or derive_spot(chain, meta["spot_hint"])
    expiry = meta["expiry_from_name"]
    asof = meta["asof_date"]
    if dte_arg is not None:
        dte = dte_arg
    elif expiry and asof:
        dte = (expiry - asof).days
    else:
        raise ValueError("DTE nahi mila: filename me expiry date daalo ya --days-to-expiry do.")
    if dte <= 0:
        dte = MIN_DTE_DAYS

    r = compute_levels(chain, spot, dte)

    if want_trace:
        trace_levels(chain, r, csv_path=csv_path, dte=dte, expiry=expiry, asof=asof)
        return 0

    def f(x):
        return "none" if x is None else f"{x:,.2f}"

    print(f"chain   : {os.path.basename(csv_path)}")
    print(f"spot    : {spot:,.2f}   asof {asof}   expiry {expiry}   dte {dte:g}")
    print(f"window  : {len(r['strikes'])} strikes, {r['strikes'][0]:,.0f} - {r['strikes'][-1]:,.0f}"
          f"  (grid {ONLY_MULTIPLE_OF}, +/-{STRIKES_EACH_SIDE} x {STRIKE_STEP_CSV})")
    print()
    print(f"GF  gamma flip : {f(r['gamma_flip'])}")
    if r["gamma_flip"] is None:
        print("                  (window me koi zero crossing nahi - proxy flip dekho)")
    print(f"CW  call wall  : {f(r['call_wall'])}   net GEX {max(r['net_gex']):+.2f}")
    print(f"PW  put wall   : {f(r['put_wall'])}   net GEX {min(r['net_gex']):+.2f}")
    print(f"proxy 0-X      : {f(r['proxy_flip'])}")
    print(f"vanna band     : {f(r['vanna_flip_low'])} / {f(r['vanna_flip_high'])}")
    print(f"net GEX total  : {r['total_net_gex']:+.2f} x10^9")
    print(f"all crossings  : {[round(c, 2) for c in r['all_gamma_flips']]}")
    print(f"(highest call GEX strike {r['highest_call_gex_strike']:,.0f}, "
          f"highest put GEX strike {r['highest_put_gex_strike']:,.0f} - CW/PW se alag)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
