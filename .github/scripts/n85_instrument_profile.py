from pathlib import Path
import hashlib
import sys

path = Path(sys.argv[1])
source = path.read_text()

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one anchor, found {count}")
    source = source.replace(old, new, 1)

helper = '''use std::sync::atomic::{AtomicU64, Ordering};
static N85_INFER: AtomicU64 = AtomicU64::new(0);
static N85_UNFOLD: AtomicU64 = AtomicU64::new(0);
static N85_WHNF: AtomicU64 = AtomicU64::new(0);
static N85_DEFEQ: AtomicU64 = AtomicU64::new(0);
static N85_INFER_LET: AtomicU64 = AtomicU64::new(0);

fn n85_rss_kib() -> u64 {
    std::fs::read_to_string("/proc/self/status").ok().and_then(|s| {
        s.lines().find_map(|line| {
            let rest = line.strip_prefix("VmRSS:")?;
            rest.split_whitespace().next()?.parse::<u64>().ok()
        })
    }).unwrap_or(0)
}
fn n85_profile(stage: &str, counter: &AtomicU64, every: u64, idx: usize, kind: &str) {
    let n = counter.fetch_add(1, Ordering::Relaxed) + 1;
    if n % every == 0 || every == 1 {
        eprintln!("N85_PROFILE stage={stage} calls={n} expr_idx={idx} expr_kind={kind} rss_kib={}", n85_rss_kib());
    }
}
fn n85_kind(e: Expr) -> &'static str {
    match e {
        Local { .. } => "local", Var { .. } => "var", Sort { .. } => "sort",
        App { .. } => "app", Pi { .. } => "pi", Lambda { .. } => "lambda",
        Let { .. } => "let", Const { .. } => "const", Proj { .. } => "proj",
        NatLit { .. } => "nat", StringLit { .. } => "string",
    }
}
'''
replace_once("use std::error::Error;\n", "use std::error::Error;\n" + helper, "profile helper insertion")

loop = "for declar in self.declars.values() {\n            self.check_declar(declar);"
loop_new = '''let total = self.declars.len();
                for (index, declar) in self.declars.values().enumerate() {
                    if index + 1 == total {
                        eprintln!("N85_PROFILE target_decl_begin index={} total={}", index, total);
                    }
                    self.check_declar(declar);'''
replace_once(loop, loop_new, "target declaration marker")

replace_once(
    "        let r = match self.ctx.read_expr(e) {",
    """        n85_profile("infer", &N85_INFER, 50000, e.idx(), n85_kind(self.ctx.read_expr(e)));
        let r = match self.ctx.read_expr(e) {""",
    "infer sample",
)
replace_once(
    "        let (def_uparams, def_value) = self.env.get_declar_val(&name)?;",
    """        let (def_uparams, def_value) = self.env.get_declar_val(&name)?;
        let n = N85_UNFOLD.fetch_add(1, Ordering::Relaxed) + 1;
        if n % 10000 == 0 {
            eprintln!("N85_PROFILE stage=unfold_def calls={} name={:?} rss_kib={}", n, self.ctx.debug_print(name), n85_rss_kib());
        }""",
    "unfold definition sample",
)

replace_once(
    "        let mut cursor = e;",
    """        n85_profile("whnf", &N85_WHNF, 50000, e.idx(), n85_kind(self.ctx.read_expr(e)));
        let mut cursor = e;""",
    "whnf sample",
)

infer_let_start = source.index("    fn infer_let(")
infer_let_pos = source.find("        if flag == Check {", infer_let_start)
if infer_let_pos < 0:
    raise SystemExit("infer_let body anchor missing")
source = source[:infer_let_pos] + '''        n85_profile("infer_let", &N85_INFER_LET, 1, body.idx(), n85_kind(self.ctx.read_expr(body)));
''' + source[infer_let_pos:]

defeq_start = source.index("    pub fn def_eq(&mut self")
defeq_pos = source.find("        let x_n = self.whnf_no_unfolding_cheap_proj(x);", defeq_start)
if defeq_pos < 0:
    raise SystemExit("def_eq body anchor missing")
source = source[:defeq_pos] + '''        n85_profile("def_eq", &N85_DEFEQ, 50000, x.idx(), n85_kind(self.ctx.read_expr(x)));
''' + source[defeq_pos:]

path.write_text(source)
print("instrumented_source_sha256=" + hashlib.sha256(source.encode()).hexdigest())
print("instrumented_source_bytes=" + str(len(source.encode())))
