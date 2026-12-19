#!/usr/bin/env bash
# Render build script: install the prebuilt dlib wheel (no compiling), then the app's packages.
set -o errexit
pip install --upgrade pip
pip install package/dlib_binary-19.24.1-cp310-cp310-manylinux1_x86_64.whl
pip install -r requirements.txt
# face_recognition lists "dlib" as a dependency; dlib_binary already provides it, so skip deps.
pip install --no-deps face_recognition==1.3.0
