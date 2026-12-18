# zommaedge

## GF / PW / CW logic

`gex_levels.py` me wahi logic hai jo live pipeline chalati hai: gamma flip (GF), put wall (PW),
call wall (CW), NSE option chain se.

- **GF** = total net GEX ka zero crossing, spot badalne pe gamma dobara compute karke (IV aur OI
  strike ke apne, fix). Window me koi crossing na mile to `none` - koi number assume nahi hota.
  Us case me proxy 0-X (fixed spot pe net GEX curve ka zero crossing) reference level hai.
- **CW** = jis strike pe net GEX sabse zyada positive hai. **PW** = jis strike pe sabse zyada
  negative. (Ye `highest_call_gex_strike` / `highest_put_gex_strike` se alag hain.)
- Ye `nifty_alert_v3.py` ke `compute_levels()` ka wahi code hai - 8:15 / 8:50 brief, alert kit,
  aur 4 AM / 4 PM set refresh isi se aate hain. Window aur no-crossing rule file ke top pe
  likhe hain, saath me ek note jahan do paths alag behave karte hain.

Run it on any NSE option-chain CSV:

    python3 gex_levels.py option-chain-ED-NIFTY-22-Dec-2026.csv
