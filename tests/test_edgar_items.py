from catalyst_radar.ingest.edgar import ITEM_EVENT_MAP, map_items


def test_maps_a_material_agreement():
    assert map_items("1.01") == "mna"


def test_maps_results():
    assert map_items("2.02") == "earnings"


def test_maps_a_management_change():
    assert map_items("5.02") == "management"


def test_maps_a_listing_problem():
    assert map_items("3.01") == "regulatory"


def test_multiple_items_pick_the_most_specific():
    # 9.01 is an exhibit container, not an event — it must not win.
    assert map_items("2.02,9.01") == "earnings"
    assert map_items("9.01,1.01") == "mna"


def test_exhibits_alone_still_classifies_as_other():
    assert map_items("9.01") == "other"


def test_empty_items_returns_none():
    assert map_items("") is None
    assert map_items(None) is None
    assert map_items(",,") is None


def test_unknown_code_falls_back_to_other():
    assert map_items("7.99") == "other"


def test_every_mapped_code_has_a_known_event_type():
    assert set(ITEM_EVENT_MAP.values()) <= {
        "mna", "earnings", "regulatory", "management", "other"
    }
