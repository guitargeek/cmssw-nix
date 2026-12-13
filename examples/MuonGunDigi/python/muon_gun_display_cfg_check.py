# The event display, without a screen: cmsShow draws the events of
# python/muon_gun_display_cfg.py into image files, and this looks at them.
#
# cmsShow has no batch mode, but it saves every view of every event it draws
# when asked (--auto-save-all-views) and steps through a file on its own
# (--play). It needs an X server and OpenGL for that: a virtual one
# (xvfb-run) where there is one, so that no window appears and the picture
# does not depend on the desktop, and the screen of the session otherwise.
# `nix flake check` provides the virtual server and Mesa's software OpenGL
# and insists on the display being tried (CMSSW_EXAMPLE_DISPLAY_REQUIRED);
# run by hand in a shell with neither, this says so and stops.
#
# What it checks: that the events file has the muons, that cmsShow starts,
# reads the geometry and the events and draws its views of each event, that
# no picture is empty, and that the pictures of the two projections change
# from one event to the next - which they only do when the event is in
# them, the detector being the same in all. The tracks are drawn in the
# middle of a projection, as far as the tracker goes; that the rho-phi
# pictures also differ away from the middle says that the segments in the
# muon chambers are drawn, a collection of another kind.
import glob
import os
import re
import shutil
import subprocess
import sys
import time

import ROOT

ROOT.gROOT.SetBatch(True)

f = ROOT.TFile.Open("muon_gun_display.root")
assert f and not f.IsZombie(), "muon_gun_display.root missing or unreadable"
events = f.Get("Events")
assert events and events.GetEntries() > 0, "no events in muon_gun_display.root"
n_events = events.GetEntries()
branches = [b.GetName() for b in events.GetListOfBranches()]
assert any(b.startswith("recoTracks_standAloneMuons_") for b in branches), \
    "no standalone muon tracks in muon_gun_display.root: %s" % branches
f.Close()

cmsshow = os.path.join(os.environ["CMSSW_BASE"], "bin", "cmsShow.exe")
if not os.path.exists(cmsshow):
    print("this release has no event display (no cmsShow.exe): %d events written, not drawn" % n_events)
    sys.exit(0)

geometry = ROOT.TFile.Open("cmsRecoGeom-muongun.root")
assert geometry and not geometry.IsZombie(), "cmsRecoGeom-muongun.root missing or unreadable"
id_to_geo = geometry.Get("idToGeo")
assert id_to_geo and id_to_geo.GetEntries() > 10000, "the geometry file has no detector elements"
print("geometry: %d detector elements" % id_to_geo.GetEntries())
geometry.Close()

# What a user starts is cmsShow, a script that starts cmsShow.exe from next
# to itself. Without an X server that ends at once, on cmsShow.exe saying
# so - which is as far as the script is followed here: it does not hand
# over to cmsShow.exe but waits for it, so stopping the display below would
# stop the script and leave the display running.
wrapper = shutil.which("cmsShow")
assert wrapper, "cmsShow is not on PATH"
no_screen = dict(os.environ)
no_screen.pop("DISPLAY", None)
started = subprocess.run([wrapper, "muon_gun_display.root"], env=no_screen, capture_output=True,
                         text=True, timeout=300)
said = started.stdout + started.stderr
assert "Starting cmsShow" in said and "Display is not set" in said, \
    "cmsShow (the script) did not get to start cmsShow.exe:\n" + said[-2000:]
# (the script keeps what a failed cmsShow.exe printed, for the user to send
# to the developers: <name>.txt, beside the empty <name> that mktemp made)
for report in re.findall(r"/tmp/cmsshow-crash-report-\w+\.txt", said):
    for left in (report, report[:-len(".txt")]):
        if os.path.exists(left):
            os.remove(left)

required = bool(os.environ.get("CMSSW_EXAMPLE_DISPLAY_REQUIRED"))
xvfb = shutil.which("xvfb-run")
if xvfb:
    prefix = [xvfb, "-a", "-s", "-screen 0 1600x1200x24"]
elif os.environ.get("DISPLAY"):
    prefix = []
else:
    assert not required, "no X server to draw on: neither xvfb-run nor DISPLAY"
    print("no X server to draw on (neither xvfb-run nor DISPLAY): %d events written, not drawn" % n_events)
    sys.exit(0)

# The release's configuration for RECO files, with the standalone muons as
# its tracks: the tracker's (generalTracks) are not in this file.
reco_fwc = os.path.join(os.environ["CMSSW_BASE"], "src", "Fireworks", "Core", "macros", "reco.fwc")
with open(reco_fwc) as src:
    config = src.read()
assert "<string>generalTracks</string>" in config, "reco.fwc has no generalTracks item any more"
with open("muon_gun_display.fwc", "w") as out:
    out.write(config.replace("<string>generalTracks</string>", "<string>standAloneMuons</string>"))

shots = "muon_gun_display_views"
shutil.rmtree(shots, ignore_errors=True)
os.mkdir(shots)


def event_of(picture):
    # event_<run>_<event>_<lumi>_<view>.png
    run, event, lumi = os.path.basename(picture).split("_")[1:4]
    return int(run), int(lumi), int(event)


def events_drawn():
    return {event_of(p) for p in glob.glob(shots + "/event_*.png")}


# cmsShow saves the views from the second event on and stays at the last one,
# running: it is stopped once it has begun a fourth saved event, whose
# pictures may then be incomplete, or when it gives up on its own.
wanted_events = 3
assert n_events >= wanted_events + 2, "%d events are too few to see %d drawn" % (n_events, wanted_events)
command = prefix + [cmsshow, "-g", "cmsRecoGeom-muongun.root", "-c", "muon_gun_display.fwc",
                    "--auto-save-all-views", shots + "/event_", "--auto-save-height", "700",
                    "--play", "1", "muon_gun_display.root"]
print(" ".join(command))
log = open("muon_gun_display_cmsshow.log", "w")
display = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)

deadline = time.time() + 600
while time.time() < deadline and display.poll() is None and len(events_drawn()) <= wanted_events:
    time.sleep(1)
exited = display.poll()
if exited is None:
    display.terminate()
    try:
        display.wait(30)
    except subprocess.TimeoutExpired:
        display.kill()
log.close()
with open("muon_gun_display_cmsshow.log") as shown:
    output = shown.read()
print(output[-3000:])
assert exited is None, "cmsShow ended on its own, with status %s" % exited
assert "is left out" not in output, "cmsShow has no class for a collection of its own configuration"

drawn = sorted(events_drawn())
assert len(drawn) > wanted_events, \
    "cmsShow drew %d events in ten minutes, of %d wanted" % (len(drawn), wanted_events)
complete = drawn[:-1]

def away_from_the_tracker(argb, width, height):
    # the tracker is a circle of a sixth of the rho-phi picture's width
    # around its middle
    x0, y0, r2 = width / 2, height / 2, (0.3 * min(width, height)) ** 2
    return tuple(argb[y * width + x] for y in range(height) for x in range(width)
                 if (x - x0) ** 2 + (y - y0) ** 2 > r2)


views = {}   # view -> the pictures of the complete events, as pixels
chambers = []   # the rho-phi pictures of the complete events, without their middle
for picture in sorted(glob.glob(shots + "/event_*.png")):
    if event_of(picture) not in complete:
        continue
    image = ROOT.TImage.Open(picture)
    assert image and image.IsValid(), "unreadable picture %s" % picture
    width, height = image.GetWidth(), image.GetHeight()
    argb = image.GetArgbArray()
    pixels = tuple(argb[i] for i in range(0, width * height, 7))
    colours = len(set(pixels))
    print("%s: %dx%d, %d colours" % (picture, width, height, colours))
    assert width > 100 and height > 100, "%s is %dx%d" % (picture, width, height)
    assert colours > 10, "%s is blank: %d colours" % (picture, colours)
    view = os.path.basename(picture)[:-len(".png")].split("_")[4]
    views.setdefault(view, []).append(pixels)
    if view == "RhoPhi":
        chambers.append(away_from_the_tracker(argb, width, height))

for view in ("RhoPhi", "RhoZ"):
    assert view in views, "cmsShow saved no %s view, only %s" % (view, sorted(views))
    assert len(views[view]) == len(complete), "%d %s pictures of %d events" % (len(views[view]), view, len(complete))
    assert len(set(views[view])) == len(complete), \
        "the %s pictures of different events are the same: the event is not in them" % view
assert len(set(chambers)) == len(complete), \
    "the rho-phi pictures of different events are the same outside the tracker: no segments in the muon chambers"
print("cmsShow drew %d events in %d views each: %s" % (len(complete), len(views), ", ".join(sorted(views))))
