sr = 48000
ksmps = 64
nchnls = 1
0dbfs = 1

chn_a "voices", 3
chn_a "probe.dry", 2
chn_a "probe.wet", 2

instr 1
  aEnv linsegr 0, 0.005, 1, 0.040, 0
  aTone poscil 0.2 * aEnv, p4
  chnmix aTone, "voices"
endin

; Run after all voices, including during their releases and the delay tail.
instr 99
  aDry chnget "voices"
  aWet delay aDry, 0.080
  chnset aDry, "probe.dry"
  chnset aWet, "probe.wet"
  out aDry + 0.5 * aWet
  chnclear "voices"
endin
