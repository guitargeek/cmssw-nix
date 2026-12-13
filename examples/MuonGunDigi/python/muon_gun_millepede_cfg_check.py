# The records python/muon_gun_millepede_cfg.py wrote for pede, read back.
#
# A Millepede binary file is a sequence of records, one per track: a length,
# that many numbers and that many integer labels. Within a record every
# measurement is
#
#   label 0   the residual
#   labels    the track's own parameters it depends on, with the derivatives
#   label 0   its uncertainty
#   labels    the alignment parameters it depends on, with the derivatives
#
# A hit comes with the labels of its module's alignment parameters. General
# Broken Lines adds, between the hits, the scattering in the material as
# measurements of their own: a kink of zero with the expected scattering
# angle as its uncertainty, and no alignment parameter.
#
# Checked: that there is a record for the muons the tracking job finds,
# that each has the hits of a whole track, on modules that are to be
# aligned, and that the residuals are of the size of their uncertainties -
# which they are if the refit goes through the hits, in a detector that is
# where the reconstruction thinks it is.
import glob
import os
import statistics
import struct
import sys

if not glob.glob(os.path.join(os.environ["CMSSW_BASE"], "lib",
                              "pluginAlignmentMillePedeAlignmentAlgorithmPlugins.*")):
    print("this release has no Millepede alignment: no records to read")
    sys.exit(0)

with open("muon_gun_mille.dat", "rb") as f:
    data = f.read()

records = []
position = 0
while position < len(data):
    (length,) = struct.unpack_from("<i", data, position)
    position += 4
    # twice the number of words; negative where the numbers are doubles
    words = abs(length) // 2
    real = "d" if length < 0 else "f"
    values = struct.unpack_from("<%d%s" % (words, real), data, position)
    position += words * struct.calcsize(real)
    labels = struct.unpack_from("<%di" % words, data, position)
    position += 4 * words
    records.append((values, labels))
assert position == len(data), "muon_gun_mille.dat does not end with a record"

hits = []          # (residual, uncertainty) of the measurements with alignment parameters
scatterers = []    # ... of those without
modules = set()
hits_per_track = []
for values, labels in records:
    n_hits = 0
    i = 1   # the first word of a record is empty
    while i < len(labels):
        assert labels[i] == 0, "a measurement does not start with its residual"
        residual = values[i]
        i += 1
        while labels[i] != 0:   # the track's parameters
            i += 1
        uncertainty = values[i]
        i += 1
        alignment_parameters = []
        while i < len(labels) and labels[i] != 0:
            alignment_parameters.append(labels[i])
            i += 1
        assert uncertainty > 0, "a measurement without uncertainty"
        if alignment_parameters:
            hits.append((residual, uncertainty))
            n_hits += 1
            # the parameters of a module are numbered from its label, in twenties
            modules.add((alignment_parameters[0] - 1) // 20)
        else:
            scatterers.append((residual, uncertainty))
    hits_per_track.append(n_hits)

median_residual = statistics.median(abs(r) for r, s in hits)
median_pull = statistics.median(abs(r) / s for r, s in hits)
print("%d tracks, %d hit measurements on %d modules (%d to %d per track), %d scatterers"
      % (len(records), len(hits), len(modules), min(hits_per_track), max(hits_per_track), len(scatterers)))
print("residuals: median %.0f um, median |residual| / uncertainty = %.2f"
      % (1e4 * median_residual, median_pull))

# Twenty muons are generated and the tracking job asks for 80% of them.
assert 16 <= len(records) <= 20, "%d tracks in muon_gun_mille.dat, of 20 muons" % len(records)
# A muon crosses four pixel layers, which measure two coordinates each, and
# ten strip layers, four of them double: 22 measurements, more where modules
# overlap. Measured: 22 to 26.
assert min(hits_per_track) >= 12, "a track with %d hit measurements" % min(hits_per_track)
assert len(modules) > 10 * len(records), "the hits are on %d modules only" % len(modules)
assert scatterers, "no scattering between the hits: not a broken-lines trajectory"
assert all(r == 0 for r, s in scatterers), "a scatterer that is not a kink of zero"
# For Gaussian residuals with the right uncertainties the median is 0.67.
# Measured: 0.76, at a median residual of 18 um.
assert 0.4 < median_pull < 1.2, "median |residual| / uncertainty = %.2f" % median_pull
assert median_residual < 50e-4, "median residual %.0f um" % (1e4 * median_residual)

import ROOT  # noqa: E402

ROOT.gROOT.SetBatch(True)
tree_file = ROOT.TFile.Open("muon_gun_mille_tree.root")
assert tree_file and not tree_file.IsZombie(), "muon_gun_mille_tree.root missing or unreadable"
positions = tree_file.Get("AlignablesOrgPos_0")
assert positions and positions.GetEntries() > 10000, "no modules in muon_gun_mille_tree.root"
print("%d alignables in muon_gun_mille_tree.root" % positions.GetEntries())
tree_file.Close()
