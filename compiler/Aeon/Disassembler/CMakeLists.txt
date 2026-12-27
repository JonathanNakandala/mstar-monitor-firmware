#===----------------------------------------------------------------------===#
#
# Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
# See https://llvm.org/LICENSE.txt for license information.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
#===----------------------------------------------------------------------===#

include_directories(${CMAKE_CURRENT_BINARY_DIR}/.. ${CMAKE_CURRENT_SOURCE_DIR}/.. ${AEON_SRC_DIR})

add_llvm_component_library(LLVMAeonDisassembler
  ${AEON_SRC_DIR}/AeonDisassembler.cpp
  AeonDisassemblerReg.cpp

  LINK_COMPONENTS
  AeonDesc
  AeonInfo
  MC
  MCDisassembler
  Support

  ADD_TO_COMPONENT
  Aeon
  )

add_dependencies(LLVMAeonDisassembler AeonCommonTableGen)
