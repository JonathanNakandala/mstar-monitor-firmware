; AEON R2 runtime helpers, written for this project.
; 64-bit values travel as two words, low word first (argument registers r3.. or stack words, result r4:r3);
; every helper uses only T0 instructions and the other helpers below. They never look at the flags of the caller and
; clobber r3-r8 and r23-r31 like any function. Division by a zero divisor is not defined here (it follows the chip's
; own divide behaviour for the 32-bit fast path and gives an all-ones quotient on the long path); callers must not rely on it.
;
; Pitfall for edits: the code generator turns i32 MULHU and i64 MUL into calls of __umulhisi3 and __muldi3, so the bodies
; below must only use i32 multiplies, constant i64 shifts of 32 or less, and never i64 multiply or variable i64 shifts.

; ---- high word of an unsigned 32x32 multiply -------------------------------------------------------------------------
define i32 @__umulhisi3(i32 %a, i32 %b) nounwind {
  %a0 = and i32 %a, 65535
  %a1 = lshr i32 %a, 16
  %b0 = and i32 %b, 65535
  %b1 = lshr i32 %b, 16
  %p00 = mul i32 %a0, %b0
  %p01 = mul i32 %a0, %b1
  %p10 = mul i32 %a1, %b0
  %p11 = mul i32 %a1, %b1
  %t0 = lshr i32 %p00, 16
  %t1 = and i32 %p01, 65535
  %t2 = and i32 %p10, 65535
  %m0 = add i32 %t0, %t1
  %m1 = add i32 %m0, %t2
  %mc = lshr i32 %m1, 16
  %h0 = lshr i32 %p01, 16
  %h1 = lshr i32 %p10, 16
  %s0 = add i32 %p11, %h0
  %s1 = add i32 %s0, %h1
  %s2 = add i32 %s1, %mc
  ret i32 %s2
}

; ---- 64-bit multiply (low 64 bits of the product) ----------------------------------------------------------------------
define i64 @__muldi3(i64 %a, i64 %b) nounwind {
  %al = trunc i64 %a to i32
  %ah64 = lshr i64 %a, 32
  %ah = trunc i64 %ah64 to i32
  %bl = trunc i64 %b to i32
  %bh64 = lshr i64 %b, 32
  %bh = trunc i64 %bh64 to i32
  %lo = mul i32 %al, %bl
  %hh = call i32 @__umulhisi3(i32 %al, i32 %bl)
  %c1 = mul i32 %al, %bh
  %c2 = mul i32 %ah, %bl
  %h1 = add i32 %hh, %c1
  %hi = add i32 %h1, %c2
  %lo64 = zext i32 %lo to i64
  %hi64 = zext i32 %hi to i64
  %hs = shl i64 %hi64, 32
  %r = or i64 %hs, %lo64
  ret i64 %r
}

; ---- shifts: the amount is taken modulo 64, never a shift by 32 or more of one i32 -------------------------------------
define i64 @__ashldi3(i64 %a, i32 %n) nounwind {
  %lo = trunc i64 %a to i32
  %h64 = lshr i64 %a, 32
  %hi = trunc i64 %h64 to i32
  %n6 = and i32 %n, 63
  %big = icmp uge i32 %n6, 32
  %m = and i32 %n, 31
  %inv = sub i32 31, %m
  %lo1 = lshr i32 %lo, 1
  %carry = lshr i32 %lo1, %inv
  %hs = shl i32 %hi, %m
  %shi = or i32 %hs, %carry
  %slo = shl i32 %lo, %m
  %rhi = select i1 %big, i32 %slo, i32 %shi
  %rlo = select i1 %big, i32 0, i32 %slo
  %lo64 = zext i32 %rlo to i64
  %hi64 = zext i32 %rhi to i64
  %hsh = shl i64 %hi64, 32
  %r = or i64 %hsh, %lo64
  ret i64 %r
}

define i64 @__lshrdi3(i64 %a, i32 %n) nounwind {
  %lo = trunc i64 %a to i32
  %h64 = lshr i64 %a, 32
  %hi = trunc i64 %h64 to i32
  %n6 = and i32 %n, 63
  %big = icmp uge i32 %n6, 32
  %m = and i32 %n, 31
  %inv = sub i32 31, %m
  %hi1 = shl i32 %hi, 1
  %carry = shl i32 %hi1, %inv
  %ls = lshr i32 %lo, %m
  %slo = or i32 %ls, %carry
  %shi = lshr i32 %hi, %m
  %rlo = select i1 %big, i32 %shi, i32 %slo
  %rhi = select i1 %big, i32 0, i32 %shi
  %lo64 = zext i32 %rlo to i64
  %hi64 = zext i32 %rhi to i64
  %hsh = shl i64 %hi64, 32
  %r = or i64 %hsh, %lo64
  ret i64 %r
}

define i64 @__ashrdi3(i64 %a, i32 %n) nounwind {
  %lo = trunc i64 %a to i32
  %h64 = lshr i64 %a, 32
  %hi = trunc i64 %h64 to i32
  %n6 = and i32 %n, 63
  %big = icmp uge i32 %n6, 32
  %m = and i32 %n, 31
  %inv = sub i32 31, %m
  %hi1 = shl i32 %hi, 1
  %carry = shl i32 %hi1, %inv
  %ls = lshr i32 %lo, %m
  %slo = or i32 %ls, %carry
  %shi = ashr i32 %hi, %m
  %sign = ashr i32 %hi, 31
  %rlo = select i1 %big, i32 %shi, i32 %slo
  %rhi = select i1 %big, i32 %sign, i32 %shi
  %lo64 = zext i32 %rlo to i64
  %hi64 = zext i32 %rhi to i64
  %hsh = shl i64 %hi64, 32
  %r = or i64 %hsh, %lo64
  ret i64 %r
}

; ---- unsigned divide: quotient or remainder (%rem = 1) of %n / %d ------------------------------------------------------
; Both operands below 2^32: one hardware divide. Otherwise 64 steps of restoring division on the i64 values.
define internal i64 @udivmod64(i64 %n, i64 %d, i32 %rem) nounwind {
entry:
  %nh = lshr i64 %n, 32
  %dh = lshr i64 %d, 32
  %hh = or i64 %nh, %dh
  %small = icmp eq i64 %hh, 0
  br i1 %small, label %fast, label %slow
fast:
  %nl = trunc i64 %n to i32
  %dl = trunc i64 %d to i32
  %q32 = udiv i32 %nl, %dl
  %m32 = mul i32 %q32, %dl
  %r32 = sub i32 %nl, %m32
  %pick = icmp ne i32 %rem, 0
  %v32 = select i1 %pick, i32 %r32, i32 %q32
  %vz = zext i32 %v32 to i64
  ret i64 %vz
slow:
  br label %loop
loop:
  %i = phi i32 [ 0, %slow ], [ %i2, %next ]
  %nn = phi i64 [ %n, %slow ], [ %n2, %next ]
  %r = phi i64 [ 0, %slow ], [ %r3, %next ]
  %q = phi i64 [ 0, %slow ], [ %q2, %next ]
  %top = lshr i64 %nn, 63
  %r1 = shl i64 %r, 1
  %r2 = or i64 %r1, %top
  %n2 = shl i64 %nn, 1
  %ge = icmp uge i64 %r2, %d
  br i1 %ge, label %sub, label %keep
sub:
  %rs = sub i64 %r2, %d
  br label %next
keep:
  br label %next
next:
  %r3 = phi i64 [ %rs, %sub ], [ %r2, %keep ]
  %bit = phi i64 [ 1, %sub ], [ 0, %keep ]
  %q1 = shl i64 %q, 1
  %q2 = or i64 %q1, %bit
  %i2 = add i32 %i, 1
  %more = icmp ult i32 %i2, 64
  br i1 %more, label %loop, label %done
done:
  %want = icmp ne i32 %rem, 0
  %res = select i1 %want, i64 %r3, i64 %q2
  ret i64 %res
}

define i64 @__udivdi3(i64 %n, i64 %d) nounwind {
  %r = call i64 @udivmod64(i64 %n, i64 %d, i32 0)
  ret i64 %r
}

define i64 @__umoddi3(i64 %n, i64 %d) nounwind {
  %r = call i64 @udivmod64(i64 %n, i64 %d, i32 1)
  ret i64 %r
}

; ---- signed divide: truncating division, remainder takes the sign of the dividend ---------------------------------------
define i64 @__divdi3(i64 %n, i64 %d) nounwind {
  %ns = ashr i64 %n, 63
  %ds = ashr i64 %d, 63
  %nx = xor i64 %n, %ns
  %na = sub i64 %nx, %ns
  %dx = xor i64 %d, %ds
  %da = sub i64 %dx, %ds
  %q = call i64 @udivmod64(i64 %na, i64 %da, i32 0)
  %sg = xor i64 %ns, %ds
  %qx = xor i64 %q, %sg
  %r = sub i64 %qx, %sg
  ret i64 %r
}

define i64 @__moddi3(i64 %n, i64 %d) nounwind {
  %ns = ashr i64 %n, 63
  %ds = ashr i64 %d, 63
  %nx = xor i64 %n, %ns
  %na = sub i64 %nx, %ns
  %dx = xor i64 %d, %ds
  %da = sub i64 %dx, %ds
  %q = call i64 @udivmod64(i64 %na, i64 %da, i32 1)
  %qx = xor i64 %q, %ns
  %r = sub i64 %qx, %ns
  ret i64 %r
}

; ==== BEGIN generated from softfloat.c by gen_rt_fp.py (do not edit by hand) ====
%struct.Fmt = type { i32, i32, i32, i32, i32 }
%struct.U = type { i32, i32, i32, i64, i64 }

@FS = internal constant %struct.Fmt { i32 23, i32 8, i32 127, i32 255, i32 20 }, align 4
@FD = internal constant %struct.Fmt { i32 52, i32 11, i32 1023, i32 2047, i32 51 }, align 4

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__addsf3(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i64 @addsub(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1, i32 noundef 0)
  %conv2 = trunc i64 %call to i32
  ret i32 %conv2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: readwrite)
define internal fastcc i64 @addsub(ptr nofree noundef readonly captures(none) %f, i64 noundef %a, i64 noundef %b, i32 noundef range(i32 0, 2) %negb) unnamed_addr nounwind {
entry:
  %x = alloca %struct.U, align 8
  %y = alloca %struct.U, align 8
  %t = alloca %struct.U, align 8
  call fastcc void @unpack(ptr noundef %f, i64 noundef %a, ptr noundef %x)
  call fastcc void @unpack(ptr noundef %f, i64 noundef %b, ptr noundef %y)
  %sign = getelementptr inbounds nuw i8, ptr %y, i32 4
  %0 = load i32, ptr %sign, align 4
  %xor = xor i32 %0, %negb
  store i32 %xor, ptr %sign, align 4
  %1 = load i32, ptr %x, align 8
  %cmp = icmp eq i32 %1, 3
  br i1 %cmp, label %if.then, label %if.end

if.then:                                          ; preds = %entry
  %sign1 = getelementptr inbounds nuw i8, ptr %x, i32 4
  %2 = load i32, ptr %sign1, align 4
  %pay = getelementptr inbounds nuw i8, ptr %x, i32 24
  %3 = load i64, ptr %pay, align 8
  %conv.i.i = sext i32 %2 to i64
  %4 = load i32, ptr %f, align 4
  %EB.i.i = getelementptr inbounds nuw i8, ptr %f, i32 4
  %5 = load i32, ptr %EB.i.i, align 4
  %add.i.i = add nsw i32 %5, %4
  %sh_prom.i.i = zext nneg i32 %add.i.i to i64
  %shl.i.i = shl i64 %conv.i.i, %sh_prom.i.i
  %emax.i.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %6 = load i32, ptr %emax.i.i, align 4
  %conv1.i.i = sext i32 %6 to i64
  %sh_prom3.i.i = zext nneg i32 %4 to i64
  %shl4.i.i = shl i64 %conv1.i.i, %sh_prom3.i.i
  %Q.i.i = getelementptr inbounds nuw i8, ptr %f, i32 16
  %7 = load i32, ptr %Q.i.i, align 4
  %sh_prom.i4.i = zext nneg i32 %7 to i64
  %shl.i5.i = shl nuw i64 1, %sh_prom.i4.i
  %or.i.i = or i64 %shl4.i.i, %3
  %or.i = or i64 %or.i.i, %shl.i.i
  %or2.i = or i64 %or.i, %shl.i5.i
  br label %cleanup112

if.end:                                           ; preds = %entry
  %8 = load i32, ptr %y, align 8
  %cmp3 = icmp eq i32 %8, 3
  br i1 %cmp3, label %if.then4, label %if.end8

if.then4:                                         ; preds = %if.end
  %pay6 = getelementptr inbounds nuw i8, ptr %y, i32 24
  %9 = load i64, ptr %pay6, align 8
  %conv.i.i142 = sext i32 %xor to i64
  %10 = load i32, ptr %f, align 4
  %EB.i.i143 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %11 = load i32, ptr %EB.i.i143, align 4
  %add.i.i144 = add nsw i32 %11, %10
  %sh_prom.i.i145 = zext nneg i32 %add.i.i144 to i64
  %shl.i.i146 = shl i64 %conv.i.i142, %sh_prom.i.i145
  %emax.i.i147 = getelementptr inbounds nuw i8, ptr %f, i32 12
  %12 = load i32, ptr %emax.i.i147, align 4
  %conv1.i.i148 = sext i32 %12 to i64
  %sh_prom3.i.i149 = zext nneg i32 %10 to i64
  %shl4.i.i150 = shl i64 %conv1.i.i148, %sh_prom3.i.i149
  %Q.i.i151 = getelementptr inbounds nuw i8, ptr %f, i32 16
  %13 = load i32, ptr %Q.i.i151, align 4
  %sh_prom.i4.i152 = zext nneg i32 %13 to i64
  %shl.i5.i153 = shl nuw i64 1, %sh_prom.i4.i152
  %or.i.i154 = or i64 %shl4.i.i150, %9
  %or.i155 = or i64 %or.i.i154, %shl.i.i146
  %or2.i156 = or i64 %or.i155, %shl.i5.i153
  br label %cleanup112

if.end8:                                          ; preds = %if.end
  %cmp10 = icmp eq i32 %1, 2
  br i1 %cmp10, label %if.then11, label %if.end22

if.then11:                                        ; preds = %if.end8
  %cmp13 = icmp ne i32 %8, 2
  %sign14 = getelementptr inbounds nuw i8, ptr %x, i32 4
  %14 = load i32, ptr %sign14, align 4
  %cmp16.not = icmp eq i32 %14, %xor
  %or.cond141 = select i1 %cmp13, i1 true, i1 %cmp16.not
  br i1 %or.cond141, label %if.end19, label %if.then17

if.then17:                                        ; preds = %if.then11
  %15 = load i32, ptr %f, align 4
  %emax.i.i.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %16 = load i32, ptr %emax.i.i.i, align 4
  %conv1.i.i.i = sext i32 %16 to i64
  %sh_prom3.i.i.i = zext nneg i32 %15 to i64
  %shl4.i.i.i = shl i64 %conv1.i.i.i, %sh_prom3.i.i.i
  %Q.i.i.i = getelementptr inbounds nuw i8, ptr %f, i32 16
  %17 = load i32, ptr %Q.i.i.i, align 4
  %sh_prom.i4.i.i = zext nneg i32 %17 to i64
  %shl.i5.i.i = shl nuw i64 1, %sh_prom.i4.i.i
  %or2.i.i = or i64 %shl.i5.i.i, %shl4.i.i.i
  br label %cleanup112

if.end19:                                         ; preds = %if.then11
  %conv.i = sext i32 %14 to i64
  %18 = load i32, ptr %f, align 4
  %EB.i = getelementptr inbounds nuw i8, ptr %f, i32 4
  %19 = load i32, ptr %EB.i, align 4
  %add.i = add nsw i32 %19, %18
  %sh_prom.i = zext nneg i32 %add.i to i64
  %shl.i = shl i64 %conv.i, %sh_prom.i
  %emax.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %20 = load i32, ptr %emax.i, align 4
  %conv1.i = sext i32 %20 to i64
  %sh_prom3.i = zext nneg i32 %18 to i64
  %shl4.i = shl i64 %conv1.i, %sh_prom3.i
  %or.i157 = or i64 %shl.i, %shl4.i
  br label %cleanup112

if.end22:                                         ; preds = %if.end8
  %cmp24 = icmp eq i32 %8, 2
  br i1 %cmp24, label %if.then25, label %if.end28

if.then25:                                        ; preds = %if.end22
  %conv.i158 = sext i32 %xor to i64
  %21 = load i32, ptr %f, align 4
  %EB.i159 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %22 = load i32, ptr %EB.i159, align 4
  %add.i160 = add nsw i32 %22, %21
  %sh_prom.i161 = zext nneg i32 %add.i160 to i64
  %shl.i162 = shl i64 %conv.i158, %sh_prom.i161
  %emax.i163 = getelementptr inbounds nuw i8, ptr %f, i32 12
  %23 = load i32, ptr %emax.i163, align 4
  %conv1.i164 = sext i32 %23 to i64
  %sh_prom3.i165 = zext nneg i32 %21 to i64
  %shl4.i166 = shl i64 %conv1.i164, %sh_prom3.i165
  %or.i167 = or i64 %shl.i162, %shl4.i166
  br label %cleanup112

if.end28:                                         ; preds = %if.end22
  %cmp33 = icmp eq i32 %8, 0
  %24 = or i32 %8, %1
  %or.cond = icmp eq i32 %24, 0
  br i1 %or.cond, label %if.then34, label %if.end38

if.then34:                                        ; preds = %if.end28
  %sign35 = getelementptr inbounds nuw i8, ptr %x, i32 4
  %25 = load i32, ptr %sign35, align 4
  %and = and i32 %25, %xor
  %conv.i168 = sext i32 %and to i64
  %26 = load i32, ptr %f, align 4
  %EB.i169 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %27 = load i32, ptr %EB.i169, align 4
  %add.i170 = add nsw i32 %27, %26
  %sh_prom.i171 = zext nneg i32 %add.i170 to i64
  %shl.i172 = shl i64 %conv.i168, %sh_prom.i171
  br label %cleanup112

if.end38:                                         ; preds = %if.end28
  %cmp30 = icmp eq i32 %1, 0
  br i1 %cmp30, label %if.then41, label %if.end43

if.then41:                                        ; preds = %if.end38
  %call42 = call fastcc i64 @repack(ptr noundef %f, ptr noundef %y)
  br label %cleanup112

if.end43:                                         ; preds = %if.end38
  br i1 %cmp33, label %if.then46, label %if.end48

if.then46:                                        ; preds = %if.end43
  %call47 = call fastcc i64 @repack(ptr noundef %f, ptr noundef %x)
  br label %cleanup112

if.end48:                                         ; preds = %if.end43
  %e = getelementptr inbounds nuw i8, ptr %x, i32 8
  %28 = load i32, ptr %e, align 8
  %e49 = getelementptr inbounds nuw i8, ptr %y, i32 8
  %29 = load i32, ptr %e49, align 8
  %cmp50 = icmp slt i32 %28, %29
  br i1 %cmp50, label %if.then57, label %lor.lhs.false

lor.lhs.false:                                    ; preds = %if.end48
  %cmp53 = icmp eq i32 %28, %29
  br i1 %cmp53, label %land.lhs.true54, label %if.end58

land.lhs.true54:                                  ; preds = %lor.lhs.false
  %m = getelementptr inbounds nuw i8, ptr %x, i32 16
  %30 = load i64, ptr %m, align 8
  %m55 = getelementptr inbounds nuw i8, ptr %y, i32 16
  %31 = load i64, ptr %m55, align 8
  %cmp56 = icmp ult i64 %30, %31
  br i1 %cmp56, label %if.then57, label %if.then62

if.then57:                                        ; preds = %land.lhs.true54, %if.end48
  call void @llvm.memcpy.p0.p0.i32(ptr noundef nonnull align 8 dereferenceable(32) %t, ptr noundef nonnull align 8 dereferenceable(32) %x, i32 32, i1 false)
  call void @llvm.memcpy.p0.p0.i32(ptr noundef nonnull align 8 dereferenceable(32) %x, ptr noundef nonnull align 8 dereferenceable(32) %y, i32 32, i1 false)
  call void @llvm.memcpy.p0.p0.i32(ptr noundef nonnull align 8 dereferenceable(32) %y, ptr noundef nonnull align 8 dereferenceable(32) %t, i32 32, i1 false)
  %.pre = load i32, ptr %e, align 8
  %.pre177 = load i32, ptr %e49, align 8
  br label %if.end58

if.end58:                                         ; preds = %if.then57, %lor.lhs.false
  %32 = phi i32 [ %.pre177, %if.then57 ], [ %29, %lor.lhs.false ]
  %33 = phi i32 [ %.pre, %if.then57 ], [ %28, %lor.lhs.false ]
  %sub = sub nsw i32 %33, %32
  %cmp61 = icmp eq i32 %33, %32
  br i1 %cmp61, label %if.then62, label %if.else

if.then62:                                        ; preds = %land.lhs.true54, %if.end58
  %34 = phi i32 [ %33, %if.end58 ], [ %28, %land.lhs.true54 ]
  %m63 = getelementptr inbounds nuw i8, ptr %y, i32 16
  %35 = load i64, ptr %m63, align 8
  br label %if.end75

if.else:                                          ; preds = %if.end58
  %cmp64 = icmp sgt i32 %sub, 63
  br i1 %cmp64, label %if.end75, label %if.else66

if.else66:                                        ; preds = %if.else
  %m67 = getelementptr inbounds nuw i8, ptr %y, i32 16
  %36 = load i64, ptr %m67, align 8
  %sh_prom = zext i32 %sub to i64
  %shr = lshr i64 %36, %sh_prom
  %notmask = shl nsw i64 -1, %sh_prom
  %sub70 = xor i64 %notmask, -1
  %and71 = and i64 %36, %sub70
  %cmp72 = icmp ne i64 %and71, 0
  %conv73 = zext i1 %cmp72 to i64
  %or = or i64 %shr, %conv73
  br label %if.end75

if.end75:                                         ; preds = %if.else, %if.else66, %if.then62
  %37 = phi i32 [ %34, %if.then62 ], [ %33, %if.else66 ], [ %33, %if.else ]
  %mb.0 = phi i64 [ %35, %if.then62 ], [ %or, %if.else66 ], [ 1, %if.else ]
  %sign79 = getelementptr inbounds nuw i8, ptr %x, i32 4
  %38 = load i32, ptr %sign79, align 4
  %39 = load i32, ptr %sign, align 4
  %cmp81 = icmp eq i32 %38, %39
  %m84 = getelementptr inbounds nuw i8, ptr %x, i32 16
  %40 = load i64, ptr %m84, align 8
  br i1 %cmp81, label %if.then83, label %if.else94

if.then83:                                        ; preds = %if.end75
  %add = add i64 %40, %mb.0
  %cmp86 = icmp ult i64 %add, %40
  br i1 %cmp86, label %if.then88, label %if.end106

if.then88:                                        ; preds = %if.then83
  %shr89 = lshr i64 %add, 1
  %and91 = and i64 %add, 1
  %or90 = or i64 %and91, %shr89
  %or92 = or disjoint i64 %or90, -9223372036854775808
  %inc = add nsw i32 %37, 1
  br label %if.end106

if.else94:                                        ; preds = %if.end75
  %cmp97 = icmp eq i64 %40, %mb.0
  br i1 %cmp97, label %cleanup112, label %if.end101

if.end101:                                        ; preds = %if.else94
  %sub96 = sub i64 %40, %mb.0
  %call102 = tail call fastcc i32 @clz64(i64 noundef %sub96)
  %sh_prom103 = zext nneg i32 %call102 to i64
  %shl104 = shl i64 %sub96, %sh_prom103
  %sub105 = sub nsw i32 %37, %call102
  br label %if.end106

if.end106:                                        ; preds = %if.then83, %if.then88, %if.end101
  %e76.0 = phi i32 [ %inc, %if.then88 ], [ %37, %if.then83 ], [ %sub105, %if.end101 ]
  %m78.0 = phi i64 [ %or92, %if.then88 ], [ %add, %if.then83 ], [ %shl104, %if.end101 ]
  %call108 = tail call fastcc i64 @round_pack(ptr noundef %f, i32 noundef %38, i32 noundef %e76.0, i64 noundef %m78.0)
  br label %cleanup112

cleanup112:                                       ; preds = %if.else94, %if.end106, %if.then46, %if.then41, %if.then34, %if.then25, %if.end19, %if.then17, %if.then4, %if.then
  %retval.1 = phi i64 [ %or2.i, %if.then ], [ %or2.i156, %if.then4 ], [ %or2.i.i, %if.then17 ], [ %or.i157, %if.end19 ], [ %or.i167, %if.then25 ], [ %shl.i172, %if.then34 ], [ %call42, %if.then41 ], [ %call47, %if.then46 ], [ %call108, %if.end106 ], [ 0, %if.else94 ]
  ret i64 %retval.1
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__subsf3(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i64 @addsub(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1, i32 noundef 1)
  %conv2 = trunc i64 %call to i32
  ret i32 %conv2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__mulsf3(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i64 @mul(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %conv2 = trunc i64 %call to i32
  ret i32 %conv2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: readwrite)
define internal fastcc i64 @mul(ptr nofree noundef readonly captures(none) %f, i64 noundef %a, i64 noundef %b) unnamed_addr nounwind {
entry:
  %x = alloca %struct.U, align 8
  %y = alloca %struct.U, align 8
  call fastcc void @unpack(ptr noundef %f, i64 noundef %a, ptr noundef %x)
  call fastcc void @unpack(ptr noundef %f, i64 noundef %b, ptr noundef %y)
  %sign1 = getelementptr inbounds nuw i8, ptr %x, i32 4
  %0 = load i32, ptr %sign1, align 4
  %sign2 = getelementptr inbounds nuw i8, ptr %y, i32 4
  %1 = load i32, ptr %sign2, align 4
  %xor = xor i32 %1, %0
  %2 = load i32, ptr %x, align 8
  %cmp = icmp eq i32 %2, 3
  br i1 %cmp, label %if.then, label %if.end

if.then:                                          ; preds = %entry
  %pay = getelementptr inbounds nuw i8, ptr %x, i32 24
  %3 = load i64, ptr %pay, align 8
  %conv.i.i = sext i32 %xor to i64
  %4 = load i32, ptr %f, align 4
  %EB.i.i = getelementptr inbounds nuw i8, ptr %f, i32 4
  %5 = load i32, ptr %EB.i.i, align 4
  %add.i.i = add nsw i32 %5, %4
  %sh_prom.i.i = zext nneg i32 %add.i.i to i64
  %shl.i.i = shl i64 %conv.i.i, %sh_prom.i.i
  %emax.i.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %6 = load i32, ptr %emax.i.i, align 4
  %conv1.i.i = sext i32 %6 to i64
  %sh_prom3.i.i = zext nneg i32 %4 to i64
  %shl4.i.i = shl i64 %conv1.i.i, %sh_prom3.i.i
  %Q.i.i = getelementptr inbounds nuw i8, ptr %f, i32 16
  %7 = load i32, ptr %Q.i.i, align 4
  %sh_prom.i4.i = zext nneg i32 %7 to i64
  %shl.i5.i = shl nuw i64 1, %sh_prom.i4.i
  %or.i.i = or i64 %shl4.i.i, %3
  %or.i = or i64 %or.i.i, %shl.i.i
  %or2.i = or i64 %or.i, %shl.i5.i
  br label %cleanup

if.end:                                           ; preds = %entry
  %8 = load i32, ptr %y, align 8
  %cmp4 = icmp eq i32 %8, 3
  br i1 %cmp4, label %if.then5, label %if.end8

if.then5:                                         ; preds = %if.end
  %pay6 = getelementptr inbounds nuw i8, ptr %y, i32 24
  %9 = load i64, ptr %pay6, align 8
  %conv.i.i61 = sext i32 %xor to i64
  %10 = load i32, ptr %f, align 4
  %EB.i.i62 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %11 = load i32, ptr %EB.i.i62, align 4
  %add.i.i63 = add nsw i32 %11, %10
  %sh_prom.i.i64 = zext nneg i32 %add.i.i63 to i64
  %shl.i.i65 = shl i64 %conv.i.i61, %sh_prom.i.i64
  %emax.i.i66 = getelementptr inbounds nuw i8, ptr %f, i32 12
  %12 = load i32, ptr %emax.i.i66, align 4
  %conv1.i.i67 = sext i32 %12 to i64
  %sh_prom3.i.i68 = zext nneg i32 %10 to i64
  %shl4.i.i69 = shl i64 %conv1.i.i67, %sh_prom3.i.i68
  %Q.i.i70 = getelementptr inbounds nuw i8, ptr %f, i32 16
  %13 = load i32, ptr %Q.i.i70, align 4
  %sh_prom.i4.i71 = zext nneg i32 %13 to i64
  %shl.i5.i72 = shl nuw i64 1, %sh_prom.i4.i71
  %or.i.i73 = or i64 %shl4.i.i69, %9
  %or.i74 = or i64 %or.i.i73, %shl.i.i65
  %or2.i75 = or i64 %or.i74, %shl.i5.i72
  br label %cleanup

if.end8:                                          ; preds = %if.end
  %cmp10 = icmp eq i32 %2, 2
  %cmp12 = icmp eq i32 %8, 2
  %or.cond = or i1 %cmp10, %cmp12
  %cmp15 = icmp eq i32 %2, 0
  %cmp18 = icmp eq i32 %8, 0
  %or.cond46 = or i1 %cmp15, %cmp18
  br i1 %or.cond, label %if.then13, label %if.end23

if.then13:                                        ; preds = %if.end8
  br i1 %or.cond46, label %if.then19, label %if.end21

if.then19:                                        ; preds = %if.then13
  %14 = load i32, ptr %f, align 4
  %emax.i.i.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %15 = load i32, ptr %emax.i.i.i, align 4
  %conv1.i.i.i = sext i32 %15 to i64
  %sh_prom3.i.i.i = zext nneg i32 %14 to i64
  %shl4.i.i.i = shl i64 %conv1.i.i.i, %sh_prom3.i.i.i
  %Q.i.i.i = getelementptr inbounds nuw i8, ptr %f, i32 16
  %16 = load i32, ptr %Q.i.i.i, align 4
  %sh_prom.i4.i.i = zext nneg i32 %16 to i64
  %shl.i5.i.i = shl nuw i64 1, %sh_prom.i4.i.i
  %or2.i.i = or i64 %shl.i5.i.i, %shl4.i.i.i
  br label %cleanup

if.end21:                                         ; preds = %if.then13
  %conv.i = sext i32 %xor to i64
  %17 = load i32, ptr %f, align 4
  %EB.i = getelementptr inbounds nuw i8, ptr %f, i32 4
  %18 = load i32, ptr %EB.i, align 4
  %add.i = add nsw i32 %18, %17
  %sh_prom.i = zext nneg i32 %add.i to i64
  %shl.i = shl i64 %conv.i, %sh_prom.i
  %emax.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %19 = load i32, ptr %emax.i, align 4
  %conv1.i = sext i32 %19 to i64
  %sh_prom3.i = zext nneg i32 %17 to i64
  %shl4.i = shl i64 %conv1.i, %sh_prom3.i
  %or.i76 = or i64 %shl.i, %shl4.i
  br label %cleanup

if.end23:                                         ; preds = %if.end8
  br i1 %or.cond46, label %if.then29, label %if.end31

if.then29:                                        ; preds = %if.end23
  %conv.i77 = sext i32 %xor to i64
  %20 = load i32, ptr %f, align 4
  %EB.i78 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %21 = load i32, ptr %EB.i78, align 4
  %add.i79 = add nsw i32 %21, %20
  %sh_prom.i80 = zext nneg i32 %add.i79 to i64
  %shl.i81 = shl i64 %conv.i77, %sh_prom.i80
  br label %cleanup

if.end31:                                         ; preds = %if.end23
  %m = getelementptr inbounds nuw i8, ptr %x, i32 16
  %22 = load i64, ptr %m, align 8
  %m32 = getelementptr inbounds nuw i8, ptr %y, i32 16
  %23 = load i64, ptr %m32, align 8
  %and.i = and i64 %22, 4294967295
  %shr.i = lshr i64 %22, 32
  %and1.i = and i64 %23, 4294967295
  %shr2.i = lshr i64 %23, 32
  %mul.i = mul nuw i64 %and1.i, %and.i
  %mul3.i = mul nuw i64 %shr2.i, %and.i
  %mul4.i = mul nuw i64 %and1.i, %shr.i
  %mul5.i = mul nuw i64 %shr2.i, %shr.i
  %shr6.i = lshr i64 %mul.i, 32
  %and7.i = and i64 %mul3.i, 4294967295
  %add.i82 = add nuw nsw i64 %shr6.i, %and7.i
  %and8.i = and i64 %mul4.i, 4294967295
  %add9.i = add nuw nsw i64 %add.i82, %and8.i
  %and10.i = and i64 %mul.i, 4294967295
  %shl.i83 = shl i64 %add9.i, 32
  %or.i84 = or disjoint i64 %shl.i83, %and10.i
  %shr11.i = lshr i64 %mul3.i, 32
  %add12.i = add nuw i64 %shr11.i, %mul5.i
  %shr13.i = lshr i64 %mul4.i, 32
  %add14.i = add nuw i64 %add12.i, %shr13.i
  %shr15.i = lshr i64 %add9.i, 32
  %add16.i = add nuw i64 %add14.i, %shr15.i
  %e33 = getelementptr inbounds nuw i8, ptr %x, i32 8
  %24 = load i32, ptr %e33, align 8
  %e34 = getelementptr inbounds nuw i8, ptr %y, i32 8
  %25 = load i32, ptr %e34, align 8
  %add = add nsw i32 %25, %24
  %tobool.not = icmp sgt i64 %add16.i, -1
  %or = tail call i64 @llvm.fshl.i64(i64 %add16.i, i64 %shl.i83, i64 1)
  %hi.0 = select i1 %tobool.not, i64 %or, i64 %add16.i
  %shl38 = zext i1 %tobool.not to i64
  %lo.0 = shl i64 %or.i84, %shl38
  %not.tobool.not = xor i1 %tobool.not, true
  %add35 = zext i1 %not.tobool.not to i32
  %e.0 = add nsw i32 %add, %add35
  %cmp40 = icmp ne i64 %lo.0, 0
  %conv41 = zext i1 %cmp40 to i64
  %or42 = or i64 %hi.0, %conv41
  %call43 = tail call fastcc i64 @round_pack(ptr noundef %f, i32 noundef %xor, i32 noundef %e.0, i64 noundef %or42)
  br label %cleanup

cleanup:                                          ; preds = %if.end31, %if.then29, %if.end21, %if.then19, %if.then5, %if.then
  %retval.0 = phi i64 [ %or2.i, %if.then ], [ %or2.i75, %if.then5 ], [ %or2.i.i, %if.then19 ], [ %or.i76, %if.end21 ], [ %shl.i81, %if.then29 ], [ %call43, %if.end31 ]
  ret i64 %retval.0
}

; Function Attrs: nofree norecurse nosync nounwind optsize memory(none)
define dso_local i32 @__divsf3(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i64 @divide(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %conv2 = trunc i64 %call to i32
  ret i32 %conv2
}

; Function Attrs: nofree norecurse nosync nounwind optsize memory(argmem: readwrite)
define internal fastcc i64 @divide(ptr nofree noundef readonly captures(none) %f, i64 noundef %a, i64 noundef %b) unnamed_addr nounwind {
entry:
  %x = alloca %struct.U, align 8
  %y = alloca %struct.U, align 8
  call fastcc void @unpack(ptr noundef %f, i64 noundef %a, ptr noundef %x)
  call fastcc void @unpack(ptr noundef %f, i64 noundef %b, ptr noundef %y)
  %sign1 = getelementptr inbounds nuw i8, ptr %x, i32 4
  %0 = load i32, ptr %sign1, align 4
  %sign2 = getelementptr inbounds nuw i8, ptr %y, i32 4
  %1 = load i32, ptr %sign2, align 4
  %xor = xor i32 %1, %0
  %2 = load i32, ptr %x, align 8
  %cmp = icmp eq i32 %2, 3
  br i1 %cmp, label %if.then, label %if.end

if.then:                                          ; preds = %entry
  %pay = getelementptr inbounds nuw i8, ptr %x, i32 24
  %3 = load i64, ptr %pay, align 8
  %conv.i.i = sext i32 %0 to i64
  %4 = load i32, ptr %f, align 4
  %EB.i.i = getelementptr inbounds nuw i8, ptr %f, i32 4
  %5 = load i32, ptr %EB.i.i, align 4
  %add.i.i = add nsw i32 %5, %4
  %sh_prom.i.i = zext nneg i32 %add.i.i to i64
  %shl.i.i = shl i64 %conv.i.i, %sh_prom.i.i
  %emax.i.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %6 = load i32, ptr %emax.i.i, align 4
  %conv1.i.i = sext i32 %6 to i64
  %sh_prom3.i.i = zext nneg i32 %4 to i64
  %shl4.i.i = shl i64 %conv1.i.i, %sh_prom3.i.i
  %Q.i.i = getelementptr inbounds nuw i8, ptr %f, i32 16
  %7 = load i32, ptr %Q.i.i, align 4
  %sh_prom.i4.i = zext nneg i32 %7 to i64
  %shl.i5.i = shl nuw i64 1, %sh_prom.i4.i
  %or.i.i = or i64 %shl4.i.i, %3
  %or.i = or i64 %or.i.i, %shl.i.i
  %or2.i = or i64 %or.i, %shl.i5.i
  br label %cleanup

if.end:                                           ; preds = %entry
  %8 = load i32, ptr %y, align 8
  %cmp5 = icmp eq i32 %8, 3
  br i1 %cmp5, label %if.then6, label %if.end10

if.then6:                                         ; preds = %if.end
  %pay8 = getelementptr inbounds nuw i8, ptr %y, i32 24
  %9 = load i64, ptr %pay8, align 8
  %conv.i.i88 = sext i32 %1 to i64
  %10 = load i32, ptr %f, align 4
  %EB.i.i89 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %11 = load i32, ptr %EB.i.i89, align 4
  %add.i.i90 = add nsw i32 %11, %10
  %sh_prom.i.i91 = zext nneg i32 %add.i.i90 to i64
  %shl.i.i92 = shl i64 %conv.i.i88, %sh_prom.i.i91
  %emax.i.i93 = getelementptr inbounds nuw i8, ptr %f, i32 12
  %12 = load i32, ptr %emax.i.i93, align 4
  %conv1.i.i94 = sext i32 %12 to i64
  %sh_prom3.i.i95 = zext nneg i32 %10 to i64
  %shl4.i.i96 = shl i64 %conv1.i.i94, %sh_prom3.i.i95
  %Q.i.i97 = getelementptr inbounds nuw i8, ptr %f, i32 16
  %13 = load i32, ptr %Q.i.i97, align 4
  %sh_prom.i4.i98 = zext nneg i32 %13 to i64
  %shl.i5.i99 = shl nuw i64 1, %sh_prom.i4.i98
  %or.i.i100 = or i64 %shl4.i.i96, %9
  %or.i101 = or i64 %or.i.i100, %shl.i.i92
  %or2.i102 = or i64 %or.i101, %shl.i5.i99
  br label %cleanup

if.end10:                                         ; preds = %if.end
  %cmp12 = icmp eq i32 %2, 2
  br i1 %cmp12, label %if.then13, label %if.end20

if.then13:                                        ; preds = %if.end10
  %cmp15 = icmp eq i32 %8, 2
  br i1 %cmp15, label %if.then16, label %if.end18

if.then16:                                        ; preds = %if.then13
  %14 = load i32, ptr %f, align 4
  %emax.i.i.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %15 = load i32, ptr %emax.i.i.i, align 4
  %conv1.i.i.i = sext i32 %15 to i64
  %sh_prom3.i.i.i = zext nneg i32 %14 to i64
  %shl4.i.i.i = shl i64 %conv1.i.i.i, %sh_prom3.i.i.i
  %Q.i.i.i = getelementptr inbounds nuw i8, ptr %f, i32 16
  %16 = load i32, ptr %Q.i.i.i, align 4
  %sh_prom.i4.i.i = zext nneg i32 %16 to i64
  %shl.i5.i.i = shl nuw i64 1, %sh_prom.i4.i.i
  %or2.i.i = or i64 %shl.i5.i.i, %shl4.i.i.i
  br label %cleanup

if.end18:                                         ; preds = %if.then13
  %conv.i = sext i32 %xor to i64
  %17 = load i32, ptr %f, align 4
  %EB.i = getelementptr inbounds nuw i8, ptr %f, i32 4
  %18 = load i32, ptr %EB.i, align 4
  %add.i = add nsw i32 %18, %17
  %sh_prom.i = zext nneg i32 %add.i to i64
  %shl.i = shl i64 %conv.i, %sh_prom.i
  %emax.i = getelementptr inbounds nuw i8, ptr %f, i32 12
  %19 = load i32, ptr %emax.i, align 4
  %conv1.i = sext i32 %19 to i64
  %sh_prom3.i = zext nneg i32 %17 to i64
  %shl4.i = shl i64 %conv1.i, %sh_prom3.i
  %or.i103 = or i64 %shl.i, %shl4.i
  br label %cleanup

if.end20:                                         ; preds = %if.end10
  switch i32 %8, label %if.end35 [
    i32 2, label %if.then23
    i32 0, label %if.then28
  ]

if.then23:                                        ; preds = %if.end20
  %conv.i104 = sext i32 %xor to i64
  %20 = load i32, ptr %f, align 4
  %EB.i105 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %21 = load i32, ptr %EB.i105, align 4
  %add.i106 = add nsw i32 %21, %20
  %sh_prom.i107 = zext nneg i32 %add.i106 to i64
  %shl.i108 = shl i64 %conv.i104, %sh_prom.i107
  br label %cleanup

if.then28:                                        ; preds = %if.end20
  %cmp30 = icmp eq i32 %2, 0
  br i1 %cmp30, label %if.then31, label %if.end33

if.then31:                                        ; preds = %if.then28
  %22 = load i32, ptr %f, align 4
  %emax.i.i.i109 = getelementptr inbounds nuw i8, ptr %f, i32 12
  %23 = load i32, ptr %emax.i.i.i109, align 4
  %conv1.i.i.i110 = sext i32 %23 to i64
  %sh_prom3.i.i.i111 = zext nneg i32 %22 to i64
  %shl4.i.i.i112 = shl i64 %conv1.i.i.i110, %sh_prom3.i.i.i111
  %Q.i.i.i113 = getelementptr inbounds nuw i8, ptr %f, i32 16
  %24 = load i32, ptr %Q.i.i.i113, align 4
  %sh_prom.i4.i.i114 = zext nneg i32 %24 to i64
  %shl.i5.i.i115 = shl nuw i64 1, %sh_prom.i4.i.i114
  %or2.i.i116 = or i64 %shl.i5.i.i115, %shl4.i.i.i112
  br label %cleanup

if.end33:                                         ; preds = %if.then28
  %conv.i117 = sext i32 %xor to i64
  %25 = load i32, ptr %f, align 4
  %EB.i118 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %26 = load i32, ptr %EB.i118, align 4
  %add.i119 = add nsw i32 %26, %25
  %sh_prom.i120 = zext nneg i32 %add.i119 to i64
  %shl.i121 = shl i64 %conv.i117, %sh_prom.i120
  %emax.i122 = getelementptr inbounds nuw i8, ptr %f, i32 12
  %27 = load i32, ptr %emax.i122, align 4
  %conv1.i123 = sext i32 %27 to i64
  %sh_prom3.i124 = zext nneg i32 %25 to i64
  %shl4.i125 = shl i64 %conv1.i123, %sh_prom3.i124
  %or.i126 = or i64 %shl.i121, %shl4.i125
  br label %cleanup

if.end35:                                         ; preds = %if.end20
  %cmp37 = icmp eq i32 %2, 0
  br i1 %cmp37, label %if.then38, label %if.end40

if.then38:                                        ; preds = %if.end35
  %conv.i127 = sext i32 %xor to i64
  %28 = load i32, ptr %f, align 4
  %EB.i128 = getelementptr inbounds nuw i8, ptr %f, i32 4
  %29 = load i32, ptr %EB.i128, align 4
  %add.i129 = add nsw i32 %29, %28
  %sh_prom.i130 = zext nneg i32 %add.i129 to i64
  %shl.i131 = shl i64 %conv.i127, %sh_prom.i130
  br label %cleanup

if.end40:                                         ; preds = %if.end35
  %m = getelementptr inbounds nuw i8, ptr %x, i32 16
  %30 = load i64, ptr %m, align 8
  %shr = lshr i64 %30, 1
  %m41 = getelementptr inbounds nuw i8, ptr %y, i32 16
  %31 = load i64, ptr %m41, align 8
  %shr42 = lshr i64 %31, 1
  br label %for.body

for.cond.cleanup:                                 ; preds = %for.body
  %e48 = getelementptr inbounds nuw i8, ptr %x, i32 8
  %32 = load i32, ptr %e48, align 8
  %e49 = getelementptr inbounds nuw i8, ptr %y, i32 8
  %33 = load i32, ptr %e49, align 8
  %tobool.not = icmp ult i64 %shl, 4611686018427387904
  %q.2.v = select i1 %tobool.not, i64 2, i64 1
  %q.2 = shl i64 %q.1, %q.2.v
  %dec = sext i1 %tobool.not to i32
  %sub50 = add i32 %32, %dec
  %e.0 = sub i32 %sub50, %33
  %cmp56 = icmp ne i64 %shl47, 0
  %conv57 = zext i1 %cmp56 to i64
  %or58 = or disjoint i64 %q.2, %conv57
  %call59 = tail call fastcc i64 @round_pack(ptr noundef %f, i32 noundef %xor, i32 noundef %e.0, i64 noundef %or58)
  br label %cleanup

for.body:                                         ; preds = %if.end40, %for.body
  %i.0134 = phi i32 [ 0, %if.end40 ], [ %inc, %for.body ]
  %q.0133 = phi i64 [ 0, %if.end40 ], [ %q.1, %for.body ]
  %r.0132 = phi i64 [ %shr, %if.end40 ], [ %shl47, %for.body ]
  %shl = shl i64 %q.0133, 1
  %cmp44.not = icmp uge i64 %r.0132, %shr42
  %sub = select i1 %cmp44.not, i64 %shr42, i64 0
  %r.1 = sub nuw i64 %r.0132, %sub
  %or = zext i1 %cmp44.not to i64
  %q.1 = or disjoint i64 %shl, %or
  %shl47 = shl i64 %r.1, 1
  %inc = add nuw nsw i32 %i.0134, 1
  %exitcond.not = icmp eq i32 %inc, 63
  br i1 %exitcond.not, label %for.cond.cleanup, label %for.body

cleanup:                                          ; preds = %for.cond.cleanup, %if.then38, %if.end33, %if.then31, %if.then23, %if.end18, %if.then16, %if.then6, %if.then
  %retval.0 = phi i64 [ %or2.i, %if.then ], [ %or2.i102, %if.then6 ], [ %or2.i.i, %if.then16 ], [ %or.i103, %if.end18 ], [ %shl.i108, %if.then23 ], [ %or2.i.i116, %if.then31 ], [ %or.i126, %if.end33 ], [ %shl.i131, %if.then38 ], [ %call59, %for.cond.cleanup ]
  ret i64 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__adddf3(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @addsub(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b, i32 noundef 0)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__subdf3(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @addsub(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b, i32 noundef 1)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__muldf3(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @mul(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  ret i64 %call
}

; Function Attrs: nofree norecurse nosync nounwind optsize memory(none)
define dso_local i64 @__divdf3(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @divide(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__eqsf2(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %cmp3 = icmp eq i32 %call, 2
  %cond = select i1 %cmp3, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: read)
define internal fastcc range(i32 -1, 3) i32 @cmp(ptr nofree noundef readonly captures(none) %f, i64 noundef %a, i64 noundef %b) unnamed_addr nounwind {
entry:
  %0 = load i32, ptr %f, align 4
  %EB = getelementptr inbounds nuw i8, ptr %f, i32 4
  %1 = load i32, ptr %EB, align 4
  %add = add nsw i32 %1, %0
  %sh_prom = zext nneg i32 %add to i64
  %shl = shl nuw i64 1, %sh_prom
  %sub = add i64 %shl, -1
  %and = and i64 %sub, %a
  %and6 = and i64 %sub, %b
  %emax = getelementptr inbounds nuw i8, ptr %f, i32 12
  %2 = load i32, ptr %emax, align 4
  %conv = sext i32 %2 to i64
  %sh_prom8 = zext nneg i32 %0 to i64
  %shl9 = shl i64 %conv, %sh_prom8
  %cmp = icmp ugt i64 %and, %shl9
  %cmp11 = icmp ugt i64 %and6, %shl9
  %or.cond62 = or i1 %cmp, %cmp11
  br i1 %or.cond62, label %cleanup39, label %if.end

if.end:                                           ; preds = %entry
  %and13 = and i64 %shl, %a
  %cmp14 = icmp ne i64 %and13, 0
  %3 = or i64 %b, %a
  %4 = and i64 %sub, %3
  %or.cond = icmp eq i64 %4, 0
  br i1 %or.cond, label %cleanup39, label %if.end24

if.end24:                                         ; preds = %if.end
  %5 = lshr i64 %b, %sh_prom
  %6 = trunc i64 %5 to i1
  %7 = xor i1 %cmp14, %6
  br i1 %7, label %if.then27, label %if.end28

if.then27:                                        ; preds = %if.end24
  %cond = select i1 %cmp14, i32 -1, i32 1
  br label %cleanup39

if.end28:                                         ; preds = %if.end24
  %cmp29 = icmp eq i64 %and, %and6
  br i1 %cmp29, label %cleanup39, label %if.end32

if.end32:                                         ; preds = %if.end28
  %8 = icmp samesign uge i64 %and, %and6
  %cmp35.not = xor i1 %cmp14, %8
  %cond37 = select i1 %cmp35.not, i32 1, i32 -1
  br label %cleanup39

cleanup39:                                        ; preds = %if.then27, %if.end32, %if.end, %if.end28, %entry
  %retval.1 = phi i32 [ 2, %entry ], [ %cond37, %if.end32 ], [ %cond, %if.then27 ], [ 0, %if.end ], [ 0, %if.end28 ]
  ret i32 %retval.1
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__nesf2(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %cmp3 = icmp eq i32 %call, 2
  %cond = select i1 %cmp3, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__ltsf2(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__lesf2(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__gtsf2(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 -1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__gesf2(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 -1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__cmpsf2(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 0, 2) i32 @__unordsf2(i32 noundef %a, i32 noundef %b) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %conv1 = zext i32 %b to i64
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FS, i64 noundef %conv, i64 noundef %conv1)
  %cmp = icmp eq i32 %call, 2
  %conv2 = zext i1 %cmp to i32
  ret i32 %conv2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__eqdf2(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  %cmp1 = icmp eq i32 %call, 2
  %cond = select i1 %cmp1, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__nedf2(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  %cmp1 = icmp eq i32 %call, 2
  %cond = select i1 %cmp1, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__ltdf2(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__ledf2(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__gtdf2(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 -1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__gedf2(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 -1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 -1, 3) i32 @__cmpdf2(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  %cmp = icmp eq i32 %call, 2
  %cond = select i1 %cmp, i32 1, i32 %call
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local range(i32 0, 2) i32 @__unorddf2(i64 noundef %a, i64 noundef %b) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @cmp(ptr noundef nonnull @FD, i64 noundef %a, i64 noundef %b)
  %cmp = icmp eq i32 %call, 2
  %conv = zext i1 %cmp to i32
  ret i32 %conv
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__floatsisf(i32 noundef %v) local_unnamed_addr nounwind {
entry:
  %cond.in = tail call i32 @llvm.abs.i32(i32 %v, i1 false)
  %cond = zext i32 %cond.in to i64
  %v.lobit = lshr i32 %v, 31
  %call = tail call fastcc i64 @from_u64(ptr noundef nonnull @FS, i32 noundef %v.lobit, i64 noundef %cond)
  %conv5 = trunc i64 %call to i32
  ret i32 %conv5
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: read)
define internal fastcc i64 @from_u64(ptr nofree noundef readonly captures(none) %f, i32 noundef range(i32 0, 2) %sign, i64 noundef %v) unnamed_addr nounwind {
entry:
  %tobool.not = icmp eq i64 %v, 0
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  %call1 = tail call fastcc i32 @clz64(i64 noundef %v)
  %sub = xor i32 %call1, 63
  %sh_prom = zext nneg i32 %call1 to i64
  %shl = shl i64 %v, %sh_prom
  %call2 = tail call fastcc i64 @round_pack(ptr noundef %f, i32 noundef %sign, i32 noundef %sub, i64 noundef %shl)
  br label %return

return:                                           ; preds = %entry, %if.end
  %retval.0 = phi i64 [ %call2, %if.end ], [ 0, %entry ]
  ret i64 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__floatunsisf(i32 noundef %v) local_unnamed_addr nounwind {
entry:
  %and = and i32 %v, -2
  %tobool.not4 = icmp slt i32 %v, 0
  %cond = select i1 %tobool.not4, i32 %and, i32 %v
  %conv = zext i32 %cond to i64
  %call = tail call fastcc i64 @from_u64(ptr noundef nonnull @FS, i32 noundef 0, i64 noundef %conv)
  %conv1 = trunc i64 %call to i32
  ret i32 %conv1
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__floatdisf(i64 noundef %v) local_unnamed_addr nounwind {
entry:
  %cond = tail call i64 @llvm.abs.i64(i64 %v, i1 false)
  %v.lobit = lshr i64 %v, 63
  %conv = trunc nuw nsw i64 %v.lobit to i32
  %call = tail call fastcc i64 @from_u64(ptr noundef nonnull @FS, i32 noundef %conv, i64 noundef %cond)
  %conv3 = trunc i64 %call to i32
  ret i32 %conv3
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__floatundisf(i64 noundef %v) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @from_u64(ptr noundef nonnull @FS, i32 noundef 0, i64 noundef %v)
  %conv = trunc i64 %call to i32
  ret i32 %conv
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__floatsidf(i32 noundef %v) local_unnamed_addr nounwind {
entry:
  %cond.in = tail call i32 @llvm.abs.i32(i32 %v, i1 false)
  %cond = zext i32 %cond.in to i64
  %v.lobit = lshr i32 %v, 31
  %call = tail call fastcc i64 @from_u64(ptr noundef nonnull @FD, i32 noundef %v.lobit, i64 noundef %cond)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__floatunsidf(i32 noundef %v) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %v to i64
  %call = tail call fastcc i64 @from_u64(ptr noundef nonnull @FD, i32 noundef 0, i64 noundef %conv)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__floatdidf(i64 noundef %v) local_unnamed_addr nounwind {
entry:
  %cond = tail call i64 @llvm.abs.i64(i64 %v, i1 false)
  %v.lobit = lshr i64 %v, 63
  %conv = trunc nuw nsw i64 %v.lobit to i32
  %call = tail call fastcc i64 @from_u64(ptr noundef nonnull @FD, i32 noundef %conv, i64 noundef %cond)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__floatundidf(i64 noundef %v) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @from_u64(ptr noundef nonnull @FD, i32 noundef 0, i64 noundef %v)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__fixsfsi(i32 noundef %a) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %call = tail call fastcc i32 @fix32(ptr noundef nonnull @FS, i64 noundef %conv)
  ret i32 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: readwrite)
define internal fastcc i32 @fix32(ptr nofree noundef readonly captures(none) %f, i64 noundef %x) unnamed_addr nounwind {
entry:
  %sg = alloca i32, align 4
  %ovf = alloca i32, align 4
  %nan = alloca i32, align 4
  %call = call fastcc i64 @to_mag(ptr noundef %f, i64 noundef %x, ptr noundef %sg, ptr noundef %ovf, ptr noundef %nan, i32 noundef 31)
  %0 = load i32, ptr %nan, align 4
  %tobool.not = icmp eq i32 %0, 0
  br i1 %tobool.not, label %if.end, label %cleanup

if.end:                                           ; preds = %entry
  %1 = load i32, ptr %ovf, align 4
  %tobool1.not = icmp eq i32 %1, 0
  %2 = load i32, ptr %sg, align 4
  %tobool5.not = icmp eq i32 %2, 0
  br i1 %tobool1.not, label %if.end4, label %if.then2

if.then2:                                         ; preds = %if.end
  %cond = select i1 %tobool5.not, i32 2147483647, i32 -2147483648
  br label %cleanup

if.end4:                                          ; preds = %if.end
  %conv = trunc i64 %call to i32
  %sub = sub nsw i32 0, %conv
  %cond7 = select i1 %tobool5.not, i32 %conv, i32 %sub
  br label %cleanup

cleanup:                                          ; preds = %entry, %if.end4, %if.then2
  %retval.0 = phi i32 [ %cond7, %if.end4 ], [ %cond, %if.then2 ], [ 0, %entry ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__fixunssfsi(i32 noundef %a) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %call = tail call fastcc i32 @fixu32(ptr noundef nonnull @FS, i64 noundef %conv)
  ret i32 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: readwrite)
define internal fastcc i32 @fixu32(ptr nofree noundef readonly captures(none) %f, i64 noundef %x) unnamed_addr nounwind {
entry:
  %sg = alloca i32, align 4
  %ovf = alloca i32, align 4
  %nan = alloca i32, align 4
  %call = call fastcc i64 @to_mag(ptr noundef %f, i64 noundef %x, ptr noundef %sg, ptr noundef %ovf, ptr noundef %nan, i32 noundef 32)
  %0 = load i32, ptr %nan, align 4
  %tobool.not = icmp eq i32 %0, 0
  br i1 %tobool.not, label %if.end, label %cleanup

if.end:                                           ; preds = %entry
  %1 = load i32, ptr %sg, align 4
  %tobool1.not = icmp eq i32 %1, 0
  br i1 %tobool1.not, label %if.end4, label %if.then2

if.then2:                                         ; preds = %if.end
  %call3 = tail call fastcc i32 @fix32(ptr noundef %f, i64 noundef %x)
  br label %cleanup

if.end4:                                          ; preds = %if.end
  %2 = load i32, ptr %ovf, align 4
  %tobool5.not = icmp eq i32 %2, 0
  %conv = trunc i64 %call to i32
  %spec.select = select i1 %tobool5.not, i32 %conv, i32 -1
  br label %cleanup

cleanup:                                          ; preds = %if.end4, %entry, %if.then2
  %retval.0 = phi i32 [ %spec.select, %if.end4 ], [ %call3, %if.then2 ], [ 0, %entry ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__fixsfdi(i32 noundef %a) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %call = tail call fastcc i64 @fix64(ptr noundef nonnull @FS, i64 noundef %conv)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: readwrite)
define internal fastcc i64 @fix64(ptr nofree noundef readonly captures(none) %f, i64 noundef %x) unnamed_addr nounwind {
entry:
  %sg = alloca i32, align 4
  %ovf = alloca i32, align 4
  %nan = alloca i32, align 4
  %call = call fastcc i64 @to_mag(ptr noundef %f, i64 noundef %x, ptr noundef %sg, ptr noundef %ovf, ptr noundef %nan, i32 noundef 63)
  %0 = load i32, ptr %nan, align 4
  %tobool.not = icmp eq i32 %0, 0
  br i1 %tobool.not, label %if.end, label %cleanup

if.end:                                           ; preds = %entry
  %1 = load i32, ptr %ovf, align 4
  %tobool1.not = icmp eq i32 %1, 0
  %2 = load i32, ptr %sg, align 4
  %tobool5.not = icmp eq i32 %2, 0
  br i1 %tobool1.not, label %if.end4, label %if.then2

if.then2:                                         ; preds = %if.end
  %cond = select i1 %tobool5.not, i64 9223372036854775807, i64 -9223372036854775808
  br label %cleanup

if.end4:                                          ; preds = %if.end
  %sub = sub nsw i64 0, %call
  %cond6 = select i1 %tobool5.not, i64 %call, i64 %sub
  br label %cleanup

cleanup:                                          ; preds = %entry, %if.end4, %if.then2
  %retval.0 = phi i64 [ %cond6, %if.end4 ], [ %cond, %if.then2 ], [ 0, %entry ]
  ret i64 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__fixunssfdi(i32 noundef %a) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %call = tail call fastcc i64 @fixu64(ptr noundef nonnull @FS, i64 noundef %conv)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: readwrite)
define internal fastcc i64 @fixu64(ptr nofree noundef readonly captures(none) %f, i64 noundef %x) unnamed_addr nounwind {
entry:
  %sg = alloca i32, align 4
  %ovf = alloca i32, align 4
  %nan = alloca i32, align 4
  %call = call fastcc i64 @to_mag(ptr noundef %f, i64 noundef %x, ptr noundef %sg, ptr noundef %ovf, ptr noundef %nan, i32 noundef 64)
  %0 = load i32, ptr %nan, align 4
  %tobool.not = icmp eq i32 %0, 0
  br i1 %tobool.not, label %if.end, label %cleanup

if.end:                                           ; preds = %entry
  %1 = load i32, ptr %sg, align 4
  %tobool1.not = icmp eq i32 %1, 0
  %2 = load i32, ptr %ovf, align 4
  %tobool3.not = icmp eq i32 %2, 0
  br i1 %tobool1.not, label %if.then2, label %if.end4

if.then2:                                         ; preds = %if.end
  %cond = select i1 %tobool3.not, i64 %call, i64 -1
  br label %cleanup

if.end4:                                          ; preds = %if.end
  br i1 %tobool3.not, label %if.end7, label %cleanup

if.end7:                                          ; preds = %if.end4
  %shr = and i64 %call, -4294967296
  %cmp = icmp ugt i64 %call, -9223372032559808513
  %3 = sub i64 0, %shr
  %shl = select i1 %cmp, i64 -9223372036854775808, i64 %3
  %4 = sub i64 0, %call
  %5 = and i64 %4, 4294967295
  %cmp12.inv = icmp ult i64 %call, 2147483648
  %conv21 = select i1 %cmp12.inv, i64 %5, i64 2147483648
  %or = or disjoint i64 %shl, %conv21
  br label %cleanup

cleanup:                                          ; preds = %if.end4, %entry, %if.end7, %if.then2
  %retval.0 = phi i64 [ %cond, %if.then2 ], [ 0, %entry ], [ %or, %if.end7 ], [ -9223372034707292160, %if.end4 ]
  ret i64 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__fixdfsi(i64 noundef %a) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @fix32(ptr noundef nonnull @FD, i64 noundef %a)
  ret i32 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__fixunsdfsi(i64 noundef %a) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i32 @fixu32(ptr noundef nonnull @FD, i64 noundef %a)
  ret i32 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__fixdfdi(i64 noundef %a) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @fix64(ptr noundef nonnull @FD, i64 noundef %a)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__fixunsdfdi(i64 noundef %a) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @fixu64(ptr noundef nonnull @FD, i64 noundef %a)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__extendsfdf2(i32 noundef %a) local_unnamed_addr nounwind {
entry:
  %u.i = alloca %struct.U, align 8
  %conv = zext i32 %a to i64
  call fastcc void @unpack(ptr noundef nonnull @FS, i64 noundef range(i64 0, 4294967296) %conv, ptr noundef %u.i)
  %0 = load i32, ptr %u.i, align 8
  %sign14.i = getelementptr inbounds nuw i8, ptr %u.i, i32 4
  %1 = load i32, ptr %sign14.i, align 4
  switch i32 %0, label %if.end13.i [
    i32 3, label %if.then.i
    i32 2, label %if.then4.i
    i32 0, label %if.then10.i
  ]

if.then.i:                                        ; preds = %entry
  %pay.i = getelementptr inbounds nuw i8, ptr %u.i, i32 24
  %2 = load i64, ptr %pay.i, align 8
  %shl.i = shl i64 %2, 30
  %and.i = and i64 %shl.i, 2251798739943424
  %conv.i.i.i = zext i32 %1 to i64
  %shl.i.i.i = shl i64 %conv.i.i.i, 63
  %or.i.i.i = or disjoint i64 %and.i, %shl.i.i.i
  %or2.i.i = or disjoint i64 %or.i.i.i, 9221120237041090560
  br label %ext.exit

if.then4.i:                                       ; preds = %entry
  %conv.i.i = zext i32 %1 to i64
  %shl.i.i = shl i64 %conv.i.i, 63
  %or.i20.i = or disjoint i64 %shl.i.i, 9218868437227405312
  br label %ext.exit

if.then10.i:                                      ; preds = %entry
  %conv.i21.i = zext i32 %1 to i64
  %shl.i22.i = shl i64 %conv.i21.i, 63
  br label %ext.exit

if.end13.i:                                       ; preds = %entry
  %e.i = getelementptr inbounds nuw i8, ptr %u.i, i32 8
  %3 = load i32, ptr %e.i, align 8
  %m.i = getelementptr inbounds nuw i8, ptr %u.i, i32 16
  %4 = load i64, ptr %m.i, align 8
  %call15.i = tail call fastcc i64 @round_pack(ptr noundef nonnull @FD, i32 noundef %1, i32 noundef %3, i64 noundef %4)
  br label %ext.exit

ext.exit:                                         ; preds = %if.then.i, %if.then4.i, %if.then10.i, %if.end13.i
  %retval.0.i = phi i64 [ %or2.i.i, %if.then.i ], [ %or.i20.i, %if.then4.i ], [ %shl.i22.i, %if.then10.i ], [ %call15.i, %if.end13.i ]
  ret i64 %retval.0.i
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__truncdfsf2(i64 noundef %a) local_unnamed_addr nounwind {
entry:
  %u.i = alloca %struct.U, align 8
  call fastcc void @unpack(ptr noundef nonnull @FD, i64 noundef %a, ptr noundef %u.i)
  %0 = load i32, ptr %u.i, align 8
  %sign19.i = getelementptr inbounds nuw i8, ptr %u.i, i32 4
  %1 = load i32, ptr %sign19.i, align 4
  switch i32 %0, label %if.end18.i [
    i32 3, label %if.then.i
    i32 2, label %if.then8.i
    i32 0, label %if.then15.i
  ]

if.then.i:                                        ; preds = %entry
  %pay.i = getelementptr inbounds nuw i8, ptr %u.i, i32 24
  %2 = load i64, ptr %pay.i, align 8
  %shr.i = lshr i64 %2, 30
  %and.i = and i64 %2, 1073741823
  %cmp2.i = icmp ne i64 %and.i, 0
  %conv3.i = zext i1 %cmp2.i to i64
  %shr.masked.i = and i64 %shr.i, 7340031
  %and4.i = or i64 %shr.masked.i, %conv3.i
  %conv.i.i.i = sext i32 %1 to i64
  %shl.i.i.i = shl nsw i64 %conv.i.i.i, 31
  %or.i.i.i = or disjoint i64 %and4.i, %shl.i.i.i
  %3 = trunc i64 %or.i.i.i to i32
  %extract.t = or disjoint i32 %3, 2140143616
  br label %trunc_.exit

if.then8.i:                                       ; preds = %entry
  %shl.i.i = shl i32 %1, 31
  %or.i25.i = or disjoint i32 %shl.i.i, 2139095040
  br label %trunc_.exit

if.then15.i:                                      ; preds = %entry
  %shl.i27.i = shl i32 %1, 31
  br label %trunc_.exit

if.end18.i:                                       ; preds = %entry
  %e.i = getelementptr inbounds nuw i8, ptr %u.i, i32 8
  %4 = load i32, ptr %e.i, align 8
  %m.i = getelementptr inbounds nuw i8, ptr %u.i, i32 16
  %5 = load i64, ptr %m.i, align 8
  %call20.i = tail call fastcc i64 @round_pack(ptr noundef nonnull @FS, i32 noundef %1, i32 noundef %4, i64 noundef %5)
  %extract.t3 = trunc i64 %call20.i to i32
  br label %trunc_.exit

trunc_.exit:                                      ; preds = %if.then.i, %if.then8.i, %if.then15.i, %if.end18.i
  %retval.0.i.off0 = phi i32 [ %extract.t, %if.then.i ], [ %or.i25.i, %if.then8.i ], [ %shl.i27.i, %if.then15.i ], [ %extract.t3, %if.end18.i ]
  ret i32 %retval.0.i.off0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i32 @__negsf2(i32 noundef %a) local_unnamed_addr nounwind {
entry:
  %conv = zext i32 %a to i64
  %call = tail call fastcc i64 @neg(ptr noundef nonnull @FS, i64 noundef %conv)
  %conv1 = trunc i64 %call to i32
  ret i32 %conv1
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: read)
define internal fastcc i64 @neg(ptr nofree noundef readonly captures(none) %f, i64 noundef %a) unnamed_addr nounwind {
entry:
  %0 = load i32, ptr %f, align 4
  %EB = getelementptr inbounds nuw i8, ptr %f, i32 4
  %1 = load i32, ptr %EB, align 4
  %add = add nsw i32 %1, %0
  %sh_prom = zext nneg i32 %add to i64
  %shl = shl nuw i64 1, %sh_prom
  %sub = add i64 %shl, -1
  %and = and i64 %sub, %a
  %emax = getelementptr inbounds nuw i8, ptr %f, i32 12
  %2 = load i32, ptr %emax, align 4
  %conv = sext i32 %2 to i64
  %sh_prom2 = zext nneg i32 %0 to i64
  %shl3 = shl i64 %conv, %sh_prom2
  %cmp = icmp ugt i64 %and, %shl3
  %xor = xor i64 %shl, %a
  br i1 %cmp, label %if.then, label %cleanup

if.then:                                          ; preds = %entry
  %Q.i = getelementptr inbounds nuw i8, ptr %f, i32 16
  %3 = load i32, ptr %Q.i, align 4
  %sh_prom.i = zext nneg i32 %3 to i64
  %shl.i = shl nuw i64 1, %sh_prom.i
  %or = or i64 %shl.i, %xor
  br label %cleanup

cleanup:                                          ; preds = %entry, %if.then
  %retval.0 = phi i64 [ %or, %if.then ], [ %xor, %entry ]
  ret i64 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define dso_local i64 @__negdf2(i64 noundef %a) local_unnamed_addr nounwind {
entry:
  %call = tail call fastcc i64 @neg(ptr noundef nonnull @FD, i64 noundef %a)
  ret i64 %call
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: readwrite)
define internal fastcc void @unpack(ptr nofree noundef readonly captures(none) %f, i64 noundef %x, ptr nofree noundef nonnull writeonly captures(none) initializes((0, 12), (16, 32)) %u) unnamed_addr nounwind {
entry:
  %0 = load i32, ptr %f, align 4
  %sh_prom = zext i32 %0 to i64
  %notmask = shl nsw i64 -1, %sh_prom
  %sub = xor i64 %notmask, -1
  %and = and i64 %x, %sub
  %shr = lshr i64 %x, %sh_prom
  %emax = getelementptr inbounds nuw i8, ptr %f, i32 12
  %1 = load i32, ptr %emax, align 4
  %2 = trunc i64 %shr to i32
  %conv4 = and i32 %1, %2
  %EB = getelementptr inbounds nuw i8, ptr %f, i32 4
  %3 = load i32, ptr %EB, align 4
  %add = add nsw i32 %3, %0
  %sh_prom6 = zext nneg i32 %add to i64
  %shr7 = lshr i64 %x, %sh_prom6
  %4 = trunc i64 %shr7 to i32
  %conv9 = and i32 %4, 1
  %sign = getelementptr inbounds nuw i8, ptr %u, i32 4
  store i32 %conv9, ptr %sign, align 4
  %pay = getelementptr inbounds nuw i8, ptr %u, i32 24
  store i64 0, ptr %pay, align 8
  %m = getelementptr inbounds nuw i8, ptr %u, i32 16
  store i64 0, ptr %m, align 8
  %e = getelementptr inbounds nuw i8, ptr %u, i32 8
  store i32 0, ptr %e, align 8
  %cmp = icmp eq i32 %conv4, %1
  br i1 %cmp, label %if.then, label %if.else

if.then:                                          ; preds = %entry
  %tobool.not = icmp eq i64 %and, 0
  %cond = select i1 %tobool.not, i32 2, i32 3
  store i32 %cond, ptr %u, align 8
  store i64 %and, ptr %pay, align 8
  br label %cleanup

if.else:                                          ; preds = %entry
  %cmp13 = icmp eq i32 %conv4, 0
  br i1 %cmp13, label %if.then15, label %if.else28

if.then15:                                        ; preds = %if.else
  %tobool16.not = icmp eq i64 %and, 0
  br i1 %tobool16.not, label %if.then17, label %if.end

if.then17:                                        ; preds = %if.then15
  store i32 0, ptr %u, align 8
  br label %cleanup

if.end:                                           ; preds = %if.then15
  %call = tail call fastcc i32 @clz64(i64 noundef %and)
  store i32 1, ptr %u, align 8
  %sh_prom20 = zext nneg i32 %call to i64
  %shl21 = shl i64 %and, %sh_prom20
  store i64 %shl21, ptr %m, align 8
  %bias = getelementptr inbounds nuw i8, ptr %f, i32 8
  %5 = load i32, ptr %bias, align 4
  %6 = add i32 %0, %call
  %7 = add i32 %6, %5
  %sub26 = sub i32 64, %7
  store i32 %sub26, ptr %e, align 8
  br label %cleanup

if.else28:                                        ; preds = %if.else
  store i32 1, ptr %u, align 8
  %shl32 = shl nuw i64 1, %sh_prom
  %or = or i64 %and, %shl32
  %sub34 = sub nsw i32 63, %0
  %sh_prom35 = zext nneg i32 %sub34 to i64
  %shl36 = shl i64 %or, %sh_prom35
  store i64 %shl36, ptr %m, align 8
  %bias38 = getelementptr inbounds nuw i8, ptr %f, i32 8
  %8 = load i32, ptr %bias38, align 4
  %sub39 = sub nsw i32 %conv4, %8
  store i32 %sub39, ptr %e, align 8
  br label %cleanup

cleanup:                                          ; preds = %if.then, %if.else28, %if.end, %if.then17
  ret void
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: read)
define internal fastcc i64 @repack(ptr nofree noundef readonly captures(none) %f, ptr nofree noundef nonnull readonly captures(none) %u) unnamed_addr nounwind {
entry:
  %0 = load i32, ptr %u, align 8
  %cmp = icmp eq i32 %0, 0
  %sign = getelementptr inbounds nuw i8, ptr %u, i32 4
  %1 = load i32, ptr %sign, align 4
  br i1 %cmp, label %if.then, label %if.end

if.then:                                          ; preds = %entry
  %conv.i = sext i32 %1 to i64
  %2 = load i32, ptr %f, align 4
  %EB.i = getelementptr inbounds nuw i8, ptr %f, i32 4
  %3 = load i32, ptr %EB.i, align 4
  %add.i = add nsw i32 %3, %2
  %sh_prom.i = zext nneg i32 %add.i to i64
  %shl.i = shl i64 %conv.i, %sh_prom.i
  br label %return

if.end:                                           ; preds = %entry
  %e = getelementptr inbounds nuw i8, ptr %u, i32 8
  %4 = load i32, ptr %e, align 8
  %m = getelementptr inbounds nuw i8, ptr %u, i32 16
  %5 = load i64, ptr %m, align 8
  %call2 = tail call fastcc i64 @round_pack(ptr noundef %f, i32 noundef %1, i32 noundef %4, i64 noundef %5)
  br label %return

return:                                           ; preds = %if.end, %if.then
  %retval.0 = phi i64 [ %shl.i, %if.then ], [ %call2, %if.end ]
  ret i64 %retval.0
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p0.p0.i32(ptr noalias writeonly captures(none), ptr noalias readonly captures(none), i32, i1 immarg) nounwind

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(none)
define internal fastcc range(i32 0, 64) i32 @clz64(i64 noundef range(i64 1, 0) %x) unnamed_addr nounwind {
entry:
  %tobool.not = icmp ult i64 %x, 4294967296
  %shl = shl nuw i64 %x, 32
  %spec.select = select i1 %tobool.not, i64 %shl, i64 %x
  %spec.select46 = select i1 %tobool.not, i32 32, i32 0
  %tobool2.not = icmp ult i64 %spec.select, 281474976710656
  %add4 = or disjoint i32 %spec.select46, 16
  %shl5 = shl nuw i64 %spec.select, 16
  %x.addr.1 = select i1 %tobool2.not, i64 %shl5, i64 %spec.select
  %n.1 = select i1 %tobool2.not, i32 %add4, i32 %spec.select46
  %tobool8.not = icmp ult i64 %x.addr.1, 72057594037927936
  %add10 = or disjoint i32 %n.1, 8
  %shl11 = shl nuw i64 %x.addr.1, 8
  %x.addr.2 = select i1 %tobool8.not, i64 %shl11, i64 %x.addr.1
  %n.2 = select i1 %tobool8.not, i32 %add10, i32 %n.1
  %tobool14.not = icmp ult i64 %x.addr.2, 1152921504606846976
  %add16 = or disjoint i32 %n.2, 4
  %shl17 = shl nuw i64 %x.addr.2, 4
  %x.addr.3 = select i1 %tobool14.not, i64 %shl17, i64 %x.addr.2
  %n.3 = select i1 %tobool14.not, i32 %add16, i32 %n.2
  %tobool20.not = icmp ult i64 %x.addr.3, 4611686018427387904
  %add22 = add nuw nsw i32 %n.3, 2
  %shl23 = shl nuw i64 %x.addr.3, 2
  %x.addr.4 = select i1 %tobool20.not, i64 %shl23, i64 %x.addr.3
  %n.4 = select i1 %tobool20.not, i32 %add22, i32 %n.3
  %tobool26.not47 = icmp sgt i64 %x.addr.4, -1
  %add28 = zext i1 %tobool26.not47 to i32
  %n.5 = add nuw nsw i32 %n.4, %add28
  ret i32 %n.5
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: read)
define internal fastcc i64 @round_pack(ptr nofree noundef readonly captures(none) %f, i32 noundef %sign, i32 noundef %e, i64 noundef %m) unnamed_addr nounwind {
entry:
  %bias = getelementptr inbounds nuw i8, ptr %f, i32 8
  %0 = load i32, ptr %bias, align 4
  %add = add nsw i32 %0, %e
  %1 = load i32, ptr %f, align 4
  %sub = sub nsw i32 63, %1
  %cmp = icmp slt i32 %add, 1
  %reass.sub91 = sub i32 %sub, %add
  %add2 = add i32 %reass.sub91, 1
  %s.0 = select i1 %cmp, i32 %add2, i32 %sub
  %emax = getelementptr inbounds nuw i8, ptr %f, i32 12
  %2 = load i32, ptr %emax, align 4
  %cmp3.not = icmp slt i32 %add, %2
  br i1 %cmp3.not, label %if.end5, label %if.then4

if.then4:                                         ; preds = %entry
  %conv.i = sext i32 %sign to i64
  %EB.i = getelementptr inbounds nuw i8, ptr %f, i32 4
  %3 = load i32, ptr %EB.i, align 4
  %add.i = add nsw i32 %3, %1
  %sh_prom.i = zext nneg i32 %add.i to i64
  %shl.i = shl i64 %conv.i, %sh_prom.i
  %conv1.i = sext i32 %2 to i64
  %sh_prom3.i = zext nneg i32 %1 to i64
  %shl4.i = shl i64 %conv1.i, %sh_prom3.i
  %or.i = or i64 %shl.i, %shl4.i
  br label %cleanup

if.end5:                                          ; preds = %entry
  %cmp6 = icmp sgt i32 %s.0, 64
  br i1 %cmp6, label %if.end25, label %if.else

if.else:                                          ; preds = %if.end5
  %cmp8 = icmp eq i32 %s.0, 64
  br i1 %cmp8, label %if.then9, label %if.else11

if.then9:                                         ; preds = %if.else
  %cmp10 = icmp ugt i64 %m, -9223372036854775808
  %conv = zext i1 %cmp10 to i64
  br label %if.end25

if.else11:                                        ; preds = %if.else
  %sh_prom = zext i32 %s.0 to i64
  %shr = lshr i64 %m, %sh_prom
  %notmask = shl nsw i64 -1, %sh_prom
  %sub13 = xor i64 %notmask, -1
  %and = and i64 %m, %sub13
  %sub14 = add nsw i32 %s.0, -1
  %sh_prom15 = zext nneg i32 %sub14 to i64
  %shl16 = shl nuw i64 1, %sh_prom15
  %cmp17 = icmp ugt i64 %and, %shl16
  br i1 %cmp17, label %if.then22, label %lor.lhs.false

lor.lhs.false:                                    ; preds = %if.else11
  %cmp19 = icmp ne i64 %and, %shl16
  %and21 = and i64 %shr, 1
  %tobool.not = icmp eq i64 %and21, 0
  %or.cond = select i1 %cmp19, i1 true, i1 %tobool.not
  br i1 %or.cond, label %if.end25, label %if.then22

if.then22:                                        ; preds = %lor.lhs.false, %if.else11
  %inc = add i64 %shr, 1
  br label %if.end25

if.end25:                                         ; preds = %lor.lhs.false, %if.then22, %if.end5, %if.then9
  %q.1 = phi i64 [ 0, %if.end5 ], [ %conv, %if.then9 ], [ %inc, %if.then22 ], [ %shr, %lor.lhs.false ]
  %cmp26 = icmp sgt i32 %add, 0
  br i1 %cmp26, label %if.then28, label %if.end25.if.end35_crit_edge

if.end25.if.end35_crit_edge:                      ; preds = %if.end25
  %.pre = zext nneg i32 %1 to i64
  br label %if.end35

if.then28:                                        ; preds = %if.end25
  %sub29 = add nsw i32 %add, -1
  %conv30 = zext nneg i32 %sub29 to i64
  %sh_prom32 = zext nneg i32 %1 to i64
  %shl33 = shl i64 %conv30, %sh_prom32
  %add34 = add i64 %q.1, %shl33
  br label %if.end35

if.end35:                                         ; preds = %if.end25.if.end35_crit_edge, %if.then28
  %sh_prom39.pre-phi = phi i64 [ %.pre, %if.end25.if.end35_crit_edge ], [ %sh_prom32, %if.then28 ]
  %q.2 = phi i64 [ %q.1, %if.end25.if.end35_crit_edge ], [ %add34, %if.then28 ]
  %conv37 = sext i32 %2 to i64
  %shl40 = shl i64 %conv37, %sh_prom39.pre-phi
  %cmp41.not = icmp ult i64 %q.2, %shl40
  %conv46 = sext i32 %sign to i64
  %EB = getelementptr inbounds nuw i8, ptr %f, i32 4
  %4 = load i32, ptr %EB, align 4
  %add48 = add nsw i32 %4, %1
  %sh_prom49 = zext nneg i32 %add48 to i64
  %shl50 = shl i64 %conv46, %sh_prom49
  br i1 %cmp41.not, label %if.end45, label %if.then43

if.then43:                                        ; preds = %if.end35
  %or.i90 = or i64 %shl50, %shl40
  br label %cleanup

if.end45:                                         ; preds = %if.end35
  %or = or i64 %shl50, %q.2
  br label %cleanup

cleanup:                                          ; preds = %if.end45, %if.then43, %if.then4
  %retval.0 = phi i64 [ %or.i, %if.then4 ], [ %or.i90, %if.then43 ], [ %or, %if.end45 ]
  ret i64 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind optsize willreturn memory(argmem: readwrite)
define internal fastcc i64 @to_mag(ptr nofree noundef readonly captures(none) %f, i64 noundef %x, ptr nofree noundef nonnull writeonly captures(none) initializes((0, 4)) %sign, ptr nofree noundef nonnull writeonly captures(none) initializes((0, 4)) %ovf, ptr nofree noundef nonnull writeonly captures(none) initializes((0, 4)) %nan, i32 noundef range(i32 31, 65) %bits) unnamed_addr nounwind {
entry:
  %u = alloca %struct.U, align 8
  call fastcc void @unpack(ptr noundef %f, i64 noundef %x, ptr noundef %u)
  %sign1 = getelementptr inbounds nuw i8, ptr %u, i32 4
  %0 = load i32, ptr %sign1, align 4
  store i32 %0, ptr %sign, align 4
  store i32 0, ptr %ovf, align 4
  %1 = load i32, ptr %u, align 8
  %cmp = icmp eq i32 %1, 3
  %conv = zext i1 %cmp to i32
  store i32 %conv, ptr %nan, align 4
  %2 = and i32 %1, -2
  %or.cond = icmp eq i32 %2, 2
  br i1 %or.cond, label %if.then, label %if.end

if.then:                                          ; preds = %entry
  store i32 1, ptr %ovf, align 4
  br label %cleanup

if.end:                                           ; preds = %entry
  %cmp9 = icmp eq i32 %1, 0
  %e = getelementptr inbounds nuw i8, ptr %u, i32 8
  %3 = load i32, ptr %e, align 8
  %cmp12 = icmp slt i32 %3, 0
  %or.cond22 = select i1 %cmp9, i1 true, i1 %cmp12
  br i1 %or.cond22, label %cleanup, label %if.end15

if.end15:                                         ; preds = %if.end
  %cmp17.not = icmp samesign ult i32 %3, %bits
  br i1 %cmp17.not, label %if.end20, label %if.then19

if.then19:                                        ; preds = %if.end15
  store i32 1, ptr %ovf, align 4
  br label %cleanup

if.end20:                                         ; preds = %if.end15
  %m = getelementptr inbounds nuw i8, ptr %u, i32 16
  %4 = load i64, ptr %m, align 8
  %sub = sub nuw nsw i32 63, %3
  %sh_prom = zext nneg i32 %sub to i64
  %shr = lshr i64 %4, %sh_prom
  br label %cleanup

cleanup:                                          ; preds = %if.end, %if.end20, %if.then19, %if.then
  %retval.0 = phi i64 [ 0, %if.then ], [ %shr, %if.end20 ], [ 0, %if.then19 ], [ 0, %if.end ]
  ret i64 %retval.0
}

; Function Attrs: nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.fshl.i64(i64, i64, i64) nounwind

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.abs.i32(i32, i1 immarg) nounwind

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.abs.i64(i64, i1 immarg) nounwind
; ==== END generated soft float ====
