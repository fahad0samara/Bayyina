import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from bayyina import mcp_server as mcp

EXPECTED = {"collect_live", "search_claims", "get_claim", "compile_claim",
            "mirror_check", "anomaly_scan", "extract_text", "review_queue",
            "decide_review", "ledger_counts"}
NO_ARG = {"collect_live", "anomaly_scan", "review_queue", "ledger_counts"}
LEAKS = ("<lambda>", "positional argument", "Traceback", "mcp_server", "unexpected keyword")

def call(name, args=None, **extra):
    params = {"name": name}
    if args is not None: params["arguments"] = args
    params.update(extra)
    return mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})

def result(resp):
    return json.loads(resp["result"]["content"][0]["text"])

class TestSchemas(unittest.TestCase):
    def test_ten_tools_with_real_schemas(self):
        resp = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = resp["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, EXPECTED)
        self.assertEqual(len(tools), 10)
        for t in tools:
            s = t["inputSchema"]
            self.assertEqual(s["type"], "object", t["name"])
            self.assertIs(s["additionalProperties"], False, t["name"])
            self.assertIsInstance(s["required"], list, t["name"])
            self.assertLessEqual(set(s["required"]), set(s["properties"]), t["name"])
            for prop, spec in s["properties"].items():
                self.assertIn("type", spec, f"{t['name']}.{prop}")
            if t["name"] in NO_ARG:
                self.assertEqual(s["properties"], {}, t["name"])
                self.assertEqual(s["required"], [], t["name"])
            else:
                self.assertTrue(s["properties"], t["name"])

    def test_specific_schemas(self):
        s = mcp.SCHEMAS
        self.assertEqual(s["get_claim"]["required"], ["claim_id"])
        self.assertEqual(s["get_claim"]["properties"]["claim_id"]["type"], "string")
        self.assertEqual(s["compile_claim"]["required"], ["op", "ids"])
        self.assertEqual(s["compile_claim"]["properties"]["op"]["enum"],
                         ["quote", "sum", "growth", "ratio", "compare"])
        ids = s["compile_claim"]["properties"]["ids"]
        self.assertEqual((ids["type"], ids["items"]["type"], ids["minItems"]),
                         ("array", "string", 1))
        self.assertEqual(s["compile_claim"]["properties"]["headline"]["type"], "boolean")
        self.assertEqual(s["mirror_check"]["required"], ["a_id", "b_id"])
        self.assertEqual(s["extract_text"]["required"], ["text", "source_url"])
        self.assertEqual(s["decide_review"]["required"],
                         ["claim_id", "decision", "reviewer", "rationale"])
        self.assertEqual(s["decide_review"]["properties"]["decision"]["enum"],
                         ["accept", "reject", "accept_with_warning"])
        self.assertEqual(s["search_claims"]["properties"]["status"]["enum"],
                         ["usable", "review", "rejected", None])

class TestValidation(unittest.TestCase):
    def assert_invalid(self, resp, *fragments):
        self.assertIn("error", resp)
        self.assertEqual(resp["error"]["code"], -32602)
        for f in fragments:
            self.assertIn(f, resp["error"]["message"])
        for leak in LEAKS:
            self.assertNotIn(leak, resp["error"]["message"])

    def test_unknown_tool(self):
        self.assert_invalid(call("no_such_tool", {}), "unknown tool: 'no_such_tool'")

    def test_missing_arguments(self):
        self.assert_invalid(call("get_claim", {}), "missing required argument 'claim_id'")
        self.assert_invalid(call("get_claim"), "missing required argument 'claim_id'")
        self.assert_invalid(call("compile_claim", {"op": "quote"}),
                            "missing required argument 'ids'")
        self.assert_invalid(call("decide_review", {"claim_id": "x"}),
                            "missing required argument 'decision'",
                            "missing required argument 'reviewer'",
                            "missing required argument 'rationale'")
        self.assert_invalid(call("extract_text", {"text": "نص"}),
                            "missing required argument 'source_url'")

    def test_extra_arguments_rejected_not_swallowed(self):
        self.assert_invalid(call("ledger_counts", {"bogus": 1}),
                            "unknown argument 'bogus'")
        self.assert_invalid(call("search_claims", {"query": "x", "limit": 5}),
                            "unknown argument 'limit'")
        self.assert_invalid(call("get_claim", {"claim_id": "x", "extra": True}),
                            "unknown argument 'extra'")

    def test_wrong_types_and_values(self):
        cases = [
            ("get_claim", {"claim_id": 123}, "argument 'claim_id' must be of type string, got integer"),
            ("get_claim", {"claim_id": ""}, "argument 'claim_id' must be a non-empty string"),
            ("get_claim", {"claim_id": "   "}, "argument 'claim_id' must be a non-empty string"),
            ("search_claims", {"query": 5}, "argument 'query' must be of type string"),
            ("search_claims", {"status": 5}, "argument 'status' must be of type string or null"),
            ("search_claims", {"status": "bogus"}, "argument 'status' must be one of: usable, review, rejected"),
            ("compile_claim", {"op": "divide", "ids": ["x"]}, "argument 'op' must be one of: quote, sum, growth, ratio, compare"),
            ("compile_claim", {"op": "quote", "ids": "abc"}, "argument 'ids' must be of type array, got string"),
            ("compile_claim", {"op": "quote", "ids": []}, "argument 'ids' must contain at least 1 item(s)"),
            ("compile_claim", {"op": "quote", "ids": ["ok", 7]}, "argument 'ids[1]' must be of type string"),
            ("compile_claim", {"op": "quote", "ids": ["x"], "headline": "yes"}, "argument 'headline' must be of type boolean, got string"),
            ("compile_claim", {"op": "quote", "ids": ["x"], "headline": 1}, "argument 'headline' must be of type boolean, got integer"),
            ("extract_text", {"text": 5, "source_url": "https://example.org"}, "argument 'text' must be of type string"),
            ("decide_review", {"claim_id": "x", "decision": "maybe", "reviewer": "r", "rationale": "y"},
             "argument 'decision' must be one of: accept, reject, accept_with_warning"),
            ("decide_review", {"claim_id": "x", "decision": "accept", "reviewer": "  ", "rationale": "y"},
             "argument 'reviewer' must be a non-empty string"),
        ]
        for name, args, fragment in cases:
            with self.subTest(name=name, args=args):
                self.assert_invalid(call(name, args), fragment)

    def test_malformed_params(self):
        self.assert_invalid(call("ledger_counts", ["not", "an", "object"]),
                            "'arguments' must be an object")
        self.assert_invalid(mcp.handle({"id": 1, "method": "tools/call",
                                        "params": {"name": "ledger_counts",
                                                   "arguments": None}}),
                            "'arguments' must be an object")
        self.assert_invalid(mcp.handle({"id": 1, "method": "tools/call"}),
                            "'params' must be an object")
        self.assert_invalid(mcp.handle({"id": 1, "method": "tools/call", "params": {}}),
                            "'name' must be a non-empty string")
        self.assert_invalid(mcp.handle({"id": 1, "method": "tools/call",
                                        "params": {"name": 42}}),
                            "'name' must be a non-empty string")

    def test_validation_runs_before_handler(self):
        calls = []
        original = mcp.TOOLS["ledger_counts"]
        mcp.TOOLS["ledger_counts"] = (original[0], lambda: calls.append(1) or {"ok": True})
        self.addCleanup(mcp.TOOLS.__setitem__, "ledger_counts", original)
        self.assert_invalid(call("ledger_counts", {"bogus": 1}), "unknown argument 'bogus'")
        self.assertEqual(calls, [])  # handler never invoked
        self.assertEqual(result(call("ledger_counts", {})), {"ok": True})
        self.assertEqual(calls, [1])

    def test_invalid_decide_review_records_nothing(self):
        before = result(call("ledger_counts", {}))["reviews"]
        self.assert_invalid(call("decide_review", {"claim_id": "x", "decision": "accept"}),
                            "missing required argument 'reviewer'")
        self.assertEqual(result(call("ledger_counts", {}))["reviews"], before)

class TestCleanErrors(unittest.TestCase):
    def test_unknown_claim_is_clean(self):
        resp = call("get_claim", {"claim_id": "no-such-claim"})
        self.assertEqual(resp["error"]["code"], -32000)
        self.assertEqual(resp["error"]["message"], "unknown claim: no-such-claim")
        resp = call("decide_review", {"claim_id": "no-such-claim", "decision": "accept",
                                      "reviewer": "r", "rationale": "checked"})
        self.assertEqual(resp["error"]["message"], "unknown claim: no-such-claim")

    def test_unexpected_failure_leaks_nothing(self):
        original = mcp.TOOLS["ledger_counts"]
        def boom():
            raise RuntimeError("secret /home/x <lambda> positional argument")
        mcp.TOOLS["ledger_counts"] = (original[0], boom)
        self.addCleanup(mcp.TOOLS.__setitem__, "ledger_counts", original)
        resp = call("ledger_counts", {})
        self.assertEqual(resp["error"], {"code": -32000,
                                         "message": "tool 'ledger_counts' failed"})

class TestValidCallsStillWork(unittest.TestCase):
    def test_read_only_tools(self):
        counts = result(call("ledger_counts", {}))
        self.assertIn("claims", counts)
        claims = result(call("search_claims", {}))
        self.assertIsInstance(claims, list)
        self.assertLessEqual(len(claims), 50)
        review = result(call("search_claims", {"status": "review"}))
        self.assertTrue(all(c["status"] == "review" for c in review))
        self.assertEqual(result(call("search_claims", {"status": None})), claims)
        one = result(call("get_claim", {"claim_id": claims[0]["id"]}))
        self.assertEqual(one["id"], claims[0]["id"])
        self.assertIsInstance(result(call("anomaly_scan", {})), list)
        self.assertIsInstance(result(call("review_queue", {})), list)

    def test_compile_and_extract(self):
        out = result(call("compile_claim", {"op": "quote", "ids": ["deadbeef"]}))
        self.assertEqual(out["verdict"], "reject")  # domain verdict, not a crash
        text = "المركز السوري لبحوث السياسات\nالعدد (8) آب 2026\nتجاوزت الشاحنات 79 ألف طن في آب 2026"
        out = result(call("extract_text", {"text": text,
                                           "source_url": "https://example.org/doc.pdf"}))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["value"], 79000.0)

if __name__ == "__main__":
    unittest.main()
