from retrieval.treatment import parse, summarise

AC_T = ("cyclophosphamide [Chemotherapy] d75~d117 | doxorubicin [Chemotherapy] d75~d117 | "
        "paclitaxel [Chemotherapy] d131~d173")


def test_parse_formats():
    recs = parse("unknown [[Not Available]] d43~d117 (Complete Response) | "
                 "docetaxel [Chemotherapy] d1451~d1518 (Complete Response) | "
                 "paclitaxel [Chemotherapy] 날짜 없음 | tamoxifen [Hormone Therapy] d200~")
    assert [r["drug"] for r in recs] == ["docetaxel", "paclitaxel", "tamoxifen"]
    assert recs[0]["start"] == 1451 and recs[1]["start"] is None and recs[2]["end"] is None


def test_regimen_groups_same_start():
    s = summarise(AC_T, None, 0, 2000)
    assert s["adjuvant"] == "cyclophosphamide + doxorubicin → paclitaxel"
    assert s["adj_chemo"] == 1 and s["adj_hormone"] == 0 and s["later"] == ""


def test_after_recurrence_is_later_not_adjuvant():
    s = summarise(AC_T + " | capecitabine [Chemotherapy] d900~d1000", 1, 1, 850)
    assert "capecitabine" not in s["adjuvant"] and s["later"] == "capecitabine"
    assert s["radiation"] == 1


def test_hormone_and_her2_flags():
    s = summarise("trastuzumab [HER2-targeted Therapy] d60~d400 | anastrozole [Hormone Therapy] d200~d1800",
                  None, 0, 3000)
    assert s["adj_her2"] == 1 and s["adj_hormone"] == 1 and s["adj_chemo"] == 0
