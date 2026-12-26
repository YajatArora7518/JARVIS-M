import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, patch


def test_muted_boot_no_recognition_then_resume():
    import main
    ui=SimpleNamespace(muted=True,write_log=Mock())
    jl=SimpleNamespace(ui=ui,_is_shutting_down=lambda:False,_dictation=("off",0),out_queue=None)
    async def run():
        jl.out_queue=asyncio.Queue()
        with patch("actions.mic_control.get_jarvis_mic_enabled",return_value=True), patch(
                "core.local_stt.get_local_stt",return_value=Mock()) as load,patch.object(main,"_ensure_voice_runtime_loaded"):
            task=asyncio.create_task(main.JarvisLive._local_stt_loop(jl))
            await asyncio.sleep(.12)
            load.assert_not_called()
            assert jl._waiting_for_recognizer
            ui.muted=False
            for i in range(35):
                await asyncio.sleep(.02)
                if not jl._waiting_for_recognizer:
                    break
            jl._is_shutting_down=lambda:True
            await asyncio.wait_for(task,1)
            load.assert_called_once()
            assert jl._dictation_ready and not jl._waiting_for_recognizer
    asyncio.run(run())


def test_moving_guide_and_limits():
    from core.live_marks import translated_origin
    from PyQt6.QtCore import QRect
    screen=QRect(-1920,0,1280,720)
    initial=(-1080,150,-780,450)
    assert translated_origin(initial,(-980,300,-680,600),1.5,screen)==(-1293,200)
    assert translated_origin(initial,(-980,300,-680,601),1.5,screen) is None
    assert translated_origin(initial,(20,300,320,600),1.5,screen) is None


def test_pointer_is_visual_only():
    from core.live_marks import Marks
    from PyQt6.QtCore import QRectF,Qt
    from PyQt6.QtWidgets import QApplication
    app=QApplication.instance() or QApplication([])
    widget=Marks(dict(thickness=3,ink="#ffaa00",reduced=True),False)
    rect=QRectF(55,22,60,22)
    widget.guide("File",rect)
    assert widget.pointer==rect.center()
    assert widget.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert not widget.grab().isNull()
    widget.dismiss()
    assert widget.pointer is None and not widget.motion.isActive()
    widget.deleteLater()
    app.processEvents()

