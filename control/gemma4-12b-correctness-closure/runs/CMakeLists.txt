add_executable(t0212-llama-capture-logs llama_capture_logits.cpp)
target_link_libraries(t0212-llama-capture-logs PRIVATE llama-common llama ${CMAKE_THREAD_LIBS_INIT})
target_compile_features(t0212-llama-capture-logs PRIVATE cxx_std_17)
