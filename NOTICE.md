# Third-party notices

The original ggsynth code, documentation, skill and example patches are available
under the [MIT License](LICENSE). Third-party software retains its own licenses.

## Csound

ggsynth uses the Csound Library (Copyright (C) Csound Developers 2024).
The library and its use are covered by the GNU Lesser General Public License,
version 2.1 or, at your option, any later version. See the enclosed
[LGPL 2.1](licenses/LGPL-2.1.txt) and the
[upstream license notice](https://github.com/csound/csound/blob/7.0.0/include/csound.h).

ggsynth loads a separately installed shared library at run time. Neither the
library nor its plugins are included. You may replace the library with an
interface-compatible build by setting `GGSYNTH_CSOUND_LIB` to its absolute
path and `OPCODE7DIR64` to the matching plugin directory. This release checks
for API version 7000 and double-precision samples. The CI download checksums
apply only to the reference test installations. See the
[Csound 7.0.0 sources](https://github.com/csound/csound/tree/7.0.0).

## Other dependencies

Python dependencies are installed separately. Consult their distributions
for license texts, including those for native libraries in third-party wheels.
For example, [SoundFile](https://github.com/bastibe/python-soundfile) wheels may
include [libsndfile](https://github.com/libsndfile/libsndfile/blob/master/COPYING).
If you redistribute dependencies, review their individual license, notice
and source distribution requirements.
