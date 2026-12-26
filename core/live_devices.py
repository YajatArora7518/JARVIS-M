"""Keep user-selected devices stable across PortAudio index changes."""
import threading


def catalog(sd, kind):
    devices = sd.query_devices()
    labels = {}
    for i, row in enumerate(devices):
        if not row.get("max_"+kind+"_channels",0):
            continue
        label = f"{row['name']} · {sd.query_hostapis(row['hostapi'])['name']}"
        labels.setdefault(label,[]).append(i)
    out = {}
    for label, ids in labels.items():
        if len(ids) == 1:
            out[label] = ids[0]
        else:
            for dev_idx in ids:
                out[f"{label} #{dev_idx}"] = dev_idx
    return out


def selected(sd, ui, kind):
    name=getattr(ui,"companion_"+kind,"")
    if not isinstance(name,str) or not name:
        return None
    index=catalog(sd,kind).get(name)
    if index is None:
        raise RuntimeError("Selected "+kind+" device unavailable. Reconnect it or select the system default.")
    return index


def device_options(dialog,form,fields,prefs):
    from PyQt6.QtWidgets import QComboBox
    from PyQt6.QtCore import QTimer
    result=[]
    boxes={}
    for kind,title in (("input","Live microphone"),("output","Live speaker (restart)")):
        field=boxes[kind]=QComboBox()
        field.setMaximumWidth(260)
        field.addItem("System default","")
        if prefs[kind]:
            field.addItem(prefs[kind],prefs[kind])
            field.setCurrentIndex(1)
        form.addRow(title,field)
        fields[kind]=field.currentData
    def query():
        try:
            import sounddevice as sd
            result.append({kind:catalog(sd,kind) for kind in boxes})
        except Exception:
            result.append({})
    timer=QTimer(dialog)
    def display():
        if not result:
            return
        timer.stop()
        for k,field in boxes.items():
            for name in result[0].get(k,{}):
                if field.findData(name)<0:
                    field.addItem(name,name)
            if not result[0]:
                field.setToolTip("Could not query audio devices")
    timer.timeout.connect(display)
    timer.start(160)
    threading.Thread(target=query,name="Orb-audio-devices",daemon=True).start()
