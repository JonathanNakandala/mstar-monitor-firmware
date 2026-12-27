"""Static container unpackers for firmware packages: xar/.pkg, cpio, gzip, zip (also behind an exe stub), 7z, UPG3.

Every unpacker is read only: it takes bytes, lists members with sizes and sha256, and hands out member bytes in memory.
Nothing is executed, installed, or written by this package; the callers write only the wanted image into a git-ignored
work directory. Names with a path, absolute names, `..`, symlinks, encrypted members and size or ratio bombs are refused
(see `limits`). The UPG3 manifest is never read.
"""
