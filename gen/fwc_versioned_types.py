"""Name the item types of the event display's configurations as the release's
dictionaries do.

    python3 gen/fwc_versioned_types.py <lib directory> <file.fwc> ...

A cmsShow configuration (.fwc) lists the collections to draw by C++ type, and
the ones Fireworks ships (reco.fwc, aod.fwc, miniaod.fwc, which cmsShow picks
by itself for a file, and twenty more) still say std::vector<reco::Track>.
Since the data formats moved into versioned namespaces that is an alias, of
std::vector<reco::io_v1::Track>, and ROOT finds a class for a name only
through the rootmap files, which have the class and not the alias: cmsShow
gets no class for any item of its own configurations.

So the types are rewritten, in place, to what the rootmap files of <lib
directory> have: a type is replaced by the dictionary class that is the same
name with the version namespaces left out. A type without such a class stays
as it is (a class that is not versioned, or one this build does not have).

One kind of collection changed more than its namespace: the hits and segments
of the muon detectors, which were an edm::RangeMap of an edm::OwnVector by
detector and are an edm::IdToHitRange<Id, T> now (DTRecSegment4DCollection
and the like). The old class still has a dictionary, but no module produces
it, so cmsShow would start and draw none of them: where the rootmap files
have the new collection of the same detector and object, that is the type.

Prints what it did per file. Running it again changes nothing.
"""
import glob
import html
import os
import re
import sys

VERSION_NAMESPACE = re.compile(r"\bio_v(\d+)::")
# (of an unversioned name:) the muon detectors' former collection type
RANGE_MAP = re.compile(r"^edm::RangeMap<([\w:]+),edm::OwnVector<([\w:]+),edm::ClonePolicy<\2>>,edm::ClonePolicy<\2>>$")
ITEM_TYPE = re.compile(r'(<config name="type" version="0">\s*<string>)(.*?)(</string>)', re.DOTALL)


def unversioned(name):
    """The key two spellings of a type share: no version namespaces, no std::
    (ROOT writes vector<T> and std::vector<T> alike), no blanks."""
    name = VERSION_NAMESPACE.sub("", name)
    name = re.sub(r"\bstd::", "", name)
    return re.sub(r"\s+", "", name)


def dictionary_classes(libdir):
    """unversioned name -> the versioned class of that name in the rootmaps."""
    classes = {}
    for rootmap in sorted(glob.glob(os.path.join(libdir, "*.rootmap"))):
        with open(rootmap) as f:
            for line in f:
                kind, _, name = line.strip().partition(" ")
                if kind not in ("class", "struct"):
                    continue
                versions = [int(v) for v in VERSION_NAMESPACE.findall(name)]
                if not versions:
                    continue
                # the newest version of a class, and of its spellings the
                # one with every versioned class in its namespace and std::
                rank = (max(versions), len(versions), "std::" in name)
                key = unversioned(name)
                if key not in classes or rank > classes[key][0]:
                    classes[key] = (rank, name)
    return {key: name for key, (rank, name) in classes.items()}


def current_type(name, classes):
    """The dictionary class for the type a configuration names, or the name."""
    key = unversioned(name)
    former = RANGE_MAP.match(key)
    if former:
        moved = "edm::IdToHitRange<%s,%s>" % former.groups()
        if moved in classes:
            return classes[moved]
    return classes.get(key, name)


def main():
    libdir, files = sys.argv[1], sys.argv[2:]
    classes = dictionary_classes(libdir)
    if not classes:
        sys.exit("fwc_versioned_types: no versioned class in the rootmap files of " + libdir)
    for path in files:
        renamed = set()

        def versioned(match):
            name = html.unescape(match.group(2))
            new = current_type(name, classes)
            if new == name:
                return match.group(0)
            renamed.add(name)
            return match.group(1) + html.escape(new, quote=False) + match.group(3)

        with open(path) as f:
            text = f.read()
        new_text = ITEM_TYPE.sub(versioned, text)
        if new_text != text:
            with open(path, "w") as f:
                f.write(new_text)
        print("%s: %d item types renamed" % (path, len(renamed)))


if __name__ == "__main__":
    main()
