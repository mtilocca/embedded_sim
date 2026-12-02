cmake_minimum_required(VERSION 3.20.0)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(integration_bearing_ai)

# The real sim, the real generated model and the real telemetry bus.
set(root ${CMAKE_CURRENT_SOURCE_DIR}/../../..)
target_include_directories(app PRIVATE ${root} ${root}/sims/bearing_ai)
target_sources(app PRIVATE
  src/test_bearing_ai.cpp
  ${root}/sims/bearing_ai/bearing_ai.cpp
  ${root}/sims/bearing_ai/gen/model_data.cc
  ${root}/net/telemetry.cpp
  ${root}/net/mqtt/payload.cpp)
