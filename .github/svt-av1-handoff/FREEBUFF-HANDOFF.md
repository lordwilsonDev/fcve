# Freebuff handoff for the SVT-AV1 all-intra patch

Give Freebuff this file and the companion source distribution, `SVT-AV1-All-Intra-Patch-1.0.0.zip`. Keep the source distribution as the known-good baseline. The companion harness tests the outputs of separately built unmodified and patched encoders.

## Paste this into Freebuff

> Continue testing the BlackSwanLabz SVT-AV1 all-intra patch. Read this handoff, verify the distribution ZIP's SHA256SUMS after extracting it, and follow its README to build upstream revision `997cac9ccb55ca91e763019df61d89e5981a490e` and the same revision with the packaged patch. Run the distribution's verification script before the image suite.
>
> Run the six built-in image types with three paired trials at 120 frames each. Then repeat a boundary test at seven frames. Add my approved photos, screenshots, or artwork with `--image` if I provide them. Keep files and their results local unless I approve sharing them. Use a fresh output directory for every run.
>
> Before each timed encode, run the chaos controls. If any broken control is accepted or the intact control fails, stop the benchmark and fix the test gate before trusting new timings. Time the encoder only. Verify frame count, complete decoding, exact bitstream equivalence, and decoded-frame equivalence afterward. Alternate encoder order. Keep original failures and report median and range for each image and encoder. Compare x86-64 with ARM64 as separate environments. Keep compiler, preset, input, and parallelism equal within each pair.
>
> After each round, use the questions below to pick one justified improvement. Write down what would falsify it, make one change, and rerun the original failure plus the passing control. Add a permanent reproducible case for each confirmed defect. Never replace a failing log with a later pass. Ask me only where my answer changes the work. Do not make an upstream submission or publish media without my instruction.

## Run

Requires Linux with FFmpeg and AV1 decoding support, Python 3.11 or newer, and the two SVT-AV1 executables built from the companion distribution.

```sh
python3 chaos_images.py \
  --upstream /path/to/upstream-bin/SvtAv1EncApp \
  --candidate /path/to/patched-bin/SvtAv1EncApp \
  --out evidence/image-suite-001 --repeat 3 --frames 120
```

Run again with a new output path and `--frames 7` to cross the old scheduling cutoff. Add `--image /path/to/approved-photo.png` for each additional still. The test repeats each normalized 720p still. Moving footage, native-resolution tests, color accuracy, audio timing, and physical memory caps need separate experiments.

Every timed encoder invocation is preceded by five negative controls and one intact control. The negatives cover missing output, a truncated bitstream, valid output with the wrong frame count, valid output with the wrong pixels, and a watchdog timeout. These controls test the verification harness. The valid-image cases exercise the encoder itself. The JSONL separates successful checks, measured runs and failures. Wall times include encoder startup and output writing. Fixture generation, chaos checks and decoding run outside the measurement window.

## Before each run, ask yourself

1. What assumption am I testing, and what observable result would prove it wrong?
2. Could both builds pass because I accidentally used the same binary, input, cached output, or command? What fingerprint or control rules that out?
3. What can be wrong even if the process exits zero? Test the opposite on purpose before trusting the run.
4. Which image type or condition could change the conclusion? What is the smallest new fixture that would expose it?
5. Are the timings comparable? Check input bytes, settings, hardware limits, order, and what the timer includes.

## After each run, ask yourself again

1. What broke first? Can I distinguish the encoder, decoder, watchdog, or my own test logic?
2. What is the smallest repeatable case that fails? Which passing control shows the test still works?
3. Could my fix merely make the test easier to pass? Re-run the original failure and an independent negative before accepting it.
4. Which failure can become a lasting regression test? Save its input identity, expected outcome, first failing run, and validating run.
5. What remains unknown? Is there one new test that would materially reduce that uncertainty? Name it and why. Stop expanding when the next test adds little evidence.

## Questions to ask me when the answer matters

- What kind of content should represent our real workload? Pick examples such as photographs, screenshots, illustrations, text-heavy graphics, or noisy low-light images. Which files are approved for local testing or sharing?
- What device and operating system matter most? What memory budget and turnaround do we need on that device?
- What should “five seconds” measure? Encoder only, from prepared inputs through muxing, or through full post-render verification?
- Is byte-for-byte agreement the requirement for this use case? If an intentional format or quality change is in scope later, what fidelity check replaces it?
- If one device or image type fails, should we narrow supported scope, fix it before release, or collect evidence for an upstream review?

After I answer, restate the testable requirement in one sentence, say what evidence could invalidate it, and ask the next question only if my answer would change a decision.

## Known baseline

The package previously passed 20 stress comparisons on x86-64 and ARM64. The x86-64 260 MiB video test passed three times with the patch while upstream ran out of memory three times. At the same cap, both failed on ARM64. Those are measured results for that fixture, not a universal limit. The patch scope is all-intra at parallelism level 2 with AVIF and reconstruction output disabled.

- [Stress matrix](https://github.com/lordwilsonDev/fcve/actions/runs/51679546859)
- [Resource-limit run](https://github.com/lordwilsonDev/fcve/actions/runs/51680822282)
