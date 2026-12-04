cmake_minimum_required(VERSION 3.16.0)
set(PROJECT_VER "0.1.0")  # el repo aún no tiene commits: evita que IDF pida la versión a git
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(nn-bench)
