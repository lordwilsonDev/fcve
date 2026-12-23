#!/usr/bin/env python3
"""Make a con-leche pinner for Lean v4.28.0 from the v4.33.0 pinner.

Run from the root of a con-leche checkout.  Copies the v4.33.0 pinner to
pinners/leanprover-lean4-v4.28.0, points its lean-toolchain at v4.28.0,
forks ConLeche.Kernel.Expr into the pinner (two v4.28 differences:
no ByteArray.decEq name, and `max` unfolds through maxOfLe), and adds
the new dump to #load_natop_pins in ConLeche/Kernel/NatOpPins.lean.
"""
import pathlib
import shutil
import sys

root = pathlib.Path.cwd()
P = root / "pinners/leanprover-lean4-v4.28.0"
shutil.copytree(root / "pinners/leanprover-lean4-v4.33.0", P, dirs_exist_ok=True)
(P / "lean-toolchain").write_text("leanprover/lean4:v4.28.0\n")

src = (root / "ConLeche/Kernel/Expr.lean").read_text()
old1 = "match ConLeche.ptrDecEq withPtrEq ConLeche.withPtrEq_eq s t (fun _ => ByteArray.decEq s t) with"
new1 = "match ConLeche.ptrDecEq withPtrEq ConLeche.withPtrEq_eq s t (fun _ => (inferInstance : Decidable (s = t))) with"
assert old1 in src
src = src.replace(old1, new1)
old2 = """theorem toNat_max (a b : UInt64) : (max a b).toNat = max a.toNat b.toNat := by
  simp only [Max.max]
  split <;> rename_i h <;> simp_all [UInt64.le_iff_toNat_le] <;> omega"""
new2 = """theorem toNat_max (a b : UInt64) : (max a b).toNat = max a.toNat b.toNat := by
  change (if a ≤ b then b else a).toNat = max a.toNat b.toNat
  by_cases h : a ≤ b
  · have h' : a.toNat ≤ b.toNat := UInt64.le_iff_toNat_le.mp h
    simp [h, Nat.max_eq_right h']
  · have h' : ¬ a.toNat ≤ b.toNat := fun hh => h (UInt64.le_iff_toNat_le.mpr hh)
    have h2 : b.toNat ≤ a.toNat := by omega
    simp [h, Nat.max_eq_left h2]"""
assert old2 in src
src = src.replace(old2, new2)
(P / "ConLeche/Kernel").mkdir(parents=True, exist_ok=True)
(P / "ConLeche/Kernel/Expr.lean").write_text(src)

lf = (P / "lakefile.lean").read_text()
oldr = "    `ConLeche.PinGen.Certs, `ConLeche.Kernel.Name, `ConLeche.Kernel.PropWhen,\n    `ConLeche.Kernel.Expr]"
newr = "    `ConLeche.PinGen.Certs, `ConLeche.Kernel.Name, `ConLeche.Kernel.PropWhen]"
assert oldr in lf
lf = lf.replace(oldr, newr)
oldf = "  roots := #[`ConLeche.Kernel.PtrDecEq, `ConLeche.Kernel.NatHash]"
newf = "  roots := #[`ConLeche.Kernel.PtrDecEq, `ConLeche.Kernel.NatHash, `ConLeche.Kernel.Expr]"
assert oldf in lf
lf = lf.replace(oldf, newf)
(P / "lakefile.lean").write_text(lf)
print("pinner written to", P)

pins_lean = root / "ConLeche/Kernel/NatOpPins.lean"
ps = pins_lean.read_text()
old_inc = '  include_str "../../pins/leanprover-lean4-v4.33.0.json"\n'
new_inc = ('  include_str "../../pins/leanprover-lean4-v4.33.0.json",\n'
           '  include_str "../../pins/leanprover-lean4-v4.28.0.json"\n')
assert old_inc in ps
pins_lean.write_text(ps.replace(old_inc, new_inc))
print("NatOpPins.lean: added v4.28.0 dump (oldest, last)")
