"""Generate CMakeLists.txt files for (a subset of) CMSSW from its scram BuildFile.xml files.

Adapted from the Arch Linux packaging attempt (PKGBUILDs/cmssw/cmssw_cmake.py) for
the nix build:

  * all <iftool> blocks are dropped (no CUDA/ROCm builds),
  * test/ directories are skipped entirely,
  * plugins/ directories can be disabled per subsystem or package ("no_plugins"),
  * bin/ directories are only built for packages listed under the top-level
    "bins" config key,
  * multi-header LCG dictionaries declared via LCG_DICT_HEADER are handled
    correctly instead of being collapsed to classes.h.
"""

import glob
import os
import re
import xml.etree.ElementTree as ET
from collections import defaultdict


class CMakeLists(object):
    def __init__(self):
        self._txt = []
        self._target_started = False

    def add_subdirs(self, directories):
        def add_with_guard(directory, guard):
            self._txt += [f"if({guard})", f"    add_subdirectory({directory})", "endif()"]

        for d in directories:
            if d == "bin":
                add_with_guard(d, "CMSSW_BUILD_BIN")
            elif d == "plugins":
                add_with_guard(d, "CMSSW_BUILD_PLUGINS")
            elif d == "test":
                add_with_guard(d, "CMSSW_BUILD_TEST")
            else:
                self._txt += [f"add_subdirectory({d})"]

        return self

    def __iadd__(self, rhs):
        self._txt += rhs
        return self

    def add_interface_library(self):
        if self._target_started:
            raise RuntimeError("CMakeLists object already has an added target, fill it's name first!")

        self._txt += [
            "add_library(<target>)",
        ]
        self._target_started = True

    def add_library(self, source_files):
        if self._target_started:
            raise RuntimeError("CMakeLists object already has an added target, fill it's name first!")

        self._txt += [
            "add_library(<target> SHARED " + " ".join(source_files) + ")",
            "set_target_properties(<target> PROPERTIES LIBRARY_OUTPUT_DIRECTORY ${PROJECT_BINARY_DIR}/lib)",
            "install(TARGETS <target> LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR} OPTIONAL)",
        ]
        self._target_started = True

    def add_executable(self, source_files):
        if self._target_started:
            raise RuntimeError("CMakeLists object already has an added target, fill it's name first!")

        self._txt += [
            "add_executable(<target> " + " ".join(source_files) + ")",
            "set_target_properties(<target> PROPERTIES RUNTIME_OUTPUT_DIRECTORY ${PROJECT_BINARY_DIR}/bin)",
            "install(TARGETS <target> DESTINATION ${CMAKE_INSTALL_BINDIR} OPTIONAL)",
        ]
        self._target_started = True

    def fill_target(self, target):
        self._txt = list(map(lambda l: l.replace("<target>", target), self._txt))
        self._target_started = False

    def write(self, path):
        self._path = os.path.join(os.getcwd(), path)

        text = self._txt
        if type(text) == list:
            text = "\n".join(text)

        if "<target>" in text:
            raise RuntimeError("There are still <target> placeholders in the CMake file " + path)

        filename = os.path.join(self._path, "CMakeLists.txt")
        if not os.path.exists(filename):
            with open(filename, "w") as f:
                f.write(text)
        with open(filename, "r") as f:
            old_text = f.read()
        if old_text != text:
            with open(filename, "w") as f:
                f.write(text)


def name(elem):
    if not elem.get("name") is None:
        return elem.get("name")
    return elem.get("Name")


def load_config(config_file):
    import yaml

    with open(config_file, "r") as f:
        config = yaml.safe_load(f)

    for subsystem, subsystem_config in config["subsystems"].items():
        if subsystem_config is not None:
            if "whitelist" in subsystem_config and "blacklist" in subsystem_config:
                raise ValueError("Package config can't contain blacklist and whitelist at the same time.")
        else:
            config["subsystems"][subsystem] = {}

    config.setdefault("bins", [])
    config.setdefault("heavy", [])

    return config


# The scram tools the BuildFiles <use>, each with a package that uses it:
# gen/CMakeLists.txt has to define <tool>_LIBRARIES or
# <tool>_INCLUDE_DIRECTORIES for every one of them. An undefined one expands
# to nothing, and the dependency would silently vanish from the build.
used_tools = {}


def cmake_dependency_lines(dependency):
    # deal with local cmssw deps
    if "/" in dependency:
        return ["", "target_link_libraries(<target> " + dependency.replace("/", "") + ")"]

    if dependency.endswith("-flag"):
        # scram's flag tools: compile options for this target only
        return ["target_compile_options(<target> PRIVATE ${" + dependency + "_FLAGS})"]

    cmake = ["target_include_directories(<target> PUBLIC ${" + dependency + "_INCLUDE_DIRECTORIES})"]
    cmake += ["target_link_libraries(<target> ${" + dependency + "_LIBRARIES})"]

    return cmake


# The source files scram compiles by default: C++, and Fortran, which a
# build without a Fortran compiler does not have (gen/prepare removes the
# Fortran sources from its tree).
SOURCE_EXTENSIONS = ["cc", "cxx", "cpp", "f", "F", "f77", "F77", "f90", "F90"]


# The alpaka backend this build has: the serial one, the CPU. scram builds a
# library flagged ALPAKA_BACKENDS once per backend, as <library><Backend>
# (SerialSync, CudaAsync, ...), with the backend's ALPAKA_ACC_* define,
# which selects the namespace its modules register in
# (alpaka_serial_sync::); <use name="X"/> then also links X's library for
# the same backend, if X has one.
ALPAKA_BACKEND = "serial"
ALPAKA_SUFFIX = "SerialSync"
ALPAKA_DEFINE = "ALPAKA_ACC_CPU_B_SEQ_T_SEQ_ENABLED"


def alpaka_backend_selected(value):
    """Whether an ALPAKA_BACKENDS flag value ("1", "!serial", "cuda rocm")
    includes the serial backend."""
    value = value.strip()
    if value == "1":
        return True
    if value.startswith("!"):
        return ALPAKA_BACKEND not in value[1:].split()
    return ALPAKA_BACKEND in value.split()


def source_only(elem):
    """A <use source_only="1"/> (or "true") needs the package's headers, not
    its library."""
    return elem.get("source_only") in ("1", "true")


def for_this_target(elem, backend):
    """A <use for="alpaka/<backend>"/> belongs to that backend's library only."""
    f = elem.get("for")
    if f is None or not f.startswith("alpaka/"):
        return True
    return backend is not None and f == "alpaka/" + backend


# The pool of heavy compilations (JOB_POOLS in gen/CMakeLists.txt, sized by
# memory): the alpaka targets, and the targets of what the configuration
# lists as heavy, a subsystem or a Subsystem/Package. An entry no target is
# in is an error, as a list that has gone stale would be.
HEAVY_POOL_LINE = "set_property(TARGET <target> PROPERTY JOB_POOL_COMPILE heavy)"
heavy_packages = set()
heavy_packages_used = set()


def heavy_pool_lines(root):
    parts = os.path.normpath(root).split(os.sep)
    entries = heavy_packages & {parts[0], "/".join(parts[:2])}
    heavy_packages_used.update(entries)
    return [HEAVY_POOL_LINE] if entries else []


def alpaka_backend_lines():
    """The backend define of an alpaka target, and its place in the pool of
    heavy compilations."""
    return ["target_compile_definitions(<target> PRIVATE " + ALPAKA_DEFINE + ")",
            HEAVY_POOL_LINE]


def alpaka_dependency_lines(dependency):
    if "/" not in dependency:
        return []
    return ["target_link_libraries(<target> $<TARGET_NAME_IF_EXISTS:" + dependency.replace("/", "") + ALPAKA_SUFFIX + ">)"]


# A BuildFile's own compiler and linker flags, as scram applies them to its
# products:
#
#   CXXFLAGS      go to the compilations. A few are what the code is written
#                 for: -DUSEHYBRID selects the hybrid algorithm of the
#                 Phase-2 L1 track finder (L1Trigger/TrackFindingTracklet
#                 fits with its own chi2 fit and removes duplicates
#                 differently without), -ffp-contract=off keeps the Kalman
#                 fitters, compiled -Ofast, from fusing multiplications and
#                 additions on machines that can, -fopenmp-simd is what
#                 turns mkFit's "#pragma omp simd" into vector code. Most
#                 of the rest say how to optimise. Not passed on: -l (a
#                 library; the link line has it from the tools), -g, -std,
#                 which is the release's, and the warning options. Those
#                 are there for scram's -Wall and -Werror=..., which this
#                 build does not have, and one of them is an error here:
#                 -Wno-format, with the -Werror=format-security of nixpkgs'
#                 compiler wrapper.
#   REM_CXXFLAGS  takes a flag away again, in practice from single files
#                 (file="..."): -Ofast, which the mkFit core has from the
#                 ofast-flag tool, from the one source that reads its JSON
#                 configuration.
#   REM_LDFLAGS   likewise for the link, and one flag is ever named:
#                 -Wl,--as-needed, by the plugins of PYQUEN and HYDJET. They
#                 link Pythia 6, a static library, after CMSSW's Pythia 6
#                 interface, a shared one that replaces some of its routines:
#                 PYR, the random numbers, which CMSSW draws from the job's
#                 engine. A shared library that --as-needed finds no use for
#                 at its place on the link line is left out of the link
#                 altogether, and the routine then comes out of the static
#                 library into the plugin, which every later lookup of PYR
#                 finds first: PYQUEN gave the same events whatever the
#                 seed. (gen/CMakeLists.txt has the other half.)
CXXFLAGS_NOT_PASSED = re.compile(r"^(-l.*|-g.*|-std=.*|-W.*|-w)$")


def build_file_flag_lines(elem, root):
    cmake = []
    cxxflags = [f for f in (elem.get("CXXFLAGS") or "").split() if not CXXFLAGS_NOT_PASSED.match(f)]
    if cxxflags:
        cmake += ["target_compile_options(<target> PRIVATE " + " ".join(cxxflags) + ")"]
    if "-Ofast" in (elem.get("REM_CXXFLAGS") or "").split() and elem.get("file"):
        files = []
        for f in elem.get("file").replace(",", " ").split():
            files += sorted(os.path.relpath(g, root) for g in glob.glob(os.path.join(root, "**", f), recursive=True)
                            if "/test/" not in g)
        if files:
            cmake += ["set_source_files_properties(" + " ".join(files) + " PROPERTIES COMPILE_OPTIONS -fno-fast-math)"]
    if "-Wl,--as-needed" in (elem.get("REM_LDFLAGS") or "").split():
        cmake += ["target_link_options(<target> PRIVATE ${CMSSW_LINK_NO_AS_NEEDED})"]
    return cmake


def complete_build_file(build_file, default_lib_name=None, in_plugin_dir=False):
    with open(build_file) as f:
        xml = f.read()

    # scram 2, which built the 10_6 era, takes a line that begins with "#" for
    # a comment (removeCommnet_ in its SCRAM/Plugins/DocParser.pm), and the
    # BuildFiles of that time switch things off that way: dependencies, whole
    # libraries, and in Geometry/CommonTopologies the flags "-O3 -ffast-math
    # -funsafe-loop-optimizations". scram 3 reads a BuildFile as XML and
    # nothing else, and the BuildFiles of the 20_1 release have no such line.
    xml = "\n".join(line for line in xml.split("\n") if not line.lstrip().startswith("#"))

    # Remove all "iftool" blocks: they guard optional externals (cuda, rocm,
    # ...) that we don't build with.
    filtered_lines = []
    iftool_depth = 0
    for line in xml.split("\n"):
        if "<iftool" in line and "/>" not in line:
            iftool_depth += 1
        elif "</iftool" in line:
            iftool_depth = max(0, iftool_depth - 1)
        elif "<iftool" in line:
            pass  # self-closing, ignore
        elif iftool_depth == 0:
            filtered_lines.append(line)

    xml = "\n".join(filtered_lines)

    # skip empty build files
    if xml.strip() == "":
        return None

    auto = not "<bin" in xml and not "<library" in xml

    if auto and in_plugin_dir:
        xml = '<flags EDM_PLUGIN="1"/>\n' + xml
        default_lib_name = default_lib_name + "Plugins"
    if auto:
        patterns = ["*." + e for e in SOURCE_EXTENSIONS]
        # ADD_SUBDIR="1" in a plugins/ directory: scram also compiles the
        # sources one directory down (EventFilter/L1TRawToDigi/plugins/
        # implementations_stage2/, ...); alpaka/ holds the per-backend
        # sources, which are not built here. (For a package library, the
        # subdirectories of src/ are globbed anyway.)
        if in_plugin_dir and re.search(r'ADD_SUBDIR\s*=\s*"1"', xml):
            here = os.path.dirname(build_file)
            for d in sorted(os.listdir(here)):
                if d != "alpaka" and os.path.isdir(os.path.join(here, d)):
                    patterns += [f"{d}/*.{e}" for e in SOURCE_EXTENSIONS]
        xml = ('<library   file="' + " ".join(patterns) + '" name="' + default_lib_name + '">\n'
               + xml + "\n</library>")

    if not auto and in_plugin_dir:
        # scram semantics: a <library> in a plugins/ directory is an EDM
        # plugin by default; only an explicit EDM_PLUGIN="0" opts out. Some
        # BuildFiles rely on the default (e.g. PhysicsTools/HepMCCandAlgos),
        # and a plugin library that misses the flag here is built with the
        # lib prefix and silently never registered.
        def _mark_plugin(m):
            block = m.group(0)
            if "EDM_PLUGIN" in block:
                return block
            i = block.index(">") + 1
            return block[:i] + '\n  <flags   EDM_PLUGIN="1"/>' + block[i:]
        xml = re.sub(r"<library\b(?:(?!</library>).)*</library>", _mark_plugin, xml, flags=re.DOTALL)

    return xml


def note_tool(dependency, root):
    if "/" not in dependency:
        parts = os.path.normpath(root).split(os.sep)
        used_tools.setdefault(dependency, "/".join(parts[:2]))


def parse_elements(root_node, root, backend=None):
    cmake = []
    flags = {"LCG_DICT_HEADER": [], "LCG_DICT_XML": []}

    # A package BuildFile can wrap its content in an <environment> block (the
    # allocation monitors of PerfTools: without their use of
    # PerfTools/AllocMonitor, the libraries to preload name the registry and
    # do not load it).
    elems = [sub for elem in root_node for sub in (elem if elem.tag == "environment" else [elem])]
    for elem in elems:
        if elem.tag == "flags":
            if elem.get("cppflags"):
                cmake += ['set_target_properties(<target> PROPERTIES COMPILE_FLAGS "' + elem.get("cppflags") + '")']
            if elem.get("CPPDEFINES"):
                cmake += ["target_compile_definitions(<target> PRIVATE " + elem.get("CPPDEFINES") + ")"]
            cmake += build_file_flag_lines(elem, root)
            # ("0" opts a library in a plugins/ directory out: it keeps the
            # lib prefix, by which python imports CondCore/CondDB's
            # libCondDBPyBind11Interface)
            if elem.get("EDM_PLUGIN") == "1":
                cmake += ['set_target_properties(<target> PROPERTIES PREFIX "plugin")']
            if elem.get("LCG_DICT_HEADER"):
                flags["LCG_DICT_HEADER"] += elem.get("LCG_DICT_HEADER").split()
            if elem.get("LCG_DICT_XML"):
                flags["LCG_DICT_XML"] += elem.get("LCG_DICT_XML").split()
            if elem.get("DD4HEP_PLUGIN") == "1":
                flags["DD4HEP_PLUGIN"] = True
            if elem.get("ALPAKA_BACKENDS") is not None:
                flags["ALPAKA_BACKENDS"] = elem.get("ALPAKA_BACKENDS")
            # scram passes LDFLAGS on to the link. The ones that matter name a
            # library no tool brings: ROOT's XMLIO, in the L1 muon packages
            # (without it L1Trigger/L1TMuonEndCap loads only where something
            # else has loaded XMLIO before). As ROOT's own target where it is
            # one, so that the link does not depend on a search path.
            for flag in (elem.get("LDFLAGS") or "").split():
                if flag.startswith("-l"):
                    lib = flag[2:]
                    cmake += ["target_link_libraries(<target> $<IF:$<TARGET_EXISTS:ROOT::" + lib + ">,ROOT::"
                              + lib + "," + lib + ">)"]
        if elem.tag == "use" or elem.tag == "lib" and name(elem) != "1":
            if source_only(elem) or not for_this_target(elem, backend):
                continue
            if elem.tag == "use":
                note_tool(name(elem), root)
            cmake += cmake_dependency_lines(name(elem))
            if backend is not None and elem.tag == "use":
                cmake += alpaka_dependency_lines(name(elem))
        if elem.tag == "lib":
            cmake += ["target_link_libraries(<target> " + name(elem) + ")"]

    return cmake, flags


def interpret_files(root, file_expressions):
    # sometimes there is space separation instead of comma
    file_expressions = file_expressions.replace(" ", ",")

    files = []
    for f in file_expressions.split(","):
        if f == "":
            continue
        if "*" in f:
            globbed = glob.glob(os.path.join(root, f))
            files += [g[len(root) + 1 :] for g in globbed]
        else:
            files.append(f)
    return files


def make_lcg_source_names(n_dicts):
    sources = []
    if n_dicts == 1:
        sources.append("<target>_xr.cxx")
    if n_dicts > 1:
        for i in range(1, n_dicts + 1):
            sources.append(f"<target>_x{i}r.cxx")
    return sources


def lcg_dict_sources(headers, xmls):
    sources = make_lcg_source_names(len(headers))

    cmake = []
    if len(sources) > 0:
        cmake += ['list(APPEND SOURCE_FILES "' + '" "'.join(sources) + '")']

    return cmake


def lcg_dict_generation(headers, xmls):
    cmake = ["", "get_include_compiler_list(<target>)", ""]

    for header, xml, source in zip(headers, xmls, make_lcg_source_names(len(headers))):
        cmake += ["make_genreflex_command(<target> " + source[:-4] + " " + header[:-2] + " " + xml[:-4] + ")"]

    return cmake


def get_global_dependencies(root_node, backend=None):
    global_dependencies = []

    for elem in root_node:
        if elem.tag == "use" and not source_only(elem) and for_this_target(elem, backend):
            global_dependencies.append(name(elem))
        if elem.tag == "environment":
            for sub_elem in elem:
                if sub_elem.tag == "use" and for_this_target(sub_elem, backend):
                    global_dependencies.append(name(sub_elem))

    return global_dependencies


def get_global_flag(root_node, flag):
    for elem in root_node:
        if elem.tag == "flags" and elem.get(flag) is not None:
            return elem.get(flag)
    return None


def get_global_libs(root_node):
    """Top-level <lib name="..."/>: a library every target of the BuildFile
    links (CalibMuon/DTCalibration/plugins links ROOT's Spectrum this way)."""
    return [name(elem) for elem in root_node if elem.tag == "lib" and name(elem) != "1"]


# (target name, "Subsystem/Package") of every shared library built: used to
# generate the fillDescriptions-based *_cfi.py files (scram's "cfipython")
# with edmWriteConfigs at install time and place them in the right package.
library_manifest = []
# the libraries that register DD4hep factories (DD4HEP_PLUGIN="1"): the
# install phase writes the <library>.components file DD4hep finds them by
library_dd4hep_plugins = []


def write_cmake_for_target(cmake, root, elem, n_src_files, root_node, global_libs, alpaka_stanzas=False):
    target = name(elem)

    files = interpret_files(root, elem.get("file"))

    if target is None:
        target = files[0].split(".")[0]

    cmake_from_build_file, flags = parse_elements(elem, root)

    # A plugins/ stanza flagged ALPAKA_BACKENDS is built for the backends
    # only, not as a host library: here as <name>SerialSync, from the same
    # sources (the .dev.cc files are plain C++ for the serial backend).
    backend = None
    if alpaka_stanzas and "ALPAKA_BACKENDS" in flags:
        if not alpaka_backend_selected(flags["ALPAKA_BACKENDS"]):
            return
        backend = ALPAKA_BACKEND
        target += ALPAKA_SUFFIX
        cmake_from_build_file, flags = parse_elements(elem, root, backend)
    global_dependencies = get_global_dependencies(root_node, backend)

    # If no dictionary headers were declared explicitly, but the conventional
    # classes.h / classes_def.xml pair exists, generate a dictionary for it.
    # Both: AnalysisDataFormats/EWK has a classes.h and no selection file,
    # which scram builds without a dictionary.
    if len(flags["LCG_DICT_HEADER"]) == 0 and all(
            os.path.exists(os.path.join(root, "src", f)) for f in ("classes.h", "classes_def.xml")):
        flags["LCG_DICT_HEADER"] = ["classes.h"]
        flags["LCG_DICT_XML"] = ["classes_def.xml"]

    if len(flags["LCG_DICT_HEADER"]) != len(flags["LCG_DICT_XML"]):
        raise RuntimeError(f"LCG_DICT_HEADER and LCG_DICT_XML lengths differ in {root}")

    cmake += lcg_dict_sources(flags["LCG_DICT_HEADER"], flags["LCG_DICT_XML"])

    is_interface = False

    if elem.tag == "library":
        n_files = n_src_files + len(files) + len(flags["LCG_DICT_HEADER"])
        if n_files == 0:
            is_interface = True
            cmake.add_interface_library()
        else:
            cmake.add_library(["${SOURCE_FILES}"] + files)
            parts = os.path.normpath(root).split(os.sep)
            if len(parts) >= 2:
                library_manifest.append((target, parts[0] + "/" + parts[1]))
            if flags.get("DD4HEP_PLUGIN"):
                library_dd4hep_plugins.append(target)
    if elem.tag == "bin":
        cmake.add_executable(files)

    for dependency in global_dependencies:
        note_tool(dependency, root)
        cmake += cmake_dependency_lines(dependency)
        if backend is not None:
            cmake += alpaka_dependency_lines(dependency)
    if backend is not None:
        # the package's own libraries, host and serial (scram links the
        # parent of an alpaka product)
        parts = os.path.normpath(root).split(os.sep)
        cmake += alpaka_dependency_lines("/".join(parts[:2]))
        cmake += ["target_link_libraries(<target> $<TARGET_NAME_IF_EXISTS:" + "".join(parts[:2]) + ">)"]
        cmake += alpaka_backend_lines()
    elif not is_interface:
        cmake += heavy_pool_lines(root)
    # some BuildFiles name their own library here (Geometry/DTGeometryBuilder)
    for lib in (l for l in global_libs if l != target):
        cmake += cmake_dependency_lines(lib)
        cmake += ["target_link_libraries(<target> " + lib + ")"]

    cmake += cmake_from_build_file

    if is_interface:
        # for INTERFACE targets the scope keyword is INTERFACE (injected via
        # fill_target below), so drop the PUBLIC keyword
        cmake._txt = [l.replace("(<target> PUBLIC", "(<target>") for l in cmake._txt]
        # and there is no file to name: a package with nothing but python/
        # can still declare EDM_PLUGIN (DQMOffline/HLTScouting)
        cmake._txt = [l for l in cmake._txt if not l.startswith("set_target_properties(<target>")
                      and not l.startswith("target_compile_options(<target> PRIVATE")
                      and not l.startswith("target_link_options(<target> PRIVATE")]

    cmake.fill_target(target + " INTERFACE" * (0 + is_interface))

    cmake += lcg_dict_generation(flags["LCG_DICT_HEADER"], flags["LCG_DICT_XML"])

    cmake.fill_target(target)


def build_xml_to_cmake(root, root_node):
    cmake = CMakeLists()

    # scram's default source glob also picks up .cxx and .cpp (e.g. the
    # GBRForest*.cxx files in CondFormats/EgammaObjects), and Fortran
    n_globbed_files = sum(
        len(glob.glob(os.path.join(root, "src/*." + ext))) for ext in SOURCE_EXTENSIONS
    )

    cmake += ['file(GLOB_RECURSE SOURCE_FILES ' + " ".join(f'"src/*.{e}"' for e in SOURCE_EXTENSIONS) + ')']
    # src/alpaka/ sources belong to per-accelerator-backend libraries that
    # scram would build separately with backend-specific defines; they are not
    # part of the base (host) library.
    cmake += ['list(FILTER SOURCE_FILES EXCLUDE REGEX "/alpaka/")']

    global_libs = get_global_libs(root_node)
    in_plugins = os.path.basename(os.path.normpath(root)) == "plugins"

    # scram tolerates a target declared twice (CondTools/RunInfo/plugins has
    # two identical LHCInfoPerLSWriter stanzas); CMake does not
    seen = set()
    # targets can also sit in an <environment> block, as the uses do
    # (GeneratorInterface/Core/plugins, whose library holds the
    # generatorSmeared producer every GEN step schedules)
    elems = [sub for elem in root_node for sub in (elem if elem.tag == "environment" else [elem])]
    for elem in elems:
        if elem.tag in ["library", "bin"]:
            key = (elem.tag, name(elem))
            if name(elem) is not None:
                if key in seen:
                    continue
                seen.add(key)
            write_cmake_for_target(cmake, root, elem, n_globbed_files, root_node, global_libs,
                                   alpaka_stanzas=in_plugins)

    # A package flagged ALPAKA_BACKENDS builds its src/alpaka/ sources once
    # per backend, as <package><Backend>, next to the host library: the
    # backend's code for the data formats and algorithms (scram's
    # alpaka_template_generic, which globs src/alpaka/ non-recursively).
    # (complete_build_file has wrapped the package BuildFile's flags and
    # uses into the library element it generated)
    parts = os.path.normpath(root).split(os.sep)
    package = "".join(parts)
    host = [e for e in elems if e.tag == "library" and name(e) == package]
    backends = get_global_flag(host[0], "ALPAKA_BACKENDS") if host else None
    if (len(parts) == 2 and backends is not None and alpaka_backend_selected(backends)
            and os.path.isdir(os.path.join(root, "src", "alpaka"))):
        target = package + ALPAKA_SUFFIX
        cmake += ['file(GLOB ALPAKA_SOURCE_FILES "src/alpaka/*.cc")']
        cmake.add_library(["${ALPAKA_SOURCE_FILES}"])
        library_manifest.append((target, "/".join(parts)))
        for node in (root_node, host[0]):
            for dependency in get_global_dependencies(node, ALPAKA_BACKEND):
                note_tool(dependency, root)
                cmake += cmake_dependency_lines(dependency)
                cmake += alpaka_dependency_lines(dependency)
        for lib in global_libs + [name(e) for e in host[0] if e.tag == "lib" and name(e) != "1"]:
            cmake += ["target_link_libraries(<target> " + lib + ")"]
        cmake += ["target_link_libraries(<target> $<TARGET_NAME_IF_EXISTS:" + package + ">)"]
        cmake += alpaka_backend_lines()
        cmake.fill_target(target)

    return cmake


def cmssw_to_cmake(cmssw_src_dir, config_path):
    config = load_config(config_path)
    heavy_packages.update(config["heavy"])

    def compile_package(subsystem, pkg):
        if not subsystem in config["subsystems"]:
            return False
        cfg = config["subsystems"][subsystem]

        return not (
            "whitelist" in cfg and not pkg in cfg["whitelist"] or "blacklist" in cfg and pkg in cfg["blacklist"]
        )

    def build_plugins(subsystem, pkg):
        cfg = config["subsystems"].get(subsystem) or {}
        no_plugins = cfg.get("no_plugins", False)
        if no_plugins is True:
            return False
        if isinstance(no_plugins, list) and pkg in no_plugins:
            return False
        return True

    os.chdir(cmssw_src_dir)

    cmake_in_subsystem = defaultdict(dict)

    for root, directories, files in os.walk("."):
        if root.count("/") < 2:
            continue

        subsystem, package = root.split("/")[1:3]

        if not compile_package(subsystem, package):
            continue

        basename = os.path.basename(root)

        def accept_as_build_file(filename):
            if filename != "BuildFile.xml" or root.count("/") > 3:
                return False
            # scripts/BuildFile.xml only says which scripts scram installs
            if basename in ["python", "test", "scripts"]:
                return False
            if basename == "plugins" and not build_plugins(subsystem, package):
                return False
            if basename == "bin" and f"{subsystem}/{package}" not in config["bins"]:
                return False
            return True

        for file in filter(accept_as_build_file, files):
            xml = complete_build_file(
                os.path.join(root, file),
                default_lib_name=subsystem + package,
                in_plugin_dir=basename == "plugins",
            )
            if xml is None:
                continue
            # don't write cmake files immediately, we might want to change them later
            cmake_in_subsystem[subsystem]["/".join(root.split("/")[2:])] = build_xml_to_cmake(
                root, ET.fromstring("<root>" + xml + "</root>")
            )

    stale = sorted(heavy_packages - heavy_packages_used)
    if stale:
        raise ValueError("The config lists as heavy what the build has no target of: " + ", ".join(stale))

    # Finally, include all subdirs into which we have written CMakeList files,
    # once every tool they use is known to be defined
    cmake = CMakeLists()
    cmake += ["# <tool>:<a package that uses it>", "set(CMSSW_USED_TOOLS"]
    cmake += [f"  {tool}:{pkg}" for tool, pkg in sorted(used_tools.items())]
    cmake += [")", "cmssw_check_tools(${CMSSW_USED_TOOLS})", ""]
    cmake += ["include_directories(.)", ""]
    for subsystem, cmakes in cmake_in_subsystem.items():
        cmake.add_subdirs([subsystem])

        packages = sorted(list(set(map(lambda p: p.split("/")[0], cmakes.keys()))))

        subdirs_to_include = {package: [] for package in packages}

        for dir_in_subsystem in cmakes.keys():
            package = dir_in_subsystem.split("/")[0]
            if "/" in dir_in_subsystem:
                subdirs_to_include[package].append("/".join(dir_in_subsystem.split("/")[1:]))

        subdirs_included = {package: len(subdirs_to_include[package]) == 0 for package in packages}

        for dir_in_subsystem, cmake_i in cmakes.items():
            package = dir_in_subsystem.split("/")[0]
            if not "/" in dir_in_subsystem:
                cmake_i.add_subdirs(subdirs_to_include[package])
                subdirs_included[package] = True
            cmake_i.write(os.path.join(subsystem, dir_in_subsystem))

        for package in subdirs_to_include:
            if not subdirs_included[package]:
                CMakeLists().add_subdirs(subdirs_to_include[package]).write(os.path.join(subsystem, package))

        CMakeLists().add_subdirs(packages).write(subsystem)

    cmake.write(".")

    os.chdir("..")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate CMakeLists for CMSSW.")
    parser.add_argument("config", type=str, help="path to yaml config file")
    parser.add_argument("--src", type=str, default="cmssw", help="path to the cmssw source directory")

    args = parser.parse_args()

    cmssw_to_cmake(args.src, os.path.abspath(args.config))

    with open("library_manifest.txt", "w") as f:
        for target, pkg in library_manifest:
            f.write(f"{target} {pkg}\n")
    with open("dd4hep_plugins.txt", "w") as f:
        for target in library_dd4hep_plugins:
            f.write(f"{target}\n")
