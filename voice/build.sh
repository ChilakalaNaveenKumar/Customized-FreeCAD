#!/bin/sh
# Builds the speech helper with its Info.plist embedded so macOS can show the permission prompts.
set -e
cd "$(dirname "$0")"
swiftc -O listen.swift -o listen \
  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Info.plist
codesign -f -s - --identifier org.aicad.voice.listen listen
echo "built $(pwd)/listen"
