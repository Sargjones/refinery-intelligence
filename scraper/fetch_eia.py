"""
Weekly refinery data pull for fuel.criticalto.ca.

Reads the U.S. Energy Information Administration's weekly series through the
EIA API v2 and writes data/eia_weekly.json, which the Live Data panel reads.

Needs a free EIA API key (https://www.eia.gov/opendata/register.php) stored as
the repository secret EIA_API_KEY. Runs from .github/workflows/weekly-eia.yml.
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.eia.gov/v2/seriesid/{sid}"
OUT = Path(__file__).resolve().parent.parent / "data" / "eia_weekly.json"

# id, label, unit, group, what a rise means for readers ("up_is_bad" drives colour only)
SERIES = [
    ("PET.WPULEUS3.W",            "U.S. refinery utilization",              "%",          "Refining",  False),
    ("PET.W_NA_YUP_R50_PER.W",    "West Coast (PADD 5) refinery utilization", "%",        "Refining",  False),
    ("PET.WGIRIUS2.W",            "U.S. gross inputs to refineries",         "kb/d",       "Refining",  False),
    ("PET.WCESTUS1.W",            "U.S. crude oil stocks (excl. SPR)",       "million bbl", "Stocks",   False),
    ("PET.WGTSTUS1.W",            "U.S. gasoline stocks",                    "million bbl", "Stocks",   False),
    ("PET.WDISTUS1.W",            "U.S. distillate (diesel) stocks",         "million bbl", "Stocks",   False),
    ("PET.WKJSTUS1.W",            "U.S. jet fuel stocks",                    "million bbl", "Stocks",   False),
    ("PET.EMM_EPMR_PTE_NUS_DPG.W","U.S. regular gasoline, retail",           "US$/gal",    "Prices",    True),
    ("PET.EMD_EPD2D_PTE_NUS_DPG.W","U.S. diesel, retail",                    "US$/gal",    "Prices",    True),
]
# EIA reports stocks in thousand barrels; show millions
TO_MILLIONS = {"PET.WCESTUS1.W", "PET.WGTSTUS1.W", "PET.WDISTUS1.W", "PET.WKJSTUS1.W"}


def fetch(sid: str, key: str) -> list:
    url = API.format(sid=sid) + "?" + urllib.parse.urlencode({"api_key": key})
    req = urllib.request.Request(url, headers={"User-Agent": "fuel-criticalto/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    rows = (body.get("response") or {}).get("data") or []
    rows = [r for r in rows if r.get("value") not in (None, "")]
    rows.sort(key=lambda r: r["period"], reverse=True)
    return rows


def main() -> int:
    key = os.environ.get("EIA_API_KEY", "").strip()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = {"generated_utc": now, "source": "U.S. Energy Information Administration, Weekly Petroleum Status Report",
           "source_url": "https://www.eia.gov/petroleum/supply/weekly/", "series": []}

    if not key:
        out["status"] = "missing_api_key"
        print("EIA_API_KEY is not set; writing an empty file so the page says so.")
    else:
        ok = 0
        for sid, label, unit, group, up_is_bad in SERIES:
            item = {"id": sid, "label": label, "unit": unit, "group": group, "up_is_bad": up_is_bad}
            try:
                rows = fetch(sid, key)
                if len(rows) < 2:
                    raise ValueError("fewer than two readings returned")
                scale = 1 / 1000 if sid in TO_MILLIONS else 1
                cur, prev = float(rows[0]["value"]) * scale, float(rows[1]["value"]) * scale
                yr = float(rows[52]["value"]) * scale if len(rows) > 52 else None  # 52 weeks earlier
                item.update(period=rows[0]["period"], value=round(cur, 3), previous=round(prev, 3),
                            change=round(cur - prev, 3), year_ago=None if yr is None else round(yr, 3),
                            history=[{"period": r["period"], "value": round(float(r["value"]) * scale, 3)}
                                     for r in rows[:26]][::-1],
                            status="ok")
                ok += 1
                print(f"  ok   {label}: {item['value']} {unit} ({item['period']})")
            except Exception as e:  # keep going; one bad series shouldn't blank the panel
                item["status"] = f"error: {str(e)[:100]}"
                print(f"  FAIL {label}: {e}")
            out["series"].append(item)
        out["status"] = "ok" if ok == len(SERIES) else ("partial" if ok else "error")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2))
    print(f"Wrote {OUT} ({out['status']})")
    # Fail the run (so GitHub emails you) only if nothing at all came back
    return 1 if out["status"] in ("error", "missing_api_key") else 0


if __name__ == "__main__":
    sys.exit(main())
