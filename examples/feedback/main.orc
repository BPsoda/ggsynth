sr = 48000
ksmps = 64
nchnls = 1
0dbfs = 1

chn_k "gain", 1, 2, 0.5, -0.95, 0.95

; The previous local block is exactly one sample.
opcode SampleFeedback, a, ak
  setksmps 1
  aIn, kGain xin
  aState init 0
  aState = aIn + kGain * aState
  xout aState
endop

instr 1
  kGain chnget "gain"
  aPulse mpulse 0.5, 0
  aDecay SampleFeedback aPulse, kGain
  out aDecay
endin
