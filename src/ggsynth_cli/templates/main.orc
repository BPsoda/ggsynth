sr = 48000
ksmps = 64
nchnls = 1
0dbfs = 1
chn_k "freq", 1, 3, 440, 110, 1760
chn_k "level", 1, 2, 0.5, 0, 1
chn_a "probe.dry", 2

instr 1
  kFreq chnget "freq"
  kLevel chnget "level"
  aEnv linsegr 0, 0.005, 1, 0.04, 0
  aDry poscil kLevel * aEnv, kFreq
  chnset aDry, "probe.dry"
  out aDry
endin
