# actions/college_schedule.py
# Production College Schedule Intelligence Engine for JARVIS (ScheduleParser, ScheduleStore, ScheduleQueryEngine)

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Any, List, Optional
from actions.college_mode import COLLEGE_CONFIG_PATH, load_college_config, teaching_day, break_message


class ScheduleParser:
    """Parses raw timetable structure into validated schedule records."""

    @staticmethod
    def parse_config(raw_data: Dict[str, Any]) -> Dict[str, Any]:
        timetable = raw_data.get("timetable", {})
        courses = {c.get("code", ""): c for c in raw_data.get("courses", [])}

        parsed_tt = {}
        for day, classes in timetable.items():
            parsed_classes = []
            for cls in classes:
                if cls.get("cancelled"):
                    continue
                full_course = cls.get("course_code") or cls.get("course", "")
                parts = full_course.split()
                base_code = f"{parts[0]} {parts[1]}" if len(parts) >= 2 else full_course
                session = cls.get("session") or (full_course[len(base_code):].strip() if len(full_course) > len(base_code) else "")
                c_info = courses.get(base_code, {})
                room = cls.get("room", "Room info unavailable")
                room_verified = cls.get("room_verified", True)
                if "UNVERIFIED" in str(room).upper():
                    room_verified = False
                faculty = cls.get("instructor") or c_info.get("instructor", "")
                if faculty and any(ph in faculty.lower() for ph in ["faculty", "placeholder", "unverified", "dr. csd", "dr. soe", "dr. phy", "dr. sns", "dr. mat", "dr. ece"]):
                    faculty = ""
                display_code = f"{base_code} {session}" if session else base_code
                parsed_classes.append({
                    "time": cls.get("time", ""),
                    "course_code": base_code,
                    "session": session,
                    "display_code": display_code,
                    "course_name": cls.get("name") or c_info.get("name", base_code),
                    "kind": cls.get("kind", "Class"),
                    "faculty": faculty,
                    "room": room,
                    "room_verified": room_verified,
                })
            parsed_tt[day.capitalize()] = parsed_classes

        return {
            "university": raw_data.get("university_name", "Shiv Nadar University"),
            "teaching_windows": raw_data.get("teaching_windows", {}),
            "active_semester": raw_data.get("active_semester"),
            "semester": raw_data.get("semester", "Monsoon Semester 2026"),
            "timetable": parsed_tt,
            "assignments": raw_data.get("assignments", []),
            "exams": raw_data.get("exams", []),
            "date_overrides": raw_data.get("date_overrides", {}),
            "user_overrides": raw_data.get("user_overrides", {})
        }


class ScheduleStore:
    """In-memory data store with JSON persistence backing."""

    def __init__(self, config_path: Path = COLLEGE_CONFIG_PATH):
        self.config_path = config_path
        self._data = self.reload()

    def reload(self) -> Dict[str, Any]:
        raw = load_college_config()
        self._data = ScheduleParser.parse_config(raw)
        return self._data

    def get_day_classes(self, day_name: str) -> List[Dict[str, Any]]:
        return self._data.get("timetable", {}).get(day_name.capitalize(), [])

    def import_timetable(self, timetable_data: Dict[str, Any], force: bool = False) -> bool:
        """Imports and validates a full weekly timetable structure, guarding locked USER_OVERRIDE."""
        from actions.college_mode import save_college_config
        raw = load_college_config()
        user_overrides = raw.get("user_overrides", {})
        if user_overrides.get("locked") and not force:
            for day, classes in timetable_data.items():
                day_cap = day.strip().capitalize()
                for cls in (classes if isinstance(classes, list) else []):
                    c_name = str(cls.get("course", "")).upper()
                    t_time = str(cls.get("time", ""))
                    if day_cap == "Monday" and ("08:00" in t_time or ("PHY" in c_name and "PRACTIC" in c_name)):
                        raise ValueError("SCHEDULE_CONFLICT: Monday 08:00 PHY Practicum is permanently removed by locked USER_OVERRIDE.")
                    if day_cap == "Tuesday" and user_overrides.get("overrides", {}).get("Tuesday", {}).get("deduplicate"):
                        t_courses = [str(c.get("course", "")).upper() for c in classes]
                        if len(t_courses) != len(set(t_courses)):
                            raise ValueError("SCHEDULE_CONFLICT: Tuesday timetable contains duplicate entries rejected by locked USER_OVERRIDE.")

        valid_days = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}
        formatted_tt = {}
        for day, classes in timetable_data.items():
            day_cap = day.strip().capitalize()
            if day_cap in valid_days and isinstance(classes, list):
                clean_classes = []
                for cls in classes:
                    if isinstance(cls, dict) and cls.get("course"):
                        room_val = str(cls.get("room", ""))
                        room_ver = cls.get("room_verified", True)
                        if "UNVERIFIED" in room_val.upper():
                            room_ver = False
                        clean_classes.append({
                            "time": str(cls.get("time", "09:00 - 10:00")),
                            "course": str(cls.get("course", "")).upper(),
                            "room": room_val,
                            "room_verified": room_ver,
                        })
                formatted_tt[day_cap] = clean_classes

        raw["timetable"] = formatted_tt
        if save_college_config(raw):
            self.reload()
            return True
        return False

    def update_class_slot(self, day: str, time_slot: str, course: str, room: str = "") -> bool:
        """Updates or appends a class slot for a specific day."""
        from actions.college_mode import save_college_config
        day_cap = day.strip().capitalize()
        raw = load_college_config()
        tt = raw.setdefault("timetable", {})
        day_classes = tt.setdefault(day_cap, [])

        updated = False
        for cls in day_classes:
            if cls.get("course", "").upper() == course.upper() or cls.get("time") == time_slot:
                cls["time"] = time_slot
                cls["course"] = course.upper()
                if room:
                    cls["room"] = room
                updated = True
                break

        if not updated:
            day_classes.append({
                "time": time_slot,
                "course": course.upper(),
                "room": room or "TBD"
            })

        if save_college_config(raw):
            self.reload()
            return True
        return False


class ScheduleQueryEngine:
    """High-level query engine supporting natural language college schedule queries."""

    def __init__(self, store: Optional[ScheduleStore] = None):
        self.store = store or ScheduleStore()

    def get_today_schedule(self, dt: Optional[datetime] = None) -> Dict[str, Any]:
        now = dt or datetime.now()
        day_name = now.strftime("%A")
        classes = self.store.get_day_classes(day_name) if teaching_day(self.store._data,now) else []
        override=self.store._data.get('date_overrides',{}).get(now.date().isoformat())
        if override is not None:
            classes=ScheduleParser.parse_config({'timetable':{day_name:override}})['timetable'][day_name]
        return {
            "day": day_name,
            "date": now.strftime("%Y-%m-%d"),
            "classes": classes,
            "count": len(classes)
        }

    def get_tomorrow_schedule(self, dt: Optional[datetime] = None) -> Dict[str, Any]:
        now = dt or datetime.now()
        tomorrow = now + timedelta(days=1)
        day_name = tomorrow.strftime("%A")
        classes = self.store.get_day_classes(day_name) if teaching_day(self.store._data,tomorrow) else []
        override=self.store._data.get('date_overrides',{}).get(tomorrow.date().isoformat())
        if override is not None:
            classes=ScheduleParser.parse_config({'timetable':{day_name:override}})['timetable'][day_name]
        return {
            "day": day_name,
            "date": tomorrow.strftime("%Y-%m-%d"),
            "classes": classes,
            "count": len(classes)
        }

    def get_current_or_next_class(self, dt: Optional[datetime] = None) -> Dict[str, Any]:
        now = dt or datetime.now()
        day_name = now.strftime("%A")
        today_classes = self.get_today_schedule(now)['classes']

        current_time_str = now.strftime("%H:%M")
        
        # Check current or upcoming class today
        for cls in today_classes:
            time_range = cls.get("time", "")
            if "-" in time_range:
                start_str, end_str = [t.strip() for t in time_range.split("-")]
                if start_str <= current_time_str <= end_str:
                    return {"status": "current", "class": cls, "day": day_name}
                elif current_time_str < start_str:
                    return {"status": "next", "class": cls, "day": day_name}

        # Fallback to next upcoming class within the week (checks tomorrow first)
        for offset in range(1, 8):
            future = now + timedelta(days=offset)
            future_name = future.strftime("%A")
            future_classes = self.get_today_schedule(future)["classes"]
            if future_classes:
                return {"status": "next", "class": future_classes[0], "day": future_name, "date": future.date().isoformat()}

        return {"status": "none", "message": "No upcoming classes found.",
                "academic_break": not teaching_day(self.store._data, now)}

    def query_schedule_natural(self, prompt: str, dt: Optional[datetime] = None) -> Dict[str, Any]:
        now = dt or datetime.now()
        p_lower = (prompt or "").lower()
        try:
            from core.language_policy import detect_turn_language
            lang = detect_turn_language(prompt or "").language
        except Exception:
            lang = "english"

        def _format_room(c):
            r = c.get("room", "TBD")
            if not c.get("room_verified", True) or "UNVERIFIED" in str(r).upper():
                return f"{r} (UNVERIFIED)"
            return r

        def _format_class(c):
            r_str = _format_room(c)
            fac = c.get("faculty", "")
            fac_str = f" by {fac}" if fac and fac.strip() else ""
            code_str = c.get("display_code") or c.get("course_code")
            return f"• {c['time']}: {c['course_name']} ({code_str}) in {r_str}{fac_str}"

        if any(k in p_lower for k in ["spring 2027", "monsoon 2027", "next semester", "semester status", "semester history", "auto-sync", "autosync"]):
            try:
                from actions.semester_autosync import get_semester_autosync
                eng = get_semester_autosync()
                summary = eng.status_summary()
                return {
                    "success": True,
                    "type": "semester_status",
                    "message": eng.next_semester_status_message(),
                    "data": summary,
                }
            except Exception:
                pass

        if any(k in p_lower for k in ["next class", "abhi meri class", "current class", "अगली क्लास", "अभी क्लास", "अभी मेरी क्लास"]):
            status_res = self.get_current_or_next_class(now)
            if status_res["status"] == "current":
                cls = status_res["class"]
                fac = f" with {cls['faculty']}" if cls.get("faculty") else ""
                room_s = _format_room(cls)
                if lang == "hindi":
                    msg = f"अभी आपकी {cls['course_name']} ({cls['course_code']}) क्लास {room_s} में चल रही है ({cls['time']})।"
                elif lang == "hinglish":
                    msg = f"Abhi aapki {cls['course_name']} ({cls['course_code']}) class {room_s}{fac} mein chal rahi hai ({cls['time']})."
                else:
                    msg = f"Right now, you have {cls['course_name']} ({cls['course_code']}) in {room_s}{fac} ({cls['time']})."
            elif status_res["status"] == "next":
                cls = status_res["class"]
                fac = f" with {cls['faculty']}" if cls.get("faculty") else ""
                room_s = _format_room(cls)
                if lang == "hindi":
                    msg = f"आपकी अगली क्लास {cls['course_name']} ({cls['course_code']}) {room_s} में {cls['time']} ({status_res['day']}) को है।"
                elif lang == "hinglish":
                    msg = f"Aapki agli class {cls['course_name']} ({cls['course_code']}) {room_s}{fac} mein {cls['time']} ({status_res['day']}) ko hai."
                else:
                    msg = f"Your next class is {cls['course_name']} ({cls['course_code']}) in {room_s}{fac} at {cls['time']} ({status_res['day']})."
            else:
                if lang == "hindi":
                    msg = "आज आपकी कोई और क्लास बाकी नहीं है।"
                elif lang == "hinglish":
                    msg = "Aaj aapki aur koi class baki nahi hai."
                else:
                    msg = "You have no more classes remaining today, sir."
            if status_res.get("academic_break"):
                msg = break_message(lang)
            return {"success": True, "type": "current_next_class", "message": msg, "data": status_res}

        elif any(k in p_lower for k in ["today", "aaj", "aaj meri class", "aaj college", "आज"]):
            today_res = self.get_today_schedule(now)
            classes = today_res["classes"]
            is_break = not teaching_day(self.store._data, now) and not classes
            if is_break:
                msg = break_message(lang)
            elif not classes:
                if lang == "hindi":
                    msg = f"आज ({today_res['day']}) कोई क्लास निर्धारित नहीं है।"
                elif lang == "hinglish":
                    msg = f"Aaj ({today_res['day']}) koi class scheduled nahi hai."
                else:
                    msg = f"No classes scheduled for today ({today_res['day']}), sir."
            else:
                items = [_format_class(c) for c in classes]
                if lang == "hindi":
                    msg = f"आज ({today_res['day']}) का शेड्यूल ({len(classes)} क्लास):\n" + "\n".join(items)
                elif lang == "hinglish":
                    msg = f"Aaj ({today_res['day']}) ka schedule ({len(classes)} classes):\n" + "\n".join(items)
                else:
                    msg = f"Today's ({today_res['day']}) Schedule ({len(classes)} classes):\n" + "\n".join(items)
            return {"success": True, "type": "today_schedule", "message": msg, "data": {**today_res, "academic_break": is_break}}

        elif any(k in p_lower for k in ["tomorrow", "kal", "kal kiski class", "कल"]):
            tom_res = self.get_tomorrow_schedule(now)
            classes = tom_res["classes"]
            is_break = not teaching_day(self.store._data, now + timedelta(days=1)) and not classes
            if is_break:
                msg = break_message(lang)
            elif not classes:
                if lang == "hindi":
                    msg = f"कल ({tom_res['day']}) कोई क्लास निर्धारित नहीं है।"
                elif lang == "hinglish":
                    msg = f"Kal ({tom_res['day']}) koi class scheduled nahi hai."
                else:
                    msg = f"No classes scheduled for tomorrow ({tom_res['day']}), sir."
            else:
                items = [_format_class(c) for c in classes]
                if lang == "hindi":
                    msg = f"कल ({tom_res['day']}) का शेड्यूल:\n" + "\n".join(items)
                elif lang == "hinglish":
                    msg = f"Kal ({tom_res['day']}) ka schedule:\n" + "\n".join(items)
                else:
                    msg = f"Tomorrow's ({tom_res['day']}) Schedule:\n" + "\n".join(items)
            return {"success": True, "type": "tomorrow_schedule", "message": msg, "data": tom_res}

        elif "room" in p_lower:
            status_res = self.get_current_or_next_class(now)
            if status_res["status"] == "current":
                cls = status_res["class"]
                fac = f" with {cls['faculty']}" if cls.get("faculty") else ""
                msg = f"Right now, you have {cls['course_name']} ({cls['course_code']}) in {_format_room(cls)}{fac} ({cls['time']})."
            elif status_res["status"] == "next":
                cls = status_res["class"]
                fac = f" with {cls['faculty']}" if cls.get("faculty") else ""
                msg = f"Your next class is {cls['course_name']} ({cls['course_code']}) in {_format_room(cls)}{fac} at {cls['time']} ({status_res['day']})."
            else:
                msg = "You have no more classes remaining today, sir."
            if status_res.get("academic_break"):
                msg = break_message(lang)
            return {"success": True, "type": "current_next_class", "message": msg, "data": status_res}

        # Day mapping for English and Hindi/Hinglish
        day_map = {
            "monday": "Monday", "somwar": "Monday",
            "tuesday": "Tuesday", "mangalwar": "Tuesday",
            "wednesday": "Wednesday", "budhwar": "Wednesday",
            "thursday": "Thursday", "guruwar": "Thursday", "veervar": "Thursday",
            "friday": "Friday", "shukrawar": "Friday",
            "saturday": "Saturday", "shanivar": "Saturday",
            "sunday": "Sunday", "ravivar": "Sunday"
        }
        for kw, d_name in day_map.items():
            if kw in p_lower:
                classes = self.store.get_day_classes(d_name)
                if not classes:
                    msg = f"No classes scheduled for {d_name}, Boss."
                else:
                    items = [_format_class(c) for c in classes]
                    msg = f"{d_name} Schedule ({len(classes)} classes):\n" + "\n".join(items)
                return {"success": True, "type": "day_schedule", "day": d_name, "message": msg}

        # Professor / Faculty inquiry
        if any(k in p_lower for k in ["professor", "instructor", "faculty", "kaun padhata hai", "teacher"]):
            courses = self.store._data.get("courses", []) if hasattr(self.store, "_data") else []
            raw = load_college_config()
            courses_list = raw.get("courses", [])
            items = [f"• {c.get('name')} ({c.get('code')}): {c.get('instructor', 'N/A')}" for c in courses_list]
            msg = "Faculty list for your enrolled courses, Boss:\n" + "\n".join(items)
            return {"success": True, "type": "faculty_info", "message": msg}

        # General schedule overview
        today_res = self.get_today_schedule(now)
        msg = f"College Schedule Overview — {today_res['day']}: {today_res['count']} classes scheduled."
        return {"success": True, "type": "general_schedule", "message": msg}


# Global singleton instance
schedule_query_engine = ScheduleQueryEngine()
