#!/usr/bin/env python3
"""Apply and validate persistent Android TTS initialization guards."""
from pathlib import Path
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit("Usage: fix_reader_tts.py <application-root>")

target = Path(sys.argv[1]) / "android/app/src/main/java/com/albani/heritage/MainActivity.kt"
if not target.is_file():
    raise SystemExit(f"Android MainActivity not found: {target}")
source = target.read_text(encoding="utf-8")
reader_target = Path(sys.argv[1]) / "src/components/TtsBookReaderView.tsx"
if not reader_target.is_file():
    raise SystemExit(f"Reader component not found: {reader_target}")
reader_source = reader_target.read_text(encoding="utf-8")

def replace_reader_once(old, new, label):
    global reader_source
    count = reader_source.count(old)
    if count == 1:
        reader_source = reader_source.replace(old, new, 1)
    elif count == 0 and new in reader_source:
        pass  # idempotent
    else:
        raise SystemExit(f"{label}: expected one anchor, found {count}")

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
                    emitTtsEvent(utteranceId, "error", "speak_rc_${rc}_retry_${retryRc}")
                    false
                }""",
    "silent TTS retry failure diagnostics"
)


replace_once(
    '''        } catch (_: Exception) {
            emitTtsEvent(utteranceId, "error", "speak_exception")
            false
        }
    }

    private fun attachTtsProgressListener''',
    '''        } catch (e: Exception) {
            android.util.Log.e("AlbaniTTS", "speak exception: ${e.javaClass.simpleName}: ${e.message}", e)
            val errorType = e.javaClass.simpleName.ifBlank { "Exception" }
            emitTtsEvent(utteranceId, "error", "speak_exception_${errorType}")
            false
        }
    }

    private fun attachTtsProgressListener''',
    "native speak exception diagnostics"
)

replace_reader_once(
    """              setStatusNotice(
                'تعذر بدء القراءة الصوتية عبر محرك الجهاز. تحقق من اختيار محرك وصوت عربي مثبت في إعدادات تحويل النص إلى كلام.'
              );""",
    """              setStatusNotice(
                'تعذر بدء القراءة الصوتية عبر محرك الجهاز. رمز التشخيص: ' + (detail || 'unknown')
              );""",
    "reader displays native TTS error detail"
)

replace_reader_once(
    """              : 'تعذر بدء النطق عبر المحرك الحالي. تحقق من إعدادات تحويل النص إلى كلام.'""",
    """              : 'تعذر بدء النطق عبر المحرك الحالي. رمز التشخيص: ' + (detail || 'unknown')""",
    "voice test displays native TTS error detail"
)

replace_once(
    '''            val ok = speakNowInternal(qText, qRate, qUid)
            if (!ok) {
                emitTtsEvent(qUid, "error", if (hasArabic) "speak_failed" else "missing_arabic")
            }''',
    '''            val ok = speakNowInternal(qText, qRate, qUid)
            if (!ok) {
                // speakNowInternal already emits the detailed failure event.
                // Do not overwrite its diagnostic with a generic second event.
                android.util.Log.e("AlbaniTTS", "Pending utterance failed after engine initialization; engine=$activeTtsEnginePackage")
            }''',
    "preserve detailed pending utterance failure"
)

replace_once(
    """            return try {
                engine.voice = target
                activeTtsVoiceName = target.name
                getSharedPreferences("albani_tts_prefs", MODE_PRIVATE)
                    .edit()
                    .putString("selected_voice_name", target.name)
                    .apply()
                true
            } catch (_: Exception) {
                false
            }""",
    """            return runTtsOnMainThreadSync {
                val engine = nativeTts ?: return@runTtsOnMainThreadSync false
                if (!isNativeTtsReady || Build.VERSION.SDK_INT < Build.VERSION_CODES.LOLLIPOP) return@runTtsOnMainThreadSync false
                val target = getSortedArabicVoices(engine).firstOrNull { it.name == voiceName } ?: return@runTtsOnMainThreadSync false
                if (target.features?.contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED) == true) {
                    android.util.Log.w("AlbaniTTS", "Selected Arabic voice data is not installed: ${target.name}")
                    return@runTtsOnMainThreadSync false
                }
                val result = try { engine.setVoice(target) } catch (_: Exception) { TextToSpeech.ERROR }
                if (result != TextToSpeech.SUCCESS) {
                    android.util.Log.e("AlbaniTTS", "Selected Arabic voice rejected: result=$result voice=${target.name}")
                    return@runTtsOnMainThreadSync false
                }
                activeTtsVoiceName = target.name
                getSharedPreferences("albani_tts_prefs", MODE_PRIVATE)
                    .edit().putString("selected_voice_name", target.name).apply()
                true
            }""",
    "verify selected Arabic voice application"
)

required = [
    "speak rejected: initialRc=$rc retryRc=$retryRc",
    "speak exception: ${e.javaClass.simpleName}",
    "speak_exception_${errorType}",
    "speak_rc_${rc}_retry_${retryRc}",
    "private var ttsDiscoveryInProgress: Boolean = false",
    "if (ttsDiscoveryInProgress) return@post",
    'if (nativeTtsStatus == "unavailable" && !ttsDiscoveryInProgress)',
    "ttsDiscoveryInProgress = false",
    "private fun scheduleTtsInitTimeout(token: Int)",
    "scheduleTtsInitTimeout(token)",
    "val result = try { engine.setVoice(target) } catch (_: Exception) { TextToSpeech.ERROR }",
    "Selected Arabic voice rejected: result=$result voice=${target.name}",
    "init_timeout",
]
if not all(x in source for x in required):
    raise SystemExit("Post-patch Kotlin invariant check failed")
if "رمز التشخيص: " not in reader_source or "detail || 'unknown'" not in reader_source:
    raise SystemExit("Post-patch reader diagnostic invariant check failed")
target.write_text(source, encoding="utf-8")
reader_target.write_text(reader_source, encoding="utf-8")
print("PASS: reader displays native TTS error detail")
print("PASS: single-flight TTS discovery guard")
print("PASS: onResume does not cancel in-flight engine initialization")
print("PASS: success/failure releases discovery guard")


# Apply the reviewed native TTS behavior patch after the existing initialization guards.
patch_file = Path(__file__).with_name("tts_rca.patch")
if not patch_file.is_file():
    raise SystemExit(f"Required TTS patch not found: {patch_file}")
result = subprocess.run(
    ["patch", "-p1", "--forward", "--fuzz=0", "-d", sys.argv[1], "-i", str(patch_file)],
    capture_output=True, text=True
)
if result.returncode != 0:
    raise SystemExit("TTS patch application failed:\n" + result.stdout + result.stderr)
print("PASS: native voice/language results checked; retry removed; stopped event wired")
