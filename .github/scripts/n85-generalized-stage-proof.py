from pathlib import Path

path = Path("IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean")
source = path.read_text()
start = source.index("theorem stage_source_trace (")
end_marker = "\n\nend\nend IntegerMultBounds.MathlibTM2.M8.Global.DesignB"
end = source.index(end_marker, start)
old = source[start:end]
new = r"""private def stageWithSourceOps (F : FrameAssignment)
    (vNow vLate opsFirst opsRest : List Op) : List (FGate LW 23) :=
  ((readBlocks F nowSlots ++ opBlocks vNow F.source ++ opBlocks opsFirst F.side) ++
    (List.finRange 23).map (centreBlockAt centreSlots centreTargets) ++
    (readBlocks F (lateSlots F.readoutOrder) ++ opBlocks vLate F.source ++
      opBlocks opsRest F.side ++ outBlocks F ++
      opBlocks (vNow ++ vLate ++ opsFirst ++ opsRest).reverse (fun _ => 1))).flatten

private theorem fseq_stageWithSourceOps (F : FrameAssignment) (n : Nat)
    (vNow vLate opsFirst opsRest : List Op)
    (hfirst : ∀ op ∈ opsFirst, op.isSrc = false)
    (hrest : ∀ op ∈ opsRest, op.isSrc = false) :
    fseq (.inl (.x n)) (stageWithSourceOps F vNow vLate opsFirst opsRest) =
      fseq (.inl (.x n)) (opBlocks vNow F.source).flatten ++
      fseq (.inl (.x n)) (opBlocks vLate F.source).flatten ++
      fseq (.inl (.x n))
        (opBlocks (vNow ++ vLate ++ opsFirst ++ opsRest).reverse (fun _ => 1)).flatten := by
  have hfirst_eq := fseq_sideBlocks_x n opsFirst F.side hfirst
  have hrest_eq := fseq_sideBlocks_x n opsRest F.side hrest
  have hc : fseq (.inl (.x n))
      ((List.finRange 23).map (centreBlockAt centreSlots centreTargets)).flatten = [] := by
    rw [fseq_flatten, List.flatMap_map, List.flatMap_eq_nil_iff]
    intro c _
    exact fseq_centreBlockAt_x _ _ c n
  simp only [stageWithSourceOps, List.flatten_append, fseq_append,
    fseq_readBlocks_x, hfirst_eq, hrest_eq, fseq_outBlocks_x, hc,
    List.nil_append, List.append_assoc]

theorem stage_source_trace (F : FrameAssignment) (n : Nat) :
    fseq (.inl (.x n)) (stage F) =
      fseq (.inl (.x n)) (opBlocks (dagB.vNow planB) F.source).flatten ++
      fseq (.inl (.x n)) (opBlocks (dagB.vLate planB) F.source).flatten ++
      fseq (.inl (.x n))
        (opBlocks (dagB.vNow planB ++ dagB.vLate planB ++ dagB.opsFirst planB ++
          dagB.opsRest planB).reverse (fun _ => 1)).flatten := by
  have hfirst : ∀ op ∈ dagB.opsFirst planB, op.isSrc = false := by
    intro op ho
    exact dagB.sideB_isSrc op (List.mem_filter.mp ho).1
  have hrest : ∀ op ∈ dagB.opsRest planB, op.isSrc = false := by
    intro op ho
    exact dagB.sideB_isSrc op (List.mem_filter.mp ho).1
  change fseq (.inl (.x n))
      (stageWithSourceOps F (dagB.vNow planB) (dagB.vLate planB)
        (dagB.opsFirst planB) (dagB.opsRest planB)) = _
  exact fseq_stageWithSourceOps F n (dagB.vNow planB) (dagB.vLate planB)
    (dagB.opsFirst planB) (dagB.opsRest planB) hfirst hrest"""
source = source[:start] + new + source[end:]
path.write_text(source)
print("generic stage proof inserted; target theorem type text preserved")
