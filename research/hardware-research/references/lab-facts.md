# Facts about this lab that reports got wrong

As of **2026-12-02**. Each line is here because a report got it wrong. Keep
the list short; this is not an inventory.

The inventory note (`Projects/HomeLab/Hardware/Server List.md` in the
vault) **wins** wherever it and this list disagree. Say so in the report
when that happens, so this file can be corrected.

- **The Tesla P100 cards have no usable video encoder for Plex.** The owner
  tried it and moved Plex to CPU transcoding. Do not infer encode support
  for any card from a support table alone; say what the table says and that
  it is untested here.
- **GPUs are passed to a Talos Linux VM that uses NVIDIA's standard driver
  extension.** A card that needs an unlock tool, patched firmware or a
  community driver is not usable there, whatever a listing says.
- **NVIDIA's 580 driver branch is the last for Maxwell, Pascal and Volta.**
  A V100-class card therefore has the same end date as a P100. It is not a
  longer-lived replacement.
- **"Supported" for a CPU means at least x86-64-v3 (AVX2).** Software here
  has already failed on older CPUs. The inventory note gives each CPU's
  level.
- **Chassis decide what fits.** The two 2U nodes are 12-bay Supermicro
  SC826 chassis: low-profile cards and 2U coolers only. The 4U SC847 is a
  disk shelf with no board. The 24-bay SC846 takes full-height cards.
- **Memory is the expensive part of any refresh.** Always price RAM
  separately, and say how much RAM a donor system includes (count, size and
  type of sticks) before comparing it with a bare board or chassis.
