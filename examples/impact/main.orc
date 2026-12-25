sr = 48000
ksmps = 64
nchnls = 2
0dbfs = 1

chn_k "body", 1, 3, 60, 46, 78
chn_k "room", 1, 2, 0.858, 0.74, 0.89
chn_k "dust", 1, 2, 0.673, 0.21, 1.12
chn_k "air", 1, 2, 0.73, 0.2, 1.5
chn_k "mass", 1, 2, 1.045, 0.49, 1.24
chn_a "probe.dry", 2
chn_a "probe.wet", 2

chn_a "floor",3
chn_a "scatterL",3
chn_a "scatterR",3

; Acceleration toward the floor, with air squeezed out at the end.
instr 1
  kAir chnget "air"
  aNoise rand 1,.243
  kFreq expseg 1180,.12,688,.085,169
  aSoft butterbp aNoise,kFreq,kFreq*1.3
  aBright butterbp aNoise,2120,2100
  aRise transeg 0,.192,2,1,.043,-4,0
  aPan linseg .3,.19,0
  aWhoosh = kAir*aRise*(aSoft*.98+aBright*.102)
  chnmix aWhoosh*(1+aPan),"scatterL"
  chnmix aWhoosh*(1-aPan),"scatterR"
endin

; Rigid contacts. The floor has fixed modes, including one felt through the chest.
instr 2
  kBody chnget "body"
  kDust chnget "dust"
  kMass chnget "mass"
  aNoise rand 1,p6
  aCrack butterbp aNoise,1740*p5,2450
  aDull butterbp aNoise,435*p5,521
  aBass butterbp aNoise,121,123
  aHit transeg 0,.00054,1,1,.042,-5,0
  aDip transeg 0,.0013,2,1,.123,-5,0
  aQuake transeg 0,.004,1,1,.416,-4.1,0
  aStretch expseg 1.26,.021,1.03,.16,.973
  aSub poscil .68*aQuake,kBody*aStretch
  aBend poscil .25*aQuake,kBody*1.76,-1,.42
  aMass = kMass*(aSub+aBend+4.5*aBass*aQuake)
  aShock = 3.3*aDull*aDip + kDust*(3.6*aCrack*aHit)
  chnmix (aMass*p7+aShock)*p4,"floor"
endin

; Ringing steel edge. Inharmonic modes have independent decay rates.
instr 3
  aShape transeg 0,.0013,1,1,p3-.002,-4.8,0
  aVoice poscil p5*aShape, p4*54
  chnmix aVoice, "floor"
endin

; Little chips spray to either side and settle irregularly.
instr 4
  kDust chnget "dust"
  aNoise rand 1,p7
  aTick butterbp aNoise,p4,1740
  aChip poscil .3,p4*.85
  aHit transeg 0,.0003,1,1,p3-.001,-6,0
  aSound = (aTick*2.6+aChip)*aHit*p5*kDust
  chnmix aSound*(1-p6),"scatterL"
  chnmix aSound*(1+p6),"scatterR"
endin

; Cavities under the floor pick up the impact as a delayed rumble.
instr 5
  kMass chnget "mass"
  aFloor rand 1,.61
  aBase butterbp aFloor,84,56
  aShiver butterbp aFloor,132,47
  aRumble transeg 0,.072,1,1,.76,-3.98,0
  chnmix (aBase*3.67+aShiver*1.52)*aRumble*kMass,"floor"
endin

instr 99
  kRoom chnget "room"
  aFloor chnget "floor"
  aL chnget "scatterL"
  aR chnget "scatterR"
  aHP butterhp aFloor,28
  aDry = .812*tanh(aHP*1.2)
  aShaft butterlp aDry,2830
  aW1 delay aShaft,.046
  aW2 delay aShaft,.082
  aW3 delay aShaft,.167
  aW4 delay aShaft,.219
  aWall butterhp aDry,76
  aRevL,aRevR reverbsc aWall+.67*aL+.31*aW3,aWall+.67*aR+.3*aW4,kRoom,5390
  aEnd linseg 1,2.47,1,.73,0
  aWL = (.18*aW1+.136*aW4+.74*aRevL)*aEnd
  aWR = (.16*aW2+.157*aW3+.74*aRevR)*aEnd
  ; Include the air and chips in the dry stem. Both stems are post-gain.
  chnset .788*(aDry+.5*(aL+aR)),"probe.dry"
  chnset .394*(aWL+aWR),"probe.wet"
  outs .788*(aDry+aL+aWL),.788*(aDry+aR+aWR)
  chnclear "floor","scatterL","scatterR"
endin
