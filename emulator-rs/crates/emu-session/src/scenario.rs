//! Scenario files for `emu test` (phase 3): JSON lines, each a request, an expectation or a header.
//!
//! * `{"scenario": NAME, "description": TEXT, "needs": [PATH, ...]}`: optional first line. A needed file that is not there makes
//!   the scenario `skipped` (not a failure), so a scenario that needs the stock dump passes on a machine without it.
//! * `{"op": NAME, ...}`: a request (every op of `docs/serve.md`). Scenario-only keys, removed before the request is sent:
//!   `save` (`{"var": "record.icount"}`: keep a value of the result under a name) and `expect_error` (a code: the request must
//!   fail with it). Any other failure of a request ends the scenario with status `error`.
//!   A `ddc` request with `expect_reply` or `expect` (`docs/ddc_scenarios.md`) adds its checks as expectations.
//! * `{"expect": KIND, "name": TEXT, "message": TEXT, ...}`: an expectation (kinds in `expect.rs`, plus `result` with `path`
//!   into the last result, and `var` with `var`, a saved value). `equals`, `at_most`, `at_least`, `within` and `not_equals` may
//!   be given as `K_var` (a saved value) with an optional `K_scale` factor, to compare two runs.
//! * Blank lines and lines that start with `#` are skipped. `{NAME}` in a line is replaced by the `--var NAME=VALUE` given.
//!
//! The report of one scenario is `{file, name, status, requests, expectations: [...], error}`; `status` is `pass`, `fail`
//! (an expectation did not hold), `error` (a request failed or a line is malformed: the scenario stopped there) or `skipped`.

use crate::expect::{as_num, compare};
use crate::server::Server;
use serde_json::{Map, Value, json};
use std::collections::BTreeMap;

const KEYS: [&str; 5] = ["equals", "not_equals", "at_most", "at_least", "within"];

/// The state of one scenario run.
struct Run<'a> {
    server: &'a mut Server,
    vars: BTreeMap<String, Value>,
    last: Value,
    out: Vec<Value>,
    requests: usize,
}

fn substitute(line: &str, subs: &[(String, String)]) -> String {
    subs.iter().fold(line.to_owned(), |l, (k, v)| {
        let escaped = serde_json::to_string(v).unwrap_or_default();
        l.replace(&format!("{{{k}}}"), escaped.trim_matches('"'))
    })
}

fn msg<'v>(reply: &'v Value, default: &'v str) -> &'v str {
    reply.pointer("/error/message").and_then(Value::as_str).unwrap_or(default)
}

fn path_of<'v>(v: &'v Value, path: &str) -> Option<&'v Value> {
    path.split('.').try_fold(v, |v, seg| seg.parse::<usize>().ok().and_then(|i| v.get(i)).or_else(|| v.get(seg)))
}

impl Run<'_> {
    /// Replaces `K_var` (with `K_scale`) by the number `K`.
    fn resolve(&self, o: &mut Map<String, Value>) -> Result<(), String> {
        for k in KEYS {
            let Some(name) = o.remove(&format!("{k}_var")) else { continue };
            let scale = o.remove(&format!("{k}_scale")).as_ref().and_then(as_num).unwrap_or(1.0);
            let var = name.as_str().and_then(|n| self.vars.get(n)).and_then(as_num);
            let var = var.ok_or_else(|| format!("{k}_var: no saved number named {name}"))?;
            let kept = name.as_str().and_then(|n| self.vars.get(n)).filter(|_| (scale - 1.0).abs() < f64::EPSILON);
            o.insert(k.to_owned(), kept.cloned().unwrap_or_else(|| json!(var * scale)));
        }
        Ok(())
    }

    fn record(&mut self, line: usize, kind: &str, o: &Map<String, Value>, pass: bool, expected: &str, actual: &Value) {
        let name = o.get("name").and_then(Value::as_str).map_or_else(|| format!("{kind} (line {line})"), str::to_owned);
        let message = o.get("message").and_then(Value::as_str).unwrap_or("");
        self.out.push(json!({"line": line, "kind": kind, "name": name, "pass": pass, "expected": expected,
            "actual": actual, "message": message}));
    }

    fn expect(&mut self, line: usize, mut o: Map<String, Value>) -> Result<(), String> {
        let kind = o.remove("expect").and_then(|k| k.as_str().map(str::to_owned)).ok_or("expect: a kind (string)")?;
        self.resolve(&mut o)?;
        if kind == "result" || kind == "var" {
            let actual = if kind == "result" {
                let path = o.get("path").and_then(Value::as_str).ok_or("result: path is required")?;
                path_of(&self.last, path)
                    .cloned()
                    .ok_or_else(|| format!("result: nothing at {path} in the last result"))?
            } else {
                let var = o.get("var").and_then(Value::as_str).ok_or("var: var is required")?;
                self.vars.get(var).cloned().ok_or_else(|| format!("var: nothing saved as {var}"))?
            };
            let (pass, expected) = compare(&actual, &o).map_err(|f| f.message)?;
            self.record(line, &kind, &o, pass, &expected, &actual);
            return Ok(());
        }
        let mut req = o.clone();
        req.insert("op".into(), json!("expect"));
        req.insert("kind".into(), json!(kind));
        let reply = self.send(&Value::Object(req));
        match reply.get("ok") {
            Some(Value::Bool(true)) => {
                let r = reply.get("result").cloned().unwrap_or_default();
                let text = |k: &str| r.get(k).and_then(Value::as_str).unwrap_or("").to_owned();
                let actual = r.get("actual").cloned().unwrap_or_default();
                self.record(line, &kind, &o, r.get("pass") == Some(&json!(true)), &text("expected"), &actual);
                Ok(())
            }
            _ => Err(format!("expect {kind}: {}", msg(&reply, "failed"))),
        }
    }

    fn send(&mut self, req: &Value) -> Value {
        self.requests += 1;
        let (text, _) = self.server.handle(&req.to_string());
        serde_json::from_str(&text).unwrap_or(Value::Null)
    }

    fn request(&mut self, line: usize, mut o: Map<String, Value>) -> Result<(), String> {
        let save = o.remove("save");
        let want = o.remove("expect_error");
        let reply = self.send(&Value::Object(o.clone()));
        let op = o.get("op").and_then(Value::as_str).unwrap_or("?").to_owned();
        let code = reply.pointer("/error/code").and_then(Value::as_str).map(str::to_owned);
        match (want.as_ref().and_then(Value::as_str), code) {
            (Some(w), Some(c)) => {
                let (pass, shown) = (w == c, json!(c));
                let mut e = Map::new();
                e.insert("name".into(), json!(format!("{op} fails with {w} (line {line})")));
                self.record(line, "error", &e, pass, &format!("error code {w}"), &shown);
            }
            (Some(w), None) => {
                let mut e = Map::new();
                e.insert("name".into(), json!(format!("{op} fails with {w} (line {line})")));
                self.record(line, "error", &e, false, &format!("error code {w}"), &json!("ok"));
            }
            (None, Some(c)) => {
                return Err(format!("line {line}: {op} failed: {c}: {}", msg(&reply, "")));
            }
            (None, None) => {
                self.last = reply.get("result").cloned().unwrap_or_default();
                self.checks(line, &op);
                for (var, path) in save.as_ref().and_then(Value::as_object).into_iter().flatten() {
                    let p = path.as_str().unwrap_or("");
                    let v = path_of(&self.last, p)
                        .cloned()
                        .ok_or_else(|| format!("line {line}: save {var}: nothing at {p}"))?;
                    self.vars.insert(var.clone(), v);
                }
            }
        }
        Ok(())
    }

    /// The checks a request made itself (`ddc` with `expect_reply` or `expect`), as expectations of the scenario.
    fn checks(&mut self, line: usize, op: &str) {
        let checks = self.last.get("checks").and_then(Value::as_array).cloned().unwrap_or_default();
        for c in checks {
            let mut e = Map::new();
            let what = c.get("name").and_then(Value::as_str).unwrap_or("check");
            e.insert("name".into(), json!(format!("{op} {what} (line {line})")));
            let text = c.get("expected").and_then(Value::as_str).unwrap_or("");
            let actual = c.get("actual").cloned().unwrap_or_default();
            self.record(line, op, &e, c.get("pass") == Some(&json!(true)), text, &actual);
        }
    }

    fn line(&mut self, n: usize, o: Map<String, Value>) -> Result<(), String> {
        // A request may have an `expect` field of its own (`ddc`), so `op` is looked at first.
        if o.contains_key("op") {
            self.request(n, o)
        } else if o.contains_key("expect") {
            self.expect(n, o).map_err(|e| format!("line {n}: {e}"))
        } else if o.contains_key("scenario") {
            Ok(())
        } else {
            Err(format!("line {n}: a line is a request (op), an expectation (expect) or the header (scenario)"))
        }
    }
}

/// Runs one scenario on `server` (which should be fresh). `file` is only the name shown in the report.
pub fn run(server: &mut Server, text: &str, file: &str, vars: &[(String, String)]) -> Value {
    let mut name = file.to_owned();
    let mut run = Run { server, vars: BTreeMap::new(), last: Value::Null, out: Vec::new(), requests: 0 };
    let mut error = None;
    let mut skipped = None;
    for (i, raw) in text.lines().enumerate() {
        let (n, raw) = (i + 1, raw.trim());
        if raw.is_empty() || raw.starts_with('#') {
            continue;
        }
        let parsed: Result<Value, _> = serde_json::from_str(&substitute(raw, vars));
        let Ok(Value::Object(o)) = parsed else {
            error = Some(format!("line {n}: not a JSON object"));
            break;
        };
        if let Some(s) = o.get("scenario").and_then(Value::as_str) {
            s.clone_into(&mut name);
            let missing = o.get("needs").and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_str);
            if let Some(m) = missing.into_iter().find(|p| !std::path::Path::new(p).exists()) {
                skipped = Some(format!("needs {m}, which is not there"));
                break;
            }
        }
        if let Err(e) = run.line(n, o) {
            error = Some(e);
            break;
        }
    }
    let failed = run.out.iter().filter(|e| e.get("pass") != Some(&json!(true))).count();
    let status = match (&skipped, &error, failed) {
        (Some(_), ..) => "skipped",
        (None, Some(_), _) => "error",
        (None, None, 0) => "pass",
        _ => "fail",
    };
    json!({"file": file, "name": name, "status": status, "requests": run.requests, "failed": failed,
        "expectations": run.out, "error": error.or(skipped)})
}

/// The report of several scenario reports: `{schema, scenarios, summary, exit}`; `exit` is 0 (all pass or skipped), 1 (an
/// expectation failed) or 2 (an error).
#[must_use]
pub fn summarize(scenarios: &[Value]) -> Value {
    let count = |s: &str| scenarios.iter().filter(|r| r.get("status").and_then(Value::as_str) == Some(s)).count();
    let expectations: usize =
        scenarios.iter().map(|r| r.get("expectations").and_then(Value::as_array).map_or(0, Vec::len)).sum();
    let failed: usize =
        scenarios.iter().filter_map(|r| r.get("failed").and_then(Value::as_u64)).map(|n| n as usize).sum();
    let exit = if count("error") > 0 { 2 } else { u8::from(count("fail") > 0) };
    json!({"schema": "emu.test/1", "summary": {"scenarios": scenarios.len(), "passed": count("pass"), "failed": count("fail"),
        "errors": count("error"), "skipped": count("skipped"), "expectations": expectations, "failed_expectations": failed},
        "exit": exit, "scenarios": scenarios})
}
