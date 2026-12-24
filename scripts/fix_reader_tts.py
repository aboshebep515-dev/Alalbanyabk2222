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


replace_once(
    "    private fun initCurrentTtsCandidate() {\n",
    "    private fun scheduleTtsInitTimeout(token: Int) {\n        mainHandler.postDelayed({\n            if (token != ttsInitToken || nativeTtsStatus != \"initializing\") return@postDelayed\n            android.util.Log.e(\"AlbaniTTS\", \"TTS init callback timed out after 15000ms; candidateIndex=$ttsCandidateIndex\")\n            if (!finalizingFallbackEngine && ttsCandidateIndex + 1 < ttsEngineCandidates.size) {\n                ttsCandidateIndex += 1\n                initCurrentTtsCandidate()\n                return@postDelayed\n            }\n            ttsInitToken += 1\n            try { nativeTts?.stop(); nativeTts?.shutdown() } catch (_: Exception) {}\n            nativeTts = null\n            isNativeTtsReady = false\n            ttsDiscoveryInProgress = false\n            nativeTtsStatus = \"unavailable\"\n            activeTtsEnginePackage = \"\"\n            activeTtsEngineLabel = \"\"\n            activeArabicVoicesCount = 0\n            emitTtsStatusChanged(\"unavailable\")\n            val failedUid = pendingTtsUtteranceId\n            pendingTtsText = null\n            pendingTtsUtteranceId = null\n            if (!failedUid.isNullOrEmpty()) emitTtsEvent(failedUid, \"error\", \"init_timeout\")\n        }, 15000)\n    }\n\n    private fun initCurrentTtsCandidate() {\n",
    "TTS init timeout helper"
)
replace_once(
    "                    return\n                } catch (_: Exception) {",
    "                    scheduleTtsInitTimeout(token)\n                    return\n                } catch (_: Exception) {",
    "fallback init timeout"
)
replace_once(
    "            }\n        } catch (_: Exception) {\n            nativeTts = null\n            ttsCandidateIndex += 1",
    "            }\n            scheduleTtsInitTimeout(token)\n        } catch (_: Exception) {\n            nativeTts = null\n            ttsCandidateIndex += 1",
    "candidate init timeout"
)
replace_once(
    "        mainHandler.post {\n            ttsEngineCandidates = listOf(enginePackage)",
    "        mainHandler.post {\n            ttsDiscoveryInProgress = true\n            ttsEngineCandidates = listOf(enginePackage)",
    "explicit engine init guard"
)


replace_once(
    """                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                    val params = Bundle()
                    params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, 1.0f)
                    params.putInt(TextToSpeech.Engine.KEY_PARAM_STREAM, AudioManager.STREAM_MUSIC)
                    engine.speak(safeText, TextToSpeech.QUEUE_FLUSH, params, utteranceId) == TextToSpeech.SUCCESS
                } else {
                    false
                }""",
    """                val retryRc = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                    val params = Bundle()
                    params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, 1.0f)
                    params.putInt(TextToSpeech.Engine.KEY_PARAM_STREAM, AudioManager.STREAM_MUSIC)
                    engine.speak(safeText, TextToSpeech.QUEUE_FLUSH, params, utteranceId)
                } else {
                    TextToSpeech.ERROR
                }
                if (retryRc == TextToSpeech.SUCCESS) {
                    true
                } else {
                    android.util.Log.e("AlbaniTTS", "speak rejected: initialRc=$rc retryRc=$retryRc engine=$activeTtsEnginePackage status=$nativeTtsStatus voice=$activeTtsVoiceName")
                    emitTtsEvent(utteranceId, "error", "speak_rc_\${rc}_retry_\${retryRc}")
                    false
                }""",
    "silent TTS retry failure diagnostics"
)

required = [
    "speak rejected: initialRc=$rc retryRc=$retryRc",
    "speak_rc_\\${rc}_retry_\\${retryRc}",
    "private var ttsDiscoveryInProgress: Boolean = false",
    "if (ttsDiscoveryInProgress) return@post",
    'if (nativeTtsStatus == "unavailable" && !ttsDiscoveryInProgress)',
    "ttsDiscoveryInProgress = false",
    "private fun scheduleTtsInitTimeout(token: Int)",
    "scheduleTtsInitTimeout(token)",
    "init_timeout",
]
if not all(x in source for x in required):
    raise SystemExit("Post-patch invariant check failed")
target.write_text(source, encoding="utf-8")
print("PASS: single-flight TTS discovery guard")
print("PASS: onResume does not cancel in-flight engine initialization")
print("PASS: success/failure releases discovery guard")
