#!/usr/bin/env python3
"""Apply the verified Android TTS initialization race fix to the extracted app."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("Usage: fix_reader_tts.py <application-root>")

target = Path(sys.argv[1]) / "android/app/src/main/java/com/albani/heritage/MainActivity.kt"
if not target.is_file():
    raise SystemExit(f"Android MainActivity not found: {target}")

source = target.read_text(encoding="utf-8")
replacements = [
    (
        "    private var ttsInitToken: Int = 0\n    private var fallbackWorkingEnginePkg: String? = null\n",
        "    private var ttsInitToken: Int = 0\n    @Volatile\n    private var ttsDiscoveryInProgress: Boolean = false\n    private var fallbackWorkingEnginePkg: String? = null\n",
    ),
    (
        "    private fun startNativeTtsDiscovery() {\n        mainHandler.post {\n            ttsInitToken += 1\n",
        "    private fun startNativeTtsDiscovery() {\n        mainHandler.post {\n            // onResume may run while Android is still initializing TextToSpeech.\n            // Never tear down an in-flight engine and invalidate its callback.\n            if (ttsDiscoveryInProgress) return@post\n            ttsDiscoveryInProgress = true\n            ttsInitToken += 1\n",
    ),
    (
        '            nativeTtsStatus = "unavailable"\n            activeTtsEnginePackage = ""\n',
        '            nativeTtsStatus = "unavailable"\n            ttsDiscoveryInProgress = false\n            activeTtsEnginePackage = ""\n',
    ),
    (
        '            nativeTtsStatus = "unavailable"\n            emitTtsStatusChanged("unavailable")\n            val failedUid = pendingTtsUtteranceId\n',
        '            nativeTtsStatus = "unavailable"\n            ttsDiscoveryInProgress = false\n            emitTtsStatusChanged("unavailable")\n            val failedUid = pendingTtsUtteranceId\n',
    ),
    (
        '        isNativeTtsReady = true\n        nativeTtsStatus = if (hasArabic) "ready" else "ready_no_arabic"\n',
        '        isNativeTtsReady = true\n        ttsDiscoveryInProgress = false\n        nativeTtsStatus = if (hasArabic) "ready" else "ready_no_arabic"\n',
    ),
    (
        '        if (nativeTtsStatus != "ready") {\n            startNativeTtsDiscovery()\n        }\n',
        '        // Retry only after a definitive failure. Re-discovering during\n        // "initializing" used to shut down the engine before onInit returned.\n        if (nativeTtsStatus == "unavailable" && !ttsDiscoveryInProgress) {\n            startNativeTtsDiscovery()\n        }\n',
    ),
]
for old, new in replacements:
    count = source.count(old)
    if count != 1:
        # Idempotence: if all new snippets exist, the fix was already applied.
        if new in source:
            continue
        raise SystemExit(f"Expected exactly one patch anchor, found {count}: {old[:80]!r}")
    source = source.replace(old, new, 1)

required = [
    "private var ttsDiscoveryInProgress: Boolean = false",
    "if (ttsDiscoveryInProgress) return@post",
    'if (nativeTtsStatus == "unavailable" && !ttsDiscoveryInProgress)',
]
if not all(token in source for token in required):
    raise SystemExit("Post-patch validation failed.")
target.write_text(source, encoding="utf-8")
print("Android TTS initialization race fix applied and validated.")
