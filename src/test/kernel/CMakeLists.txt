add_executable(test_kernel
    test_kernel.cpp
)

include(TargetDataSources)
target_raw_data_sources(test_kernel NAMESPACE test::data
  data/mainnet_block1.raw
)

target_link_libraries(test_kernel
  PRIVATE
    core_interface
    bitcoinkernel
    Boost::headers
)

add_dependencies(test_kernel test_util_raw_data_headers)
add_windows_application_manifest(test_kernel)

add_test(NAME test_kernel COMMAND test_kernel)
