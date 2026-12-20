from digger.normalize import fold, norm_key, parse_remixers, strip_version, version_rank


def test_versions_share_key():
    assert norm_key(["Shouse"], "Won't Forget You - Edit") == norm_key(["Shouse"], "Won't Forget You - Extended Mix")
    assert norm_key(["deadmau5"], "Science (feat. Stevie Appleton) - Radio Edit") == norm_key(["deadmau5"], "Science")
    assert norm_key(["Tinlicker"], "Children - Edit Mix") == norm_key(["Tinlicker"], "Children (Original Mix)")
    assert norm_key(["Bad Boys Blue"], "A World Without You (Michelle) - '98") == norm_key(["Bad Boys Blue"], "A World Without You (Michelle)")


def test_named_remix_is_distinct():
    assert norm_key(["Dom Dolla"], "girl$ - Layton Giordani Remix") != norm_key(["Dom Dolla"], "girl$")
    assert norm_key(["Ferry Corsten"], "Attraction - Ferry's Mix") != norm_key(["Ferry Corsten"], "Attraction")


def test_polish_diacritics_folded():
    assert norm_key(["Kaśka Sochacka"], "Szum") == "kaska sochacka|szum"
    assert fold("Zabiorę Cię Tam") == "zabiore cie tam"
    assert fold("Łódź") == "lodz"
    assert fold("Kölsch") == "kolsch"


def test_strip_version_keeps_title():
    assert strip_version("Waste My Time - Extended Mix") == "Waste My Time"
    assert strip_version("Beg You") == "Beg You"


def test_version_rank_order():
    assert version_rank("X - Extended Mix") < version_rank("X - Original Mix") < version_rank("X") < version_rank("X - Radio Edit")
    assert version_rank("X - Edit") == version_rank("X - Radio Edit")


def test_parse_remixers():
    assert parse_remixers("girl$ - Layton Giordani Remix") == ["Layton Giordani"]
    assert parse_remixers("Now We Are Free (B Jones Remix)") == ["B Jones"]
    assert parse_remixers("Reborn") == []
    assert parse_remixers("Waste My Time - Extended Mix") == []
