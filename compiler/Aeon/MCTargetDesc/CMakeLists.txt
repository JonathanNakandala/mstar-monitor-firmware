#===----------------------------------------------------------------------===#
#
# Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
# See https://llvm.org/LICENSE.txt for license information.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
#===----------------------------------------------------------------------===#

include_directories(${CMAKE_CURRENT_BINARY_DIR}/.. ${CMAKE_CURRENT_SOURCE_DIR}/.. ${AEON_SRC_DIR})

add_llvm_component_library(LLVMAeonDesc
  ${AEON_SRC_DIR}/AeonMCInfo.cpp
  ${AEON_SRC_DIR}/AeonPolicy.cpp
  ${AEON_SRC_DIR}/AeonCodeEmitter.cpp
  ${AEON_SRC_DIR}/AeonInstPrinter.cpp
  ${AEON_SRC_DIR}/AeonAsmBackend.cpp
  AeonMCTargetDesc.cpp

  LINK_COMPONENTS
  AeonInfo
  MC
  MCDisassembler
  Support
  TargetParser
  BinaryFormat

  ADD_TO_COMPONENT
  Aeon
  )

add_dependencies(LLVMAeonDesc AeonCommonTableGen)
