cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(integration_runner)

# Real-time runner + registry + real simulations + telemetry bus.
set(root ${CMAKE_CURRENT_SOURCE_DIR}/../../..)
target_include_directories(app PRIVATE ${root})
target_sources(app PRIVATE
  src/test_runner.cpp
  ${root}/core/registry.cpp
  ${root}/core/rt/runner.cpp
  ${root}/net/telemetry.cpp
  ${root}/net/mqtt/payload.cpp)
add_subdirectory(${root}/sims ${CMAKE_CURRENT_BINARY_DIR}/sims)
