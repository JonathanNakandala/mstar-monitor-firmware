//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#pragma once
#include <cstdint>
namespace llvm {
// Applies the -aeon-* command line options to the MC layer globals (byte order, board policy, section base). Idempotent.
// Assembling = true also requires a board (instruction tiers depend on it) unless -aeon-no-policy / -aeon-gates-only.
void aeonApplyOptions(bool Assembling);
// llvm-mc prints every disassembled instruction through the asm streamer with address 0; the disassembler records the
// address it decoded at here and the printer then prints branch targets as absolute addresses.
extern uint64_t aeonLastDecodeAddr;
extern bool aeonUseDecodeAddr;
} // namespace llvm
