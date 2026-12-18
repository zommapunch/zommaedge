"""
GF / PW / CW - jo logic live pipeline me chalta hai (NSE option chain -> levels)

Ye file naya method nahi hai. Ye wahi code hai jo chalta hua pipeline use karta hai:
  - `nifty_alert_v3.py` ka `compute_levels()` - NIFTY ke 8:15 / 8:50 brief, alert kit,
    aur 4 AM / 4 PM set refresh, sab isi se aate hain.
  - Dashboard ke baaki symbols (BANKNIFTY, stocks) bhi isi function se chalte hain, bas
    window per-symbol hoti hai (neeche "Window" dekho).

Ek hi jagah, padhne layak, rakha gaya hai. Maths me kuch badla nahi gaya.

--------------------------------------------------------------------------------------
TEEN LEVELS
--------------------------------------------------------------------------------------
GF  (gamma flip)
    Total net GEX ko spot ke function ki tarah dobara compute karte hain: har strike ka
    gamma naye spot S pe nikalta hai (IV aur OI strike ke apne, fix), sab jodte hain.
    Jahan ye total zero cross karta hai, wahi gamma flip hai. Isi liye ise "true" flip
    kehte hain - ye sirf strikes ke net GEX bars ka zero nahi hai, spot badalne pe gamma
    khud badalta hai.
    Window me koi crossing na mile to GF = None (koi number assume nahi karte). Us case
    me `proxy_flip` (neeche) reference level ka kaam karta hai.

CW  (call wall)
    Jis strike pe NET GEX sabse zyada positive hai. `max(net_gex)` ka strike.

PW  (put wall)
    Jis strike pe NET GEX sabse zyada negative hai. `min(net_gex)` ka strike.

Dhyan do: CW / PW `highest_call_gex_strike` aur `highest_put_gex_strike` se ALAG hain.
Wo do sirf call side ka max aur put side ka max hain. Wall NET GEX (call minus put) se
banta hai - isliye call wall wahi strike hoti hai jahan calls puts ko sabse zyada dabate hain.

Ek catch: agar max/min net GEX window ke sabse pehle ya sabse aakhri strike pe girta hai to
wo wall window ka artifact hai, market ka level nahi. Pipeline ise `band_edge_wall` flag se
mark karti hai - us case me wall ko window ke bahar mat padho.

PROXY FLIP ("Proxy 0-X")
    Fixed spot pe banaye net GEX curve ka zero crossing (do strikes ke beech, linear
    interpolation). Ye GF ka fallback/reference hai - jab true flip window me hi na mile.
    Screener isi ko "proxy bullish / proxy bearish" bolta hai. Ye GF nahi hai, isliye
    naam alag rakha gaya hai.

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
# ============================================================================


# ----------------------- CSV parsing -----------------------

def _num(x):
    x = (x or "").replace(",", "").strip()
    try:
        return float(x)
    except ValueError:
        return 0.0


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
    """Chain + spot + DTE -> GF, CW, PW (aur baaki levels jo pipeline chhap deta hai)."""

    # T years me. Expiry day pe 0 nahi rakhte, warna gamma blow up karta hai.
    T = max(days_to_expiry, MIN_DTE_DAYS) / 365.0
    R = rate

    # --- window: atm ke aas paas, sirf grid wali strikes ---
    atm = round(spot / step) * step
    ks = [k for k in sorted(chain)
          if atm - strikes_each_side * step <= k <= atm + strikes_each_side * step
          and k % only_multiple_of == 0]
    if len(ks) < 5:
        raise ValueError(f"ATM {atm} ke aas-paas sirf {len(ks)} strikes mili, chain check karo.")

    def g(S, K, iv):
        """Black-Scholes gamma. IV % me aati hai (NSE chain me wahi hai), isliye /100."""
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

    # --- per-strike GEX: gamma x OI x S^2 x lot, /1e9 (units: x10^9 rupees per 1% move) ---
    # IV strike ke apne side se aati hai: CE ke liye c_iv, PE ke liye p_iv.
    cg = [g(spot, k, D[k]["c_iv"]) * D[k]["c_oi"] * spot ** 2 * lot / 1e9 for k in ks]
    pg = [g(spot, k, D[k]["p_iv"]) * D[k]["p_oi"] * spot ** 2 * lot / 1e9 for k in ks]
    ng = [a - b for a, b in zip(cg, pg)]           # net GEX per strike

    # --- total net GEX agar spot S hota (gamma dobara compute, IV/OI fix) ---
    def tot(S):
        return sum((g(S, k, D[k]["c_iv"]) * D[k]["c_oi"]
                    - g(S, k, D[k]["p_iv"]) * D[k]["p_oi"]) * S * S * lot / 1e9 for k in ks)

    def cross(f, lo, hi, N=300):
        """[lo, hi] pe 300 points pe function ki value, jahan sign badle wahan linear
        interpolation se exact crossing. Ek se zyada crossing ho sakti hain."""
        xs = [lo + i * (hi - lo) / (N - 1) for i in range(N)]
        ys = [f(x) for x in xs]
        out = []
        for i in range(N - 1):
            a, b = ys[i], ys[i + 1]
            if a * b < 0:
                out.append(xs[i] + (0 - a) * (xs[i + 1] - xs[i]) / (b - a))
        return out

    # ---- GF (gamma flip) ----
    cr = cross(tot, ks[0], ks[-1])
    # Kai crossing ho to spot ke sabse kareeb wali. Koi na mile to None (assume nahi).
    true_gamma_flip = min(cr, key=lambda f: abs(f - spot)) if cr else None

    # ---- proxy flip (net GEX curve ka zero crossing, spot fixed) ----
    pc = []
    for i in range(len(ks) - 1):
        a, b = ng[i], ng[i + 1]
        if a * b < 0:
            pc.append(ks[i] + (0 - a) * (ks[i + 1] - ks[i]) / (b - a))
    proxy_flip = min(pc, key=lambda f: abs(f - spot)) if pc else None

    # ---- CW / PW: net GEX ke extremes ----
    i_cn = max(range(len(ng)), key=lambda i: ng[i])   # sabse zyada positive net GEX -> CW
    i_pn = min(range(len(ng)), key=lambda i: ng[i])   # sabse zyada negative net GEX -> PW
    i_cg = max(range(len(cg)), key=lambda i: cg[i])   # sirf call side ka max (CW se alag)
    i_pg = max(range(len(pg)), key=lambda i: pg[i])   # sirf put side ka max (PW se alag)

    # ---- vanna flip band (GF/CW/PW nahi; pipeline ise sath me chhapta hai) ----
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
    }


# ----------------------- CLI -----------------------

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    spot_arg = None
    dte_arg = None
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
