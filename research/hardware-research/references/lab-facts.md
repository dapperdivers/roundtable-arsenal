# Facts about this lab that reports got wrong

As of **2026-12-02**. Each line is here because a report, or a note a report relied on, got it wrong. Keep
the list short; this is not an inventory.

The inventory note (`Projects/HomeLab/Hardware/Server List.md` in the
vault) **wins** wherever it and this list disagree. Say so in the report
when that happens, so this file can be corrected.

- **The Tesla P100 cards do encode video.** Tested here on 2026-12-02:
  ffmpeg `h264_nvenc` and `hevc_nvenc` ran at 1080p on a P100, and a
  hardware decode into a hardware encode worked. NVIDIA's support matrix
  agrees. An earlier belief that the card has no encoder (Plex was moved to
  CPU transcoding on it in June 2026) was a misdiagnosis that reports then
  repeated; the cause of that Plex failure is unknown and Plex on the GPU
  has not been retried. The lesson for reports: a support table and a test
  on the owner's hardware are both evidence, an old note saying "it does
  not work" is a diagnosis. Say which of the three a claim rests on.
- **GPUs are passed to a Talos Linux VM that uses NVIDIA's standard driver
  extension.** A card that needs an unlock tool, patched firmware or a
  community driver is not usable there, whatever a listing says.
- **NVIDIA's 580 driver branch is the last for Maxwell, Pascal and Volta**
  (NVIDIA's deprecation schedule, seen quoted in press coverage; its
  data-centre driver page, read 2026-12-02, gives R580 an end of life of
  June 2028). A V100-class card therefore has the same end date as a P100.
  It is not a longer-lived replacement.
- **"Supported" for a CPU means at least x86-64-v3 (AVX2).** Software here
  has already failed on older CPUs. The inventory note gives each CPU's
  level.
- **Chassis decide what fits.** The two 2U nodes are 12-bay Supermicro
  SC826 chassis: low-profile cards and 2U coolers only. The 4U SC847 is a
  disk shelf with no board. The 24-bay SC846 takes full-height cards.
- **Memory is the expensive part of any refresh.** Always price RAM
  separately, and say how much RAM a donor system includes (count, size and
  type of sticks) before comparing it with a bare board or chassis.
