sr = 48000
ksmps = 64
nchnls = 2
0dbfs = 1

chn_k "pitch", 1, 3, 1047, 880, 1220
chn_k "glint", 1, 2, 0.795, 0.4, 1.3
chn_k "bloom", 1, 2, 0.783, 0.3, 1.14
chn_a "probe.dry", 2
chn_a "probe.wet", 2

chn_a "glassL",3
chn_a "glassR",3

; The contact impulse excites a set of modes with unequal damping.
instr 1
  kPitch chnget "pitch"
  kGlint chnget "glint"
  kBloom chnget "bloom"
  aFocus transeg .981,.014,-4,1
  aEnv transeg 0,p6,2,1,p3-p6-.001,-4.45,0
  aVoice poscil p5*aEnv, kPitch*p4*aFocus,-1,p7
  if p9 == 1 then
    aVoice = aVoice*kGlint
  elseif p9 == 2 then
    aVoice = aVoice*kBloom
  endif
  chnmix aVoice*(1-p8),"glassL"
  chnmix aVoice*(1+p8),"glassR"
endin

instr 2
  kGlint chnget "glint"
  aBrush rand 1,.16
  aContact butterbp aBrush,5790,4620
  aClick transeg 0,.0005,2,1,.012,-6,0
  chnmix aContact*aClick*kGlint*.385,"glassL"
  chnmix aContact*aClick*kGlint*.385,"glassR"
endin

instr 99
  aL chnget "glassL"
  aR chnget "glassR"
  aPreL delay aL, .014
  aPreR delay aR, .017
  aWL, aWR reverbsc aPreL,aPreR,.601,8170
  aEnd linseg .29,.575,.29,.201,0
  chnset (aL+aR)*.5,"probe.dry"
  chnset (aWL+aWR)*aEnd*.5,"probe.wet"
  outs aL+aWL*aEnd,aR+aWR*aEnd
  chnclear "glassL","glassR"
endin
