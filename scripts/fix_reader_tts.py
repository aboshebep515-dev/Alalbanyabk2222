#!/usr/bin/env python3
"""Apply and validate persistent Android TTS initialization guards."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("Usage: fix_reader_tts.py <application-root>")

target = Path(sys.argv[1]) / "android/app/src/main/java/com/albani/heritage/MainActivity.kt"
if not target.is_file():
    raise SystemExit(f"Android MainActivity not found: {target}")
source = target.read_text(encoding="utf-8")

def replace_once(old, new, label):
    global source
    count = source.count(old)
    if count == 1:
        source = source.replace(old, new, 1)
    elif count == 0 and new in source:
        pass  # idempotent
    else:
        raise SystemExit(f"{label}: expected one anchor, found {count}")

replace_once(
    "    private var ttsInitToken: Int = 0\n",
    "    private var ttsInitToken: Int = 0\n    @Volatile\n    private var ttsDiscoveryInProgress: Boolean = false\n",
    "discovery state"
)
replace_once(
    "    private fun startNativeTtsDiscovery() {\n        mainHandler.post {\n            ttsInitToken += 1\n",
    "    private fun startNativeTtsDiscovery() {\n        mainHandler.post {\n            // Keep one discovery alive until its async TextToSpeech callback finishes.\n            if (ttsDiscoveryInProgress) return@post\n            ttsDiscoveryInProgress = true\n            ttsInitToken += 1\n",
    "discovery entry guard"
)
replace_once(
    '            nativeTtsStatus = "unavailable"\n            activeTtsEnginePackage = ""\n',
    '            nativeTtsStatus = "unavailable"\n            ttsDiscoveryInProgress = false\n            activeTtsEnginePackage = ""\n',
    "discovery exhausted state"
)
replace_once(
    '            nativeTtsStatus = "unavailable"\n            emitTtsStatusChanged("unavailable")\n            val failedUid = pendingTtsUtteranceId\n',
    '            nativeTtsStatus = "unavailable"\n            ttsDiscoveryInProgress = false\n            emitTtsStatusChanged("unavailable")\n            val failedUid = pendingTtsUtteranceId\n',
    "initialization failure state"
)
replace_once(
    '        isNativeTtsReady = true\n        nativeTtsStatus = if (hasArabic) "ready" else "ready_no_arabic"\n',
    '        isNativeTtsReady = true\n        ttsDiscoveryInProgress = false\n        nativeTtsStatus = if (hasArabic) "ready" else "ready_no_arabic"\n',
    "initialization success state"
)
replace_once(
    '        if (nativeTtsStatus != "ready") {\n            startNativeTtsDiscovery()\n        }\n',
    '        // Do not restart discovery while Android is still initializing the engine.\n        if (nativeTtsStatus == "unavailable" && !ttsDiscoveryInProgress) {\n            startNativeTtsDiscovery()\n        }\n',
    "onResume retry guard"
)

required = [
    "private var ttsDiscoveryInProgress: Boolean = false",
    "if (ttsDiscoveryInProgress) return@post",
    'if (nativeTtsStatus == "unavailable" && !ttsDiscoveryInProgress)',
    "ttsDiscoveryInProgress = false",
]
if not all(x in source for x in required):
    raise SystemExit("Post-patch invariant check failed")
target.write_text(source, encoding="utf-8")
print("PASS: single-flight TTS discovery guard")
print("PASS: onResume does not cancel in-flight engine initialization")
print("PASS: success/failure releases discovery guard")
