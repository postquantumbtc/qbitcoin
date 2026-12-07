# Distributed under the MIT software license, see the accompanying file COPYING.
find_program(PONW_CARGO cargo REQUIRED)
set(PONW_TARGET_DIR "${CMAKE_CURRENT_BINARY_DIR}/cargo")
set(PONW_LIB "${PONW_TARGET_DIR}/release/${CMAKE_STATIC_LIBRARY_PREFIX}qbit_ponw_verifier${CMAKE_STATIC_LIBRARY_SUFFIX}")
add_custom_command(OUTPUT "${PONW_LIB}"
  COMMAND "${PONW_CARGO}" build --release --locked --target-dir "${PONW_TARGET_DIR}" -p qbit-ponw-verifier
  DEPENDS Cargo.toml Cargo.lock verifier/Cargo.toml verifier/src/lib.rs verifier/src/image_id.rs
  WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}" VERBATIM)
add_custom_target(ponw_verifier_build DEPENDS "${PONW_LIB}")
add_library(ponw_verifier STATIC IMPORTED GLOBAL)
set_target_properties(ponw_verifier PROPERTIES IMPORTED_LOCATION "${PONW_LIB}")
add_dependencies(ponw_verifier ponw_verifier_build)
if(APPLE)
  target_link_libraries(ponw_verifier INTERFACE "-framework Security" "-framework CoreFoundation" "-liconv")
elseif(WIN32)
  target_link_libraries(ponw_verifier INTERFACE advapi32 bcrypt ntdll userenv ws2_32 dbghelp ole32 shell32 synchronization)
elseif(UNIX)
  target_link_libraries(ponw_verifier INTERFACE ${CMAKE_DL_LIBS} m)
endif()

if(BUILD_PONW_PROVER)
  set(prover "${CMAKE_BINARY_DIR}/bin/qbit-ponw-prove${CMAKE_EXECUTABLE_SUFFIX}")
  add_custom_command(OUTPUT "${prover}"
    COMMAND ${CMAKE_COMMAND} -E env RISC0_BUILD_LOCKED=1 "${PONW_CARGO}" build --release --locked --target-dir "${PONW_TARGET_DIR}" -p qbit-ponw-prove
    COMMAND ${CMAKE_COMMAND} -E make_directory "${CMAKE_BINARY_DIR}/bin"
    COMMAND ${CMAKE_COMMAND} -E copy_if_different "${PONW_TARGET_DIR}/release/qbit-ponw-prove${CMAKE_EXECUTABLE_SUFFIX}" "${prover}"
    DEPENDS "${PONW_LIB}" prover/Cargo.toml prover/build.rs prover/src/main.rs
      prover/guest/ponw-v1.bin
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}" VERBATIM)
  add_custom_target(qbit-ponw-prover ALL DEPENDS "${prover}")
endif()
