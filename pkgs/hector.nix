# Hector, the transport of forward protons through the LHC beam line (scram
# tool "hector"), from CMS's fork at the commit cmsdist's hector.spec builds.
# Needed by the Run 2 (2016-2018) PPS proton transport, SimTransport's
# HectorProducer and FastSim's CTPPS tracking. Its Makefile wants g++ and a
# ROOTSYS; the layout is simple enough to compile directly.
{ lib, stdenv, root, src }:

stdenv.mkDerivation {
  pname = "hector";
  version = "1.3.4_patch1";
  inherit src;

  buildInputs = [ root ];

  buildPhase = ''
    runHook preBuild
    $CXX -O2 -fPIC -shared $(${root}/bin/root-config --cflags) -Iinclude \
      -o libHector.so src/*.cc $(${root}/bin/root-config --libs) \
      ${lib.optionalString stdenv.hostPlatform.isDarwin "-Wl,-install_name,$out/lib/libHector.so"}
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall
    mkdir -p $out/lib $out/include
    cp libHector.so $out/lib/
    cp include/*.h $out/include/
    runHook postInstall
  '';
}
