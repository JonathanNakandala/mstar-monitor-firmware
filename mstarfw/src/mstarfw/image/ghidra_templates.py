"""Text written next to a prepared Ghidra input: the headless launcher and the project-apply script.

The apply script (run inside analyzeHeadless via -postScript) reads `ghidra_plan.json`, written by `image/ghidra_prepare.py`, and
creates the memory blocks, functions, names and comments, and marks the areas that are left out. It is Java because Ghidra 12 no longer runs Python scripts without extra
set-up. Run with Ghidra 12.2 on a made-up image. analyzeHeadless ends with 0 even when a script fails, so the script leaves
`ghidra_applied.txt` behind as proof.
"""

from __future__ import annotations

APPLY_SCRIPT = '''// Applies ghidra_plan.json to the imported program. Headless only (analyzeHeadless -postScript).
// @category Aeon
import java.io.Reader;
import java.nio.file.Files;
import java.nio.file.Path;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.data.ArrayDataType;
import ghidra.program.model.data.ByteDataType;
import ghidra.program.model.listing.Function;
import ghidra.program.model.mem.Memory;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.symbol.Namespace;
import ghidra.program.model.symbol.SourceType;
import ghidra.program.model.symbol.SymbolTable;

public class GhidraApply extends GhidraScript {
    private static String text(JsonObject o, String key) {
        JsonElement e = o.get(key);
        return e == null || e.isJsonNull() || e.getAsString().isEmpty() ? null : e.getAsString();
    }

    @Override
    public void run() throws Exception {
        JsonObject plan;
        try (Reader r = Files.newBufferedReader(Path.of(getScriptArgs()[0]))) {
            plan = JsonParser.parseReader(r).getAsJsonObject();
        }
        Memory mem = currentProgram.getMemory();
        Address base = toAddr(plan.get("image_base").getAsLong());
        JsonElement split = plan.get("code_end");
        if (split != null && !split.isJsonNull()) {
            Address at = toAddr(split.getAsLong());
            mem.split(mem.getBlock(base), at);
            mem.getBlock(base).setName("code");
            MemoryBlock tail = mem.getBlock(at);
            tail.setName("data_tail");
            tail.setExecute(false);
        }
        for (JsonElement e : plan.getAsJsonArray("uninitialised_blocks")) {
            JsonObject b = e.getAsJsonObject();
            MemoryBlock blk = mem.createUninitializedBlock(b.get("name").getAsString(), toAddr(b.get("start").getAsLong()), b.get("size").getAsLong(), false);
            blk.setWrite(true);
            blk.setVolatile(b.has("volatile") && b.get("volatile").getAsBoolean());
        }
        for (JsonElement e : plan.getAsJsonArray("left_out")) { // zeros in the file, not the firmware's data
            JsonObject o = e.getAsJsonObject();
            Address a = toAddr(o.get("start").getAsLong());
            createLabel(a, o.get("label").getAsString(), true, SourceType.IMPORTED);
            setPlateComment(a, o.get("comment").getAsString());
            createData(a, new ArrayDataType(ByteDataType.dataType, o.get("size").getAsInt(), 1)); // so that it is not read as code
        }
        SymbolTable syms = currentProgram.getSymbolTable();
        int made = 0, failed = 0;
        for (JsonElement e : plan.getAsJsonArray("functions")) {
            JsonObject f = e.getAsJsonObject();
            Address a = toAddr(f.get("run").getAsLong());
            String name = f.get("name").getAsString();
            disassemble(a);
            Function fn = getFunctionAt(a);
            if (fn == null) {
                fn = createFunction(a, name);
            }
            if (fn == null) {
                failed++;
                println("no function at " + a + " (" + name + ")");
                continue;
            }
            String space = text(f, "namespace");
            if (space != null) {
                Namespace ns = syms.getNamespace(space, null);
                fn.setParentNamespace(ns != null ? ns : syms.createNameSpace(null, space, SourceType.IMPORTED));
            }
            try {
                fn.setName(name, SourceType.IMPORTED);
            }
            catch (Exception taken) { // the name is in use already
                fn.setName(name + "_" + Long.toHexString(f.get("label").getAsLong()), SourceType.IMPORTED);
            }
            if (text(f, "comment") != null) {
                fn.setComment(text(f, "comment"));
            }
            made++;
        }
        String done = "functions applied: " + made + ", failed: " + failed;
        Files.writeString(Path.of(getScriptArgs()[0]).resolveSibling("ghidra_applied.txt"), done + "\\n");
        println(done);
    }
}
'''


def launcher(*, image_name: str, language: str, base: int, plan_name: str, script_name: str, has_plan: bool, project_name: str) -> str:
    """POSIX shell script that runs Ghidra headless (analyzeHeadless, never the GUI) on the prepared input."""
    post = f' \\\n  -postScript {script_name} "$HERE/{plan_name}"' if has_plan else ""
    return f"""#!/bin/sh
# Headless Ghidra import of the prepared application. Generated by `mstarfw ghidra prepare`; read before running.
# Needs GHIDRA_HOME (a Ghidra install with the AEON language, e.g. ghidra-aeon); it only reads that install.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
: "${{GHIDRA_HOME:?set GHIDRA_HOME to the Ghidra install directory}}"
mkdir -p "$HERE/ghidra_project"
exec "$GHIDRA_HOME/support/analyzeHeadless" "$HERE/ghidra_project" {project_name} \\
  -import "$HERE/{image_name}" -overwrite \\
  -loader BinaryLoader -loader-baseAddr {base:#x} -processor {language} \\
  -noanalysis \\
  -scriptPath "$HERE"{post}
"""
