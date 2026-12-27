"""MCP server (JSON-RPC over stdio): external agents call the compiler,
never freehand arithmetic. Run: python3 -m bayyina.mcp_server

Every tool declares a real inputSchema and arguments are validated against
it before the handler runs: unknown tools, missing/extra arguments and
wrong types are rejected with clean JSON-RPC errors (-32602) that never
leak handler internals. Unexpected handler failures return a generic
message (-32000); only deliberate domain errors carry detail."""
import copy, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from bayyina.ledger import Ledger
from bayyina.seed import load_seed
from bayyina.collect import run_cycle
from bayyina.extract import extract_from_lines
from bayyina.compiler import compile_claim, anomaly_scan, mirror

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
SEED = os.path.join(ROOT, "data", "seed")
ledger = Ledger(os.environ.get("BAYYINA_DB", ":memory:"))
_state = {"claims": []}

class ToolError(Exception):
    """Domain error whose message is safe to return to the caller."""

def _ensure():
    if not _state["claims"]:
        _state["claims"] = load_seed(SEED)
        for c in _state["claims"]: ledger.upsert(c)
    return _state["claims"]

def _find(cid):
    for c in _ensure():
        if c.fingerprint == cid: return c
    raise ToolError(f"unknown claim: {cid}")

# ---------------- tool handlers (arguments already validated) ----------------
def _collect_live():
    return run_cycle(ledger)

def _search_claims(query="", status=None):
    return [c.to_dict() for c in _ensure()
            if (not query or query in c.label or query in c.publisher)
            and (not status or c.status == status)][:50]

def _get_claim(claim_id):
    return _find(claim_id).to_dict()

def _compile_claim(op, ids, text="", headline=False):
    return compile_claim(_ensure(),
                         {"op": op, "ids": ids, "text": text, "headline": headline})

def _mirror_check(a_id, b_id):
    return mirror(_find(a_id), _find(b_id))

def _anomaly_scan():
    return anomaly_scan(_ensure())

def _extract_text(text, source_url):
    return [c.to_dict() for c in extract_from_lines(text.split("\n"), source_url)]

def _review_queue():
    return [c.to_dict() for c in _ensure() if c.status == "review"][:50]

def _decide_review(claim_id, decision, reviewer, rationale):
    try:
        ledger.record_review(claim_id, decision, reviewer, rationale)
    except ValueError as e:
        # Only the ledger's known domain messages may reach the caller.
        if str(e).startswith("unknown claim"):
            raise ToolError(f"unknown claim: {claim_id}") from None
        if str(e).startswith(("decision must be", "reviewer and rationale")):
            raise ToolError(str(e)) from None
        raise
    return ledger.counts()

def _ledger_counts():
    return ledger.counts()

TOOLS = {
 "collect_live": ("run one live collection cycle (World Bank + PortWatch); failure = gap",
   _collect_live),
 "search_claims": ("search claims by text/status", _search_claims),
 "get_claim": ("one claim with field-level provenance", _get_claim),
 "compile_claim": ("compile quote|sum|growth|ratio|compare with diagnostics",
   _compile_claim),
 "mirror_check": ("mirror ratio with period/unit guard (Nasib vs Jaber)",
   _mirror_check),
 "anomaly_scan": ("carry-forward / contradiction / gap / stale passes",
   _anomaly_scan),
 "extract_text": ("Arabic text -> full claim records with field provenance",
   _extract_text),
 "review_queue": ("claims awaiting a recorded human decision", _review_queue),
 "decide_review": ("record human decision; reviewer+rationale mandatory",
   _decide_review),
 "ledger_counts": ("claims/cycles/gaps/reviews counters", _ledger_counts),
}

def _id(desc):
    return {"type": "string", "minLength": 1, "pattern": r"\S", "description": desc}

def _schema(properties, required):
    return {"type": "object", "properties": properties,
            "required": required, "additionalProperties": False}

SCHEMAS = {
 "collect_live": _schema({}, []),
 "search_claims": _schema({
     "query": {"type": "string", "default": "",
               "description": "substring matched against claim label/publisher"},
     "status": {"type": ["string", "null"], "default": None,
                "enum": ["usable", "review", "rejected", None],
                "description": "only claims with this status; null = any"},
 }, []),
 "get_claim": _schema({
     "claim_id": _id("claim fingerprint id"),
 }, ["claim_id"]),
 "compile_claim": _schema({
     "op": {"type": "string",
            "enum": ["quote", "sum", "growth", "ratio", "compare"],
            "description": "compilation operation"},
     "ids": {"type": "array", "minItems": 1,
             "items": _id("claim fingerprint id"),
             "description": "evidence claim ids"},
     "text": {"type": "string", "default": "",
              "description": "claim text being compiled"},
     "headline": {"type": "boolean", "default": False,
                  "description": "whether the result would carry a headline"},
 }, ["op", "ids"]),
 "mirror_check": _schema({
     "a_id": _id("first claim fingerprint id"),
     "b_id": _id("second claim fingerprint id"),
 }, ["a_id", "b_id"]),
 "anomaly_scan": _schema({}, []),
 "extract_text": _schema({
     "text": {"type": "string", "minLength": 1, "pattern": r"\S",
              "description": "Arabic source text, one line per line"},
     "source_url": _id("URL the text was taken from"),
 }, ["text", "source_url"]),
 "review_queue": _schema({}, []),
 "decide_review": _schema({
     "claim_id": _id("claim fingerprint id"),
     "decision": {"type": "string",
                  "enum": ["accept", "reject", "accept_with_warning"],
                  "description": "human review decision"},
     "reviewer": {"type": "string", "minLength": 1, "pattern": r"\S",
                  "description": "who decided (mandatory, non-blank)"},
     "rationale": {"type": "string", "minLength": 1, "pattern": r"\S",
                   "description": "why (mandatory, non-blank)"},
 }, ["claim_id", "decision", "reviewer", "rationale"]),
 "ledger_counts": _schema({}, []),
}

# ---------------- argument validation (JSON-Schema subset we declare) ----------------
def _type_name(v):
    if v is None: return "null"
    if isinstance(v, bool): return "boolean"
    if isinstance(v, str): return "string"
    if isinstance(v, list): return "array"
    if isinstance(v, dict): return "object"
    if isinstance(v, int): return "integer"
    if isinstance(v, float): return "number"
    return type(v).__name__

def _type_ok(v, t):
    return {
        "string": isinstance(v, str),
        "boolean": isinstance(v, bool),
        "array": isinstance(v, list),
        "object": isinstance(v, dict),
        "null": v is None,
        "integer": isinstance(v, int) and not isinstance(v, bool),
        "number": isinstance(v, (int, float)) and not isinstance(v, bool),
    }.get(t, False)

def _check_value(name, value, spec, errors):
    types = spec.get("type")
    if types:
        types = [types] if isinstance(types, str) else types
        if not any(_type_ok(value, t) for t in types):
            errors.append(f"argument '{name}' must be of type "
                          f"{' or '.join(types)}, got {_type_name(value)}")
            return
    if "enum" in spec and value not in spec["enum"]:
        allowed = ", ".join(str(x) for x in spec["enum"] if x is not None)
        errors.append(f"argument '{name}' must be one of: {allowed}")
        return
    if isinstance(value, str):
        if len(value) < spec.get("minLength", 0) or \
                ("pattern" in spec and not re.search(spec["pattern"], value)):
            errors.append(f"argument '{name}' must be a non-empty string")
    if isinstance(value, list):
        if len(value) < spec.get("minItems", 0):
            errors.append(f"argument '{name}' must contain at least "
                          f"{spec['minItems']} item(s)")
        if "items" in spec:
            for i, item in enumerate(value):
                _check_value(f"{name}[{i}]", item, spec["items"], errors)

def validate_arguments(name, args):
    """Return a list of human-readable problems; empty means valid."""
    schema = SCHEMAS[name]
    props = schema["properties"]
    errors = [f"missing required argument '{r}'"
              for r in schema["required"] if r not in args]
    if not schema["additionalProperties"]:
        errors += [f"unknown argument '{k}'" for k in sorted(args) if k not in props]
    for k, spec in props.items():
        if k in args:
            _check_value(k, args[k], spec, errors)
    return errors

def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}

def handle(req):
    if not isinstance(req, dict):
        return _error(None, -32600, "invalid request: expected a JSON object")
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2024-11-05",
          "capabilities": {"tools": {}}, "serverInfo": {"name": "bayyina", "version": "2.0.0"}}}
    if isinstance(method, str) and method.startswith("notifications/"): return None
    if method == "ping": return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": [
            {"name": k, "description": v[0],
             "inputSchema": copy.deepcopy(SCHEMAS[k])} for k, v in TOOLS.items()]}}
    if method == "tools/call":
        params = req.get("params")
        if not isinstance(params, dict):
            return _error(rid, -32602, "invalid params: 'params' must be an object")
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return _error(rid, -32602,
                          "invalid params: 'name' must be a non-empty string")
        if name not in TOOLS:
            return _error(rid, -32602, f"unknown tool: '{name}'")
        args = params.get("arguments", {})
        if not isinstance(args, dict):
            return _error(rid, -32602, f"invalid arguments for tool '{name}': "
                                       "'arguments' must be an object")
        problems = validate_arguments(name, args)
        if problems:
            return _error(rid, -32602, f"invalid arguments for tool '{name}': "
                                       + "; ".join(problems))
        try:
            out = TOOLS[name][1](**args)
        except ToolError as e:
            return _error(rid, -32000, str(e))
        except Exception:
            return _error(rid, -32000, f"tool '{name}' failed")
        return {"jsonrpc": "2.0", "id": rid, "result": {"content": [
            {"type": "text", "text": json.dumps(out, ensure_ascii=False, default=str)}]}}
    return _error(rid, -32601, "method not found")

if __name__ == "__main__":
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: req = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": "parse error"}}), flush=True)
            continue
        resp = handle(req)
        if resp is not None:
            print(json.dumps(resp, ensure_ascii=False), flush=True)
