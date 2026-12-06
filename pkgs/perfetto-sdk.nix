# The Perfetto C++ tracing SDK (scram tool "perfetto"), for PerfTools/Perfetto:
# a service that records the framework's transitions and modules as a
# Perfetto trace. Built as cmsdist's perfetto.spec does, at its version: the
# SDK is published as an amalgamation (perfetto.h + perfetto.cc, one
# translation unit) and compiled into a shared library. nixpkgs' perfetto is
# the tools, not the SDK.
{ lib, stdenv, fetchzip }:

stdenv.mkDerivation rec {
  pname = "perfetto-sdk";
  version = "56.1";

  src = fetchzip {
    url = "https://github.com/google/perfetto/releases/download/v${version}/perfetto-cpp-sdk-src.zip";
    # the zip has no top-level directory
    stripRoot = false;
    hash = "sha256-HcukBd7L20h6tMgGdQ0lXUAyfoM81VZ362i46657h5o=";
  };

  buildPhase = ''
    runHook preBuild
    $CXX -std=c++20 -O2 -fPIC -pthread -DNDEBUG -Wno-redundant-move -shared \
      -o libperfetto.so perfetto.cc \
      ${if stdenv.hostPlatform.isDarwin
        then "-Wl,-install_name,$out/lib/libperfetto.so"
        else "-Wl,-soname,libperfetto.so"}
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall
    mkdir -p $out/lib $out/include
    cp libperfetto.so $out/lib/
    cp perfetto.h $out/include/
    runHook postInstall
  '';
}
