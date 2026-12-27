
add_executable(wajeeha-speaker tools/speaker.cpp)
target_link_libraries(wajeeha-speaker PRIVATE omnivoice-core)
link_ggml_backends(wajeeha-speaker)
