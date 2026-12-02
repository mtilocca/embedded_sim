cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(unit_net)

set(root ${CMAKE_CURRENT_SOURCE_DIR}/../../..)
target_include_directories(app PRIVATE ${root})
target_sources(app PRIVATE
  src/test_payload.cpp
  src/test_telemetry.cpp
  ${root}/net/telemetry.cpp
  ${root}/net/mqtt/payload.cpp)
