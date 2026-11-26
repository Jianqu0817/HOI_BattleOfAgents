from copy import deepcopy
from unittest import TestCase

import own_railway_topology as topology

COUNTRY, RAW, DATE = "ITA", 60793816, "1939.12.7.17"


def raw():
    return {
        "ok": True, "schema": topology.SCHEMA, "source": topology.SOURCE, "scope": topology.SCOPE,
        "country": COUNTRY, "date_raw": RAW, "paused": True, "played": True, "province_count": 3,
        "provinces": [
            {"province_id": 11, "geometry_count": 3, "owned_neighbor_slots": [[1, 12]], "built_edges": [[12, 2]]},
            {"province_id": 12, "geometry_count": 2, "owned_neighbor_slots": [[0, 11]], "built_edges": [[11, 2]]},
            {"province_id": 13, "geometry_count": 0, "owned_neighbor_slots": [], "built_edges": []},
        ],
    }


def save():
    return {
        "date": DATE, "player": "GER",
        "rail_way": {"rail_way": {
            "11": {"rail_way": {"__items__": [4, 2, 5]}},
            "12": {"rail_way": {"__items__": [2, 4]}},
            "99": {"rail_way": {"__items__": [4]}},
        }},
        "provinces": {},
    }


def world():
    return {
        "date_raw": RAW, "source": {"kind": "native_read_only_memory"},
        "provinces": {str(p): {"controller": COUNTRY} for p in (11, 12, 13)} | {"99": {"controller": "GER"}},
    }


class OwnRailwayTopologyTests(TestCase):
    def project(self, parsed=None, graph=None, authority=None):
        return topology.project(save() if parsed is None else parsed, raw() if graph is None else graph,
                                COUNTRY, RAW, native_world=world() if authority is None else authority)

    def test_own_edges_are_deduplicated_without_crossing_boundary_or_guessing_capacity(self):
        result = self.project()
        self.assertEqual([(r["id"], r["built_level"]) for r in result], [("11:12", 2)])
        self.assertEqual(result[0]["country"], COUNTRY)
        self.assertEqual(result[0]["date_raw"], RAW)
        self.assertEqual([result[0][key] for key in ("capacity", "flow", "utilization")], [None, None, None])

    def test_native_must_cover_all_own_provinces_and_agree_both_ways(self):
        missing = raw()
        missing["province_count"] = 2
        missing["provinces"].pop()
        with self.assertRaisesRegex(ValueError, "exactly"):
            self.project(graph=missing)
        asymmetric = raw()
        asymmetric["provinces"][1]["built_edges"][0][1] = 3
        with self.assertRaisesRegex(ValueError, "both directions"):
            self.project(graph=asymmetric)
        foreign = raw()
        foreign["provinces"][0]["owned_neighbor_slots"].append([2, 99])
        with self.assertRaisesRegex(ValueError, "non-owned endpoint"):
            self.project(graph=foreign)

    def test_save_must_independently_match_the_full_own_vector(self):
        for alteration in ("wrong level", "removed native edge from save", "wrong slot count"):
            parsed = deepcopy(save())
            edges = parsed["rail_way"]["rail_way"]
            if alteration == "wrong level":
                edges["12"]["rail_way"]["__items__"][0] = 3
            elif alteration == "removed native edge from save":
                del edges["12"]
            else:
                edges["12"]["rail_way"]["__items__"].append(0)
            with self.subTest(alteration=alteration), self.assertRaisesRegex(ValueError, "railway (level|levels)"):
                self.project(parsed=parsed)
        graph = raw()
        for node in graph["provinces"]:
            node["built_edges"] = []
        with self.assertRaisesRegex(ValueError, "railway levels disagree"):
            self.project(graph=graph)

    def test_controller_date_and_pause_bind_the_stock_receipt(self):
        with self.assertRaisesRegex(ValueError, "matching normal save"):
            self.project(parsed=dict(save(), date="1939.12.7.18"))
        with self.assertRaisesRegex(ValueError, "matching normal save"):
            self.project(authority=dict(world(), date_raw=RAW - 1))
        for update in ({"played": False}, {"paused": False}, {"country": "GER"}):
            with self.assertRaisesRegex(ValueError, "frozen own country"):
                self.project(graph=dict(raw(), **update))
