import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from bayyina.models import Claim
from bayyina.normalize import parse_number, parse_period, unit_of
from bayyina.extract import extract_from_lines
from bayyina.compiler import compile_claim, audit_claim, mirror, anomaly_scan
from bayyina.ledger import Ledger
from bayyina.collect import run_cycle
from bayyina.seed import load_seed

ROOT = os.path.join(os.path.dirname(__file__), "..")

def claim(**kw):
    base = dict(label="trucks", value=100.0, unit="trucks",
                period_start="2026-01-01", period_end="2026-01-31",
                publisher="P", source_url="https://example.org",
                definition="trucks crossing")
    base.update(kw); return audit_claim(Claim(**base))

class TestNormalize(unittest.TestCase):
    def test_at_least_arabic(self):
        self.assertEqual(parse_number("أكثر من ١٢ ألف"), (12000.0, "at_least"))
    def test_approx_million(self):
        self.assertEqual(parse_number("نحو 3.2 مليون"), (3200000.0, "approx"))
    def test_lira_unit_not_count(self):
        self.assertEqual(unit_of("16,825 ليرة"), "SYP")
        self.assertEqual(unit_of("ليرة جديدة"), "SYP_new")
        self.assertEqual(unit_of("ليرة قديمة"), "SYP_old")
    def test_day_period(self):
        self.assertEqual(parse_period("25 كانون الأول 2026"), ("2026-12-25", "2026-12-25"))
    def test_month_range(self):
        self.assertEqual(parse_period("كانون الثاني–تشرين الأول 2026"),
                         ("2026-01-01", "2026-10-31"))
    def test_quarter(self):
        self.assertEqual(parse_period("الربع الثالث من عام 2026"),
                         ("2026-07-01", "2026-09-30"))

class TestExtract(unittest.TestCase):
    def test_full_record_from_document(self):
        lines = ["المركز السوري لبحوث السياسات", "العدد (8) آب 2026",
                 "تجاوزت الشاحنات 79 ألف طن في آب 2026"]
        cs = extract_from_lines(lines, "https://example.org/doc.pdf")
        self.assertEqual(len(cs), 1)
        c = cs[0]
        self.assertEqual((c.value, c.unit, c.qualifier), (79000.0, "tonnes", "at_least"))
        self.assertIn("SCPR", c.publisher)
        self.assertEqual(c.period_start, "2026-08-01")
        self.assertIn("value", c.field_provenance)
        self.assertEqual(c.status, "review")  # bound never straight to brief

class TestCompiler(unittest.TestCase):
    def test_growth_period_mismatch_rejected(self):
        a = claim(period_start="2025-01-01", period_end="2025-12-31")
        b = claim(period_start="2026-01-01", period_end="2026-10-31", value=110.0)
        out = compile_claim([a, b], {"op": "growth", "ids": [a.fingerprint, b.fingerprint]})
        self.assertEqual(out["verdict"], "reject")
        self.assertIn("E_PERIOD_LENGTH_MISMATCH", [d["code"] for d in out["diagnostics"]])
    def test_qualifier_arithmetic_rejected(self):
        a = claim(qualifier="at_least"); b = claim(value=120.0, period_start="2026-02-01", period_end="2026-02-28")
        out = compile_claim([a, b], {"op": "growth", "ids": [a.fingerprint, b.fingerprint]})
        self.assertEqual(out["verdict"], "reject")
    def test_unknown_evidence_rejected(self):
        out = compile_claim([], {"op": "quote", "ids": ["deadbeef"]})
        self.assertEqual(out["verdict"], "reject")
    def test_mirror_unequal_periods(self):
        a = claim(value=50272, period_start="2026-01-01", period_end="2026-05-31")
        b = claim(value=383591, period_start="2025-01-01", period_end="2025-12-31")
        self.assertFalse(mirror(a, b)["allowed"])
    def test_carryover_anomaly(self):
        a = claim(label="food", value=16825, unit="SYP_new")
        b = claim(label="food", value=16825, unit="SYP_new",
                  period_start="2026-02-01", period_end="2026-02-28")
        kinds = [x["kind"] for x in anomaly_scan([a, b])]
        self.assertIn("carry_forward_suspect", kinds)

class TestLedgerCollect(unittest.TestCase):
    def test_failure_is_gap_not_zero(self):
        led = Ledger(":memory:")
        def boom(): raise ConnectionError("down")
        res = run_cycle(led, sources=("worldbank",), fetchers={"worldbank": boom})
        self.assertFalse(res["worldbank"]["ok"])
        self.assertEqual(led.counts()["gaps"], 1)
        self.assertEqual(led.counts()["claims"], 0)
    def test_idempotent_and_review_recorded(self):
        led = Ledger(":memory:"); c = claim(confidence="unaudited")
        self.assertTrue(led.upsert(c)); self.assertFalse(led.upsert(c))
        led.record_review(c.fingerprint, "accept_with_warning", "tester", "checked source")
        self.assertEqual(led.counts()["reviews"], 1)
        with self.assertRaises(ValueError):
            led.record_review(c.fingerprint, "accept", "", "")

class TestSeedClone(unittest.TestCase):
    def test_seed_loads_inside_repo(self):
        claims = load_seed(os.path.join(ROOT, "data", "seed"))
        self.assertGreater(len(claims), 100)
        self.assertTrue(all(c.source_url.startswith("http") or c.status == "rejected"
                            for c in claims))

if __name__ == "__main__":
    unittest.main()

class TestPedantFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.claims = load_seed(os.path.join(ROOT, "data", "seed"))

    def test_nasib_counted_once(self):
        nasib = [c for c in self.claims if c.value == 50272.0]
        self.assertEqual(len(nasib), 1)
        self.assertIn("also_published_as", nasib[0].field_provenance)

    def test_banias_no_signal_is_gap_not_zero(self):
        banias = [c for c in self.claims if c.scope == "بانياس"]
        self.assertTrue(all(c.value > 0 for c in banias))
        self.assertEqual({c.period_start[:4] for c in banias},
                         {"2024", "2025", "2026"})

    def test_ports_2026_partial_to_date_max(self):
        p26 = [c for c in self.claims if c.label == "ais_visible_portcalls"
               and c.period_start == "2026-01-01"]
        self.assertTrue(p26)
        self.assertTrue(all(c.period_end == "2026-12-18" for c in p26))
        self.assertTrue(all("partial_period" in c.flags for c in p26))

    def test_jmmi_separate_basket_no_fake_denominator(self):
        jmmi = [c for c in self.claims if c.publisher == "JMMI"]
        self.assertTrue(jmmi)
        for c in jmmi:
            self.assertEqual(c.status, "review")
            self.assertIn("separate_basket_not_comparable", c.flags)
            self.assertIn("no denominator", c.definition)
            self.assertIn("household 6", c.definition)

    def test_usdt_p2p_link_and_snapshot_label(self):
        usdt = [c for c in self.claims if "usdt" in c.label]
        self.assertTrue(usdt)
        for c in usdt:
            self.assertIn("p2p.binance.com", c.source_url)
            self.assertIn("not a permalink", c.definition)

    def test_summary_counts_gaps_only_and_merges(self):
        led = Ledger(":memory:")
        def boom(): raise ConnectionError("down")
        run_cycle(led, sources=("worldbank",), fetchers={"worldbank": boom})
        s1 = led.summary()
        self.assertEqual(s1["counts"]["gaps"], 1)
        self.assertEqual(s1["counts"]["cycles_failed"], 1)
        self.assertNotIn("claims", s1)
        s2 = led.summary(previous=s1)  # rerun must not double-count
        self.assertEqual(s2["counts"], s1["counts"])

    def test_compound_and_cumulative_never_usable(self):
        lines = ["المركز السوري لبحوث السياسات", "العدد (8) آب 2026",
                 "استلام مليونني و 700ألف طن من القمح حتى تاريخه",
                 "أعلنت المؤسسة استلام 2.7مليون طن"]
        cs = extract_from_lines(lines, "https://example.org/x.pdf")
        self.assertTrue(cs)
        self.assertTrue(all(c.status == "review" for c in cs))
        self.assertTrue(all(not c.raw_excerpt for c in cs))
