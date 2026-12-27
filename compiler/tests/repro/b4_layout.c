/* A 64-bit member is aligned to 8 inside a struct (sizeof 24, offsetof(b) 8, alignof 8). The test reads the numbers from the object. */
typedef struct { char a; long long b; char c; } S3;
typedef struct { double d; char c; } S4;
unsigned layout[] = { sizeof(S3), __alignof__(S3), __builtin_offsetof(S3, b), sizeof(S4), __alignof__(long long) };
