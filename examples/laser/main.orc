sr = 48000
ksmps = 64
nchnls = 2
0dbfs = 1

chn_k "pitch", 1, 3, 1490, 900, 1900
chn_k "arc", 1, 2, 0.41, 0.18, 0.78
chn_k "plasma", 1, 2, 0.983, 0.32, 1.24
chn_k "pass", 1, 2, 0.625, 0.1, 0.85
chn_a "probe.dry", 2
chn_a "probe.wet", 2

; Breech springs into contact, then the arc strikes.
chn_a "center",3
chn_a "left",3
chn_a "right",3
instr 1
  aSpark rand 1, .524
  aTick butterbp aSpark, 2850, 4200
  aSwitch transeg 0,.0004,2,1,.018,-5,0
  aMetal poscil aSwitch,1947
  aFuel expseg 250,.012,1500,.009,2870
  aWhine poscil 1,aFuel
  aRise linseg 0,.014,1,.011,0
  chnmix .6*aTick*aSwitch+.086*aMetal+.074*aWhine*aRise,"center"
endin

instr 2
  kPitch chnget "pitch"
  kPlasma chnget "plasma"
  aTr expseg 1.74,.003,2.18,.017,.96,.045,.38,.115,.117,.166,.07
  aFreq = aTr*kPitch
  aDepth expseg 1,.026,.77,.066,.23,.22,.026
  aFM poscil aDepth*aFreq*kPlasma, 1.614*aFreq
  aCore poscil 1, aFreq+aFM
  aJet transeg 0,.001,1,1,.04,-2,.66,.132,-1,.20,.162,-3.5,0
  aSnap transeg 0,.0005,1,1,.067,-6,0
  aGas rand 1, .261
  aDust butterbp aGas,4200,4300
  aBody expseg 326,.009,147,.068,82,.04,65
  aBass poscil 1, aBody
  aKick transeg 0,.003,1,1,.109,-4,0
  aDry = .72*tanh(1.05*aCore*aJet+.78*aKick*aBass+1.22*aSnap*aDust)
  aShot butterlp aDry,13200
  chnmix aShot,"center"
endin

; Filtered crackle follows the ray in stereo.
instr 3
  kLevel chnget "arc"
  kFreq expseg 4600,.026,3100,.119,780,.21,364
  aHiss rand 1,.538
  aArc butterbp aHiss,kFreq,kFreq*.45
  aSpark butterbp aHiss,kFreq*1.69,kFreq*.16
  aBurn transeg 0,.026,1,1,.245,-2,.24,.187,-4,0
  aWake = (aArc*2.6+aSpark*1.4)*kLevel*aBurn
  aPan linseg .84,.094,.071,.382,.42
  aGhost delay aWake,.014
  chnmix aWake*aPan+.17*aGhost,"left"
  chnmix aWake*(1-aPan)-.11*aGhost,"right"
endin

; Doppler shift and a small bright flare at closest approach.
instr 4
  kPass chnget "pass"
  kPitch chnget "pitch"
  aSpin expseg 1.19,.061,1.00,.037,.426,.144,.185,.188,.173
  aWarp poscil .098,38
  aHigh = (2.27*aSpin+.055*aWarp)*kPitch
  aGleam poscil 1, aHigh
  aShard poscil 1, .503*aHigh
  aPuff rand 1,.139
  kNarrow expseg 5050,.056,3800,.049,1430,.177,734
  aDust butterbp aPuff, kNarrow, kNarrow*.48
  aCurve transeg 0,.064,1,1,.082,-1,.35,.239,-4,0
  aBias linseg .78,.036,.66,.067,.13,.236,.34
  aAir = kPass*aCurve*(.33*aGleam+.248*aShard+1.56*aDust)
  chnmix aAir*aBias,"left"
  chnmix aAir*(1-aBias),"right"
endin

instr 99
  aDry chnget "center"
  aL chnget "left"
  aR chnget "right"
  aLow butterlp aDry,4400
  aRefL delay aLow,.071
  aRefR delay aLow,.089
  aRoomL,aRoomR reverbsc aLow+aL+.34*aRefR,aLow+aR+.28*aRefL,.674,6090
  aFade linseg 1,.84,1,.25,0
  aWL = (.154*aRefL+.393*aRoomL)*aFade
  aWR = (.136*aRefR+.393*aRoomR)*aFade
  ; The two post-gain stems sum to the mono fold of the master.
  chnset .912*(aDry+.5*(aL+aR)),"probe.dry"
  chnset .456*(aWL+aWR),"probe.wet"
  outs .912*(aDry+aL+aWL),.912*(aDry+aR+aWR)
  chnclear "center","left","right"
endin
