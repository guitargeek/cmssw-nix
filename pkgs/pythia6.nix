# Pythia 6.4.26 (scram tools "pythia6", "pydata", "pythia6_headers"), built
# as cmsdist's pythia6.spec does from CERN's GENSER sources: static libraries
# of position-independent code (libpythia6, the dummy user routines
# libpythia6_dummy, the PDF stubs libpythia6_pdfdummy), the PYDATA block data
# again as a separate pydata.o, and the include files. Pythia 6 keeps its
# state in Fortran common blocks. Every CMSSW library that links it carries
# the commons, and on ELF the dynamic linker binds all of them to one copy,
# which scram's build relies on too; Mach-O needs a flat namespace for that.
{ lib, stdenv, fetchurl, gfortran }:

stdenv.mkDerivation rec {
  pname = "pythia6";
  version = "426";

  src = fetchurl {
    url = "http://cern.ch/service-spi/external/MCGenerators/distribution/pythia6/pythia6-${version}-src.tgz";
    hash = "sha256-TddfVRt2YMNfgXwGOr10ypG3AlnAmHkFoG67LSG83yY=";
  };
  sourceRoot = "pythia6/${version}";

  nativeBuildInputs = [ gfortran ];

  # cmsdist's pythia6-gcc14.patch: the ROOT interface's memset wants string.h
  postPatch = ''
    sed -i '1i #include <string.h>' rootinterface/pythia6_common_address.c
  '';

  configureFlags = [ "--disable-shared" "--enable-static" "--with-hepevt=4000" ];
  env = {
    CFLAGS = "-O2 -fPIC -fcommon";
    FFLAGS = "-O2 -fPIC";
  };

  enableParallelBuilding = true;
}
