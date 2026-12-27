#===----------------------------------------------------------------------===#
#
# Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
# See https://llvm.org/LICENSE.txt for license information.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
#===----------------------------------------------------------------------===#

# AEON R2 target. compiler/llvm_build.py links this folder into the LLVM source as llvm/lib/Target/Aeon.
# This folder holds the code generator and the registration. The assembler layer is in compiler/aeon-llvm/src, the hand-written
# part of the target description in compiler/aeon-llvm/td, and gen_td.py writes the tables (AEON_GEN_DIR).
get_filename_component(AEON_GLUE_DIR "${CMAKE_CURRENT_SOURCE_DIR}" REALPATH)
get_filename_component(AEON_LLVM_DIR "${AEON_GLUE_DIR}/../aeon-llvm" ABSOLUTE)
set(AEON_SRC_DIR "${AEON_LLVM_DIR}/src")
set(AEON_TD_DIR "${AEON_LLVM_DIR}/td")
if(NOT EXISTS "${AEON_GEN_DIR}/AeonGenInsts.td")
  message(FATAL_ERROR "AEON_GEN_DIR ('${AEON_GEN_DIR}') has no AeonGenInsts.td: configure with compiler/llvm_build.py")
endif()
set(AEON_GLUE_DIR "${AEON_GLUE_DIR}" PARENT_SCOPE)
set(AEON_SRC_DIR "${AEON_SRC_DIR}" PARENT_SCOPE)

include_directories(${AEON_GEN_DIR} ${AEON_SRC_DIR})

add_llvm_component_group(Aeon)

set(LLVM_TARGET_DEFINITIONS ${AEON_TD_DIR}/Aeon.td)
tablegen(LLVM AeonGenInstrInfo.inc -gen-instr-info -I ${AEON_GEN_DIR} -I ${AEON_TD_DIR})
tablegen(LLVM AeonGenRegisterInfo.inc -gen-register-info -I ${AEON_GEN_DIR} -I ${AEON_TD_DIR})
tablegen(LLVM AeonGenSubtargetInfo.inc -gen-subtarget -I ${AEON_GEN_DIR} -I ${AEON_TD_DIR})
tablegen(LLVM AeonGenAsmWriter.inc -gen-asm-writer -I ${AEON_GEN_DIR} -I ${AEON_TD_DIR})
tablegen(LLVM AeonGenAsmMatcher.inc -gen-asm-matcher -I ${AEON_GEN_DIR} -I ${AEON_TD_DIR})
tablegen(LLVM AeonGenDisassembler.inc -gen-disassembler -I ${AEON_GEN_DIR} -I ${AEON_TD_DIR})
tablegen(LLVM AeonGenMCCodeEmitter.inc -gen-emitter -I ${AEON_GEN_DIR} -I ${AEON_TD_DIR})
# The code generator needs AeonGenAbi.inc, which gen_td.py writes next to the instruction definitions (regenerate the gen dir).
tablegen(LLVM AeonGenDAGISel.inc -gen-dag-isel -I ${AEON_GEN_DIR} -I ${AEON_TD_DIR})
add_public_tablegen_target(AeonCommonTableGen)

# The code generator: target machine, selection (patterns in AeonCodeGen.td), lowering, frame, printer. The ABI facts come
# from compiler/targets through AeonGenAbi.inc.
set(AEON_CG_SOURCES
  ${AEON_GLUE_DIR}/AeonAbi.cpp
  ${AEON_GLUE_DIR}/AeonAsmPrinter.cpp
  ${AEON_GLUE_DIR}/AeonFrameLowering.cpp
  ${AEON_GLUE_DIR}/AeonISelDAGToDAG.cpp
  ${AEON_GLUE_DIR}/AeonISelLowering.cpp
  ${AEON_GLUE_DIR}/AeonISelLoweringHelpers.cpp
  ${AEON_GLUE_DIR}/AeonInstrInfo.cpp
  ${AEON_GLUE_DIR}/AeonMCInstLower.cpp
  ${AEON_GLUE_DIR}/AeonRegisterInfo.cpp
  ${AEON_GLUE_DIR}/AeonSubtarget.cpp
  ${AEON_GLUE_DIR}/AeonTargetMachine.cpp)

add_llvm_target(AeonCodeGen
  ${AEON_CG_SOURCES}

  LINK_COMPONENTS
  Analysis
  AsmPrinter
  AeonAsmParser
  AeonDesc
  AeonInfo
  CodeGen
  CodeGenTypes
  Core
  MC
  SelectionDAG
  Support
  Target
  TargetParser
  TransformUtils

  ADD_TO_COMPONENT
  Aeon
  )

add_subdirectory(AsmParser)
add_subdirectory(Disassembler)
add_subdirectory(MCTargetDesc)
add_subdirectory(TargetInfo)
