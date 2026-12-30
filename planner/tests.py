import math
from unittest.mock import patch, Mock
from django.test import SimpleTestCase
from django.core.cache import cache
from .optimizer import optimize, Stop, UnreachableRoute
from .geo import resolve, sampled_route
from .stations import catalog, route_candidates
from .routing import route

class OptimizerTests(SimpleTestCase):
    def test_short_trip(self):
        p = optimize(100, 3, [])
        self.assertEqual(len(p), 1)
        self.assertAlmostEqual(p[0].cost, 30)
    def test_cheaper_station(self):
        p = optimize(600, 4, [Stop(200, 2), Stop(400, 5)])
        self.assertEqual([x.stop.mile for x in p], [0, 200])
        self.assertAlmostEqual(sum(x.cost for x in p), 160)
    def test_no_cheaper_station_fill(self):
        p = optimize(700, 2, [Stop(400, 4), Stop(450, 3)])
        self.assertEqual([x.stop.mile for x in p], [0, 450])
        self.assertAlmostEqual(sum(x.gallons for x in p), 70)
        self.assertAlmostEqual(sum(x.cost for x in p), 160)
    def test_exact_range_and_zero(self):
        self.assertEqual(optimize(0, 3, []), [])
        self.assertAlmostEqual(optimize(500, 3, [])[0].gallons, 50)
    def test_unreachable(self):
        with self.assertRaises(UnreachableRoute):
            optimize(1000, 3, [Stop(400, 4)])
    def test_greedy_agrees_with_independent_discrete_dynamic_program(self):
        import random
        rng = random.Random(72)
        for _ in range(20):
            # With integer gallon gaps, an independent integer-fuel DP
            # gives the exact optimum for these fixtures.
            positions = [0, 100, 250, 400, 550, 700, 900]
            prices = [rng.randint(2, 5) for _ in positions[:-1]]
            greedy = optimize(positions[-1], prices[0],
                              [Stop(m, p) for m,p in zip(positions[1:-1],prices[1:])])
            frontier = {0: 0.0}
            for i, price in enumerate(prices):
                gap = (positions[i+1]-positions[i])//10
                nxt = {}
                for fuel, cost in frontier.items():
                    for departure in range(max(fuel, gap),51):
                        remaining=departure-gap
                        value=cost+(departure-fuel)*price
                        nxt[remaining]=min(nxt.get(remaining,float("inf")),value)
                frontier=nxt
            self.assertAlmostEqual(sum(p.cost for p in greedy), min(frontier.values()))
    def test_fuel_accounting(self):
        p = optimize(1032.5, 3.2, [Stop(211, 3.3), Stop(452, 2.9), Stop(701, 3.4), Stop(892, 3.1)])
        self.assertAlmostEqual(sum(x.gallons for x in p), 103.25)
        for x,y in zip(p,p[1:]):
            self.assertLessEqual(y.stop.mile-x.stop.mile, x.departure_gallons*10+1e-6)
        self.assertLessEqual(1032.5-p[-1].stop.mile,p[-1].departure_gallons*10+1e-6)

class GeoTests(SimpleTestCase):
    def test_known_and_ambiguous(self):
        self.assertEqual(resolve("Atlanta, Georgia, USA").state,"GA")
        with self.assertRaises(ValueError): resolve("London, UK")
        with self.assertRaises(ValueError): resolve("Springfield")
    def test_sample_lengths(self):
        samples,miles=sampled_route([[-84.39,33.75],[-85,34],[-85,34]], 45)
        self.assertAlmostEqual(miles[-1],45)
        self.assertEqual(len(samples),len(miles))
    def test_catalog(self):
        stations,_,stats=catalog()
        self.assertGreater(len(stations),4000)
        self.assertEqual(len({s.id for s in stations}),len(stations))
        self.assertEqual(stats["rows"],8151)
    def test_route_candidates_sorted(self):
        result=route_candidates([[-84.39,33.75],[-86.78,36.16]], 250)
        self.assertEqual([c.mile for c in result],sorted({c.mile for c in result}))
        self.assertTrue(all(c.offset_miles<=10 for c in result))

class APITests(SimpleTestCase):
    def setUp(self):
        cache.clear()
    def fake_response(self):
        response=Mock()
        response.json.return_value={"code":"Ok","routes":[{"distance":160934.4,"duration":6000,"geometry":{"type":"LineString","coordinates":[[-84.39,33.75],[-85.2,34.8]]}}]}
        return response
    @patch("planner.routing.requests.get")
    def test_endpoint_and_cache(self, get):
        get.return_value=self.fake_response()
        for calls in [1,0]:
            r=self.client.get("/api/route/",{"start":"Atlanta, GA","finish":"Chattanooga, TN"})
            self.assertEqual(r.status_code,200,r.content)
            data=r.json()
            self.assertAlmostEqual(data["distance_miles"],100)
            self.assertAlmostEqual(data["fuel"]["estimated_total_gallons"],10)
            self.assertEqual(data["metadata"]["routing_api_calls"],calls)
            self.assertEqual(data["map"]["type"],"FeatureCollection")
        self.assertEqual(get.call_count,1)
    @patch("planner.routing.requests.get")
    def test_validation(self,get):
        response=self.client.get("/api/route/",{"start":"Paris, France","finish":"Atlanta, GA"})
        self.assertEqual(response.status_code,400)
        get.assert_not_called()
    @patch("planner.routing.requests.get")
    def test_routing_failure(self,get):
        import requests
        get.side_effect=requests.Timeout()
        response=self.client.get("/api/route/",{"start":"Atlanta, GA","finish":"Chicago, IL"})
        self.assertEqual(response.status_code,502)
    def test_same_location(self):
        data=self.client.get("/api/route/",{"start":"Atlanta, GA","finish":"Atlanta, GA"}).json()
        self.assertEqual(data["fuel"]["estimated_total_cost_usd"],0)
        self.assertEqual(data["metadata"]["routing_api_calls"],0)
    def test_home(self):
        self.assertEqual(self.client.get("/").status_code,200)

    @patch("planner.routing.requests.get")
    def test_street_addresses(self, get):
        # Both adapters use requests; dispatch based on the URL.
        def response(url, **kwargs):
            if "onelineaddress" in url:
                m=Mock()
                m.json.return_value={"result":{"addressMatches":[{"matchedAddress":"100 MAIN ST, ATLANTA, GA","coordinates":{"x":-84.39,"y":33.75},"addressComponents":{"state":"GA"}}]}}
                return m
            return self.fake_response()
        get.side_effect=response
        r=self.client.get("/api/route/",{"start":"100 Main St, Atlanta, GA","finish":"Chattanooga, TN"})
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(r.json()["metadata"]["external_api_calls"],2)
