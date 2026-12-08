"""Turn the team's drug timeline into what a patient card shows.

Input: the merged file's `drug_timeline`, one record per drug:
    "doxorubicin [Chemotherapy] d75~d117 (Complete Response)" | "paclitaxel [Chemotherapy] 날짜 없음"
Days count from diagnosis. Drug names are already generic names (team dictionary).

Output per patient:
    adj_chemo / adj_hormone / adj_her2 / adj_other   started within ADJ_DAYS of diagnosis (pilot: 1 year),
                                                     or with no date (counted as first-line care)
    radiation                                        any radiation record
    adjuvant                                         readable regimen, drugs that start together joined
                                                     by " + ", later starts after " → "
    later                                            drugs started after a recurrence (PFI event)
"""
import re

import pandas as pd

ADJ_DAYS = 365
REC = re.compile(r"^(?P<drug>.+?) \[(?P<type>.*?)\](?= |$)\s*(?:d(?P<s>-?\d+)~(?:d(?P<e>-?\d+))?)?")
GROUP = {"Chemotherapy": "chemo", "Hormone Therapy": "hormone", "HER2-targeted Therapy": "her2"}
SKIP = {"unknown", "[not available]", ""}


def parse(timeline) -> list[dict]:
    if not isinstance(timeline, str) or not timeline.strip():
        return []
    out = []
    for raw in timeline.split("|"):
        m = REC.match(raw.strip())
        if not m or m["drug"].strip().lower() in SKIP:
            continue
        out.append({"drug": m["drug"].strip(), "group": GROUP.get(m["type"], "other"),
                    "start": int(m["s"]) if m["s"] else None, "end": int(m["e"]) if m["e"] else None})
    return out


def regimen(recs: list[dict]) -> str:
    """'cyclophosphamide + doxorubicin → paclitaxel'; undated drugs at the end in brackets."""
    dated = sorted((r for r in recs if r["start"] is not None), key=lambda r: (r["start"], r["drug"]))
    steps, last = [], None
    for r in dated:
        if last is None or r["start"] - last > 7:  # drugs starting within a week count as one step
            steps.append([])
        if r["drug"] not in steps[-1]:
            steps[-1].append(r["drug"])
        last = r["start"]
    text = " → ".join(" + ".join(s) for s in steps)
    undated = sorted({r["drug"] for r in recs if r["start"] is None})
    if undated:
        text = (text + " " if text else "") + f"(날짜 없음: {', '.join(undated)})"
    return text


def summarise(timeline, rad_n, event: int, pfi_days) -> dict:
    recs = parse(timeline)
    rec_day = float(pfi_days) if event == 1 and pd.notna(pfi_days) else None
    adj = [r for r in recs if r["start"] is None or (r["start"] <= ADJ_DAYS and (rec_day is None or r["start"] < rec_day))]
    later = [r for r in recs if r["start"] is not None and rec_day is not None and r["start"] >= rec_day]
    out = {f"adj_{g}": int(any(r["group"] == g for r in adj)) for g in ("chemo", "hormone", "her2", "other")}
    out["radiation"] = int(pd.notna(rad_n) and str(rad_n).strip() not in ("", "0"))
    out["adjuvant"] = regimen(adj)
    out["later"] = regimen(later)
    return out
