import hashlib, os, random
from collections import Counter
from inky import hunt_data as hd

def test_catalog_180_emoji_ev():
    assert len(hd.SPECIES) == 180
    assert len({s["label"] for s in hd.SPECIES.values()}) == 180
    assert Counter(s["zone"] for s in hd.SPECIES.values()) == {
        z: 30 for z in hd.ZONE_ORDER}
    hashes = set()
    for sp in hd.SPECIES.values():
        path = os.path.join("inky/assets/emoji", sp["emoji"] + ".png")
        assert os.path.getsize(path) > 500
        hashes.add(hashlib.md5(open(path, "rb").read()).hexdigest())
    assert len(hashes) == 180
    evs = [hd.expected_value(z) for z in hd.ZONE_ORDER]
    assert 300 < evs[0] < 600 and evs[-1] < 1400

def test_beginner_guaranteed_pending_pity():
    user = {"_id": "1", "gold": 0}
    result, error = hd.hunt_once(user, 1000, "track", random.Random(2))
    assert error is None and result["ok"] and result["beginner"]
    data = hd.state_of(user)
    assert data["pending"]["kind"] == result["kind"]
    # Pending chặn lượt mới, không trả đôi
    result2, error = hd.hunt_once(user, 2000, "trap", random.Random(2))
    assert result2 is None and error
    data["pending"] = None
    data["pity"] = hd.PITY_RARE
    data["xp"] = 9000; data["caught"] = 500; data["zone"] = "rung_than"
    data["baits"]["la_thom"] = 5
    result, error = hd.hunt_once(user, 3000, "trap", random.Random(1))
    assert error is None
    if result["ok"]:
        assert hd.RARITY_INDEX[hd.SPECIES[result["kind"]]["rarity"]] >= 2


def test_album_custom_ids_unique_single_page_search():
    from types import SimpleNamespace
    from inky.cogs_hunt import Hunt
    from inky.store import MemoryStore
    store = MemoryStore()
    bot = SimpleNamespace(store=store, get_cog=lambda n: None)
    cog = Hunt(bot)
    member = SimpleNamespace(id=7, mention="<@7>")
    def ids(view):
        out = []
        def walk(x):
            if isinstance(x, dict):
                if x.get("custom_id"):
                    out.append(x["custom_id"])
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(view.to_components())
        return out
    for rarity, query in [("all", "kangaroo"), ("all", "ca"),
                          ("all", "zzzz"), ("than_thoai", ""),
                          ("thuong", "")]:
        got = ids(cog.album_view(member, rarity=rarity, query=query))
        assert len(got) == len(set(got)), (rarity, query, got)
    got = ids(cog.album_view(member, query="ca"))
    assert "inky_hunt:7:albumprev:all-0-ca" in got
    assert "inky_hunt:7:albumnext:all-1-ca" in got
