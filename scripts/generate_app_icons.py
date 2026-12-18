"""scripts/generate_app_icons.py
Generates clean, premium vector SVG icons for all JARVIS apps into assets/icons/apps/.
"""
from pathlib import Path

ICONS = {
    "mail.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <path d="M8 14C8 11.79 9.79 10 12 10H36C38.21 10 40 11.79 40 14V34C40 36.21 38.21 38 36 38H12C9.79 38 8 36.21 8 34V14Z" fill="#F8F9FA" stroke="#E5E7EB" stroke-width="1.5"/>
  <path d="M8 14L24 26L40 14" stroke="#EA4335" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M8 34L18 23" stroke="#4285F4" stroke-width="2.5" stroke-linecap="round"/>
  <path d="M40 34L30 23" stroke="#34A853" stroke-width="2.5" stroke-linecap="round"/>
  <path d="M24 26L20 22.5" stroke="#FBBC05" stroke-width="2.5" stroke-linecap="round"/>
</svg>''',

    "calendar.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="7" y="9" width="34" height="32" rx="6" fill="#FFFFFF" stroke="#E5E7EB" stroke-width="1.5"/>
  <path d="M7 15C7 11.69 9.69 9 13 9H35C38.31 9 41 11.69 41 15V19H7V15Z" fill="#4285F4"/>
  <circle cx="16" cy="14" r="2" fill="#FFFFFF"/>
  <circle cx="32" cy="14" r="2" fill="#FFFFFF"/>
  <text x="24" y="34" font-family="'Segoe UI', Roboto, sans-serif" font-size="14" font-weight="bold" fill="#1A73E8" text-anchor="middle">31</text>
</svg>''',

    "whatsapp.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="24" cy="24" r="18" fill="#25D366"/>
  <path d="M15 33L16.5 28C15.5 26.5 15 24.5 15 22.5C15 17.8 19 14 24 14C28.9 14 33 17.8 33 22.5C33 27.2 28.9 31 24 31C22.2 31 20.5 30.5 19 29.5L15 33Z" fill="#FFFFFF"/>
  <path d="M21 19C20.5 19 19.8 19.3 19.5 20C19.1 20.9 19 22.5 20.5 24.5C22 26.5 23.8 27.5 25.5 27.8C27 28 27.8 27.2 28.2 26.5C28.4 26 28.1 25.5 27.6 25.2L26 24.5C25.6 24.3 25.2 24.4 25 24.7L24.5 25.3C24.3 25.5 24 25.5 23.7 25.3C22.8 24.8 21.5 23.5 21 22.5C20.8 22.2 20.9 21.9 21.1 21.7L21.7 21.1C22 20.8 22 20.4 21.8 20.1L21.3 19.2C21.2 19 21.1 19 21 19Z" fill="#25D366"/>
</svg>''',

    "spotify.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="24" cy="24" r="18" fill="#1DB954"/>
  <path d="M16 20C21.5 18.5 28.5 19 32 21.5" stroke="#FFFFFF" stroke-width="2.8" stroke-linecap="round"/>
  <path d="M17.5 24C22 22.8 27.5 23.2 30.5 25.2" stroke="#FFFFFF" stroke-width="2.3" stroke-linecap="round"/>
  <path d="M19 28C22.5 27 26.5 27.3 29 28.8" stroke="#FFFFFF" stroke-width="1.8" stroke-linecap="round"/>
</svg>''',

    "youtube.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="7" y="13" width="34" height="22" rx="7" fill="#FF0000"/>
  <polygon points="21,19 31,24 21,29" fill="#FFFFFF"/>
</svg>''',

    "chrome.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="24" cy="24" r="18" fill="#FFFFFF" stroke="#E5E7EB" stroke-width="1"/>
  <path d="M24 6C29.5 6 34.3 8.5 37.5 12.5L27 23.5H13C14.5 13 18.5 6 24 6Z" fill="#EA4335"/>
  <path d="M37.5 12.5C40.3 16 42 20 42 24C42 30.5 38.5 36.2 33.5 39.5L24 24L37.5 12.5Z" fill="#FBBC05"/>
  <path d="M33.5 39.5C29 42 23.5 42.5 18.5 40.5C13.5 38.5 9.5 34.5 7.5 29.5L18.5 18L33.5 39.5Z" fill="#34A853"/>
  <circle cx="24" cy="24" r="7" fill="#4285F4"/>
  <circle cx="24" cy="24" r="6" fill="#FFFFFF"/>
  <circle cx="24" cy="24" r="4.5" fill="#4285F4"/>
</svg>''',

    "college.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <polygon points="24,9 6,18 24,27 42,18" fill="#1E40AF"/>
  <polygon points="24,11 9,18 24,25 39,18" fill="#2563EB"/>
  <path d="M12 21.5V31C12 34 17.5 37 24 37C30.5 37 36 34 36 31V21.5L24 27.5L12 21.5Z" fill="#1D4ED8"/>
  <path d="M39 19.5V30C38 31 37 33 37 34" stroke="#D97706" stroke-width="2" stroke-linecap="round"/>
  <circle cx="37" cy="35" r="1.5" fill="#D97706"/>
</svg>''',

    "attendance.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="10" y="8" width="28" height="34" rx="5" fill="#F8FAFC" stroke="#059669" stroke-width="2"/>
  <rect x="18" y="5" width="12" height="6" rx="2" fill="#10B981"/>
  <path d="M17 22L22 27L32 17" stroke="#059669" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
  <line x1="16" y1="33" x2="32" y2="33" stroke="#CBD5E1" stroke-width="2" stroke-linecap="round"/>
</svg>''',

    "timetable.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="8" y="8" width="32" height="32" rx="6" fill="#F8FAFC" stroke="#6366F1" stroke-width="2"/>
  <line x1="8" y1="16" x2="40" y2="16" stroke="#6366F1" stroke-width="2"/>
  <line x1="16" y1="8" x2="16" y2="40" stroke="#E2E8F0" stroke-width="1.5"/>
  <line x1="24" y1="8" x2="24" y2="40" stroke="#E2E8F0" stroke-width="1.5"/>
  <line x1="32" y1="8" x2="32" y2="40" stroke="#E2E8F0" stroke-width="1.5"/>
  <line x1="8" y1="24" x2="40" y2="24" stroke="#E2E8F0" stroke-width="1.5"/>
  <line x1="8" y1="32" x2="40" y2="32" stroke="#E2E8F0" stroke-width="1.5"/>
  <rect x="17.5" y="17.5" width="5" height="5" rx="1.5" fill="#4F46E5"/>
  <rect x="25.5" y="25.5" width="5" height="5" rx="1.5" fill="#6366F1"/>
  <rect x="33.5" y="17.5" width="5" height="5" rx="1.5" fill="#818CF8"/>
</svg>''',

    "documents.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <path d="M12 8C10.9 8 10 8.9 10 10V38C10 39.1 10.9 40 12 40H36C37.1 40 38 39.1 38 38V18L28 8H12Z" fill="#F8FAFC" stroke="#3B82F6" stroke-width="2"/>
  <polygon points="28,8 28,18 38,18" fill="#DBEAFE"/>
  <line x1="16" y1="24" x2="32" y2="24" stroke="#3B82F6" stroke-width="2" stroke-linecap="round"/>
  <line x1="16" y1="29" x2="30" y2="29" stroke="#94A3B8" stroke-width="2" stroke-linecap="round"/>
  <line x1="16" y1="34" x2="26" y2="34" stroke="#94A3B8" stroke-width="2" stroke-linecap="round"/>
</svg>''',

    "coding.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="7" y="9" width="34" height="30" rx="6" fill="#0F172A"/>
  <circle cx="12" cy="14" r="1.5" fill="#EF4444"/>
  <circle cx="16" cy="14" r="1.5" fill="#F59E0B"/>
  <circle cx="20" cy="14" r="1.5" fill="#10B981"/>
  <path d="M17 23L12 27L17 31" stroke="#38BDF8" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M31 23L36 27L31 31" stroke="#38BDF8" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
  <line x1="26" y1="21" x2="22" y2="33" stroke="#94A3B8" stroke-width="2" stroke-linecap="round"/>
</svg>''',

    "terminal.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="7" y="9" width="34" height="30" rx="6" fill="#1E293B"/>
  <path d="M14 20L19 24L14 28" stroke="#10B981" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
  <line x1="22" y1="28" x2="32" y2="28" stroke="#38BDF8" stroke-width="2.5" stroke-linecap="round"/>
</svg>''',

    "stock.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="8" y="8" width="32" height="32" rx="6" fill="#F0FDF4" stroke="#10B981" stroke-width="1.5"/>
  <polyline points="12,32 20,24 26,28 36,15" fill="none" stroke="#059669" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
  <polygon points="32,15 36,15 36,19" fill="#059669"/>
  <line x1="12" y1="36" x2="36" y2="36" stroke="#94A3B8" stroke-width="1.5"/>
</svg>''',

    "tasks.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="8" y="8" width="32" height="32" rx="6" fill="#FFFBEB" stroke="#F59E0B" stroke-width="1.5"/>
  <path d="M14 18L18 22L28 12" stroke="#059669" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
  <line x1="22" y1="26" x2="34" y2="26" stroke="#D97706" stroke-width="2" stroke-linecap="round"/>
  <line x1="22" y1="32" x2="31" y2="32" stroke="#D97706" stroke-width="2" stroke-linecap="round"/>
  <circle cx="16" cy="26" r="2" fill="#F59E0B"/>
  <circle cx="16" cy="32" r="2" fill="#F59E0B"/>
</svg>''',

    "settings.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="24" cy="24" r="6" fill="none" stroke="#4B5563" stroke-width="3"/>
  <path d="M24 10V14M24 34V38M10 24H14M34 24H38M14.1 14.1L16.9 16.9M31.1 31.1L33.9 33.9M14.1 33.9L16.9 31.1M31.1 16.9L33.9 14.1" stroke="#4B5563" stroke-width="3" stroke-linecap="round"/>
</svg>''',

    "research.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="22" cy="22" r="11" fill="#F3E8FF" stroke="#8B5CF6" stroke-width="2.5"/>
  <line x1="30" y1="30" x2="38" y2="38" stroke="#7C3AED" stroke-width="3.5" stroke-linecap="round"/>
  <circle cx="22" cy="22" r="4" fill="#7C3AED"/>
  <path d="M17 19C18 17 21 16 23 16" stroke="#C4B5FD" stroke-width="1.5" stroke-linecap="round"/>
</svg>''',

    "agents.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="24" cy="20" r="10" fill="#FDF2F8" stroke="#EC4899" stroke-width="2"/>
  <circle cx="20" cy="18" r="2" fill="#DB2777"/>
  <circle cx="28" cy="18" r="2" fill="#DB2777"/>
  <path d="M20 24C21.5 26 26.5 26 28 24" stroke="#DB2777" stroke-width="2" stroke-linecap="round"/>
  <line x1="24" y1="10" x2="24" y2="6" stroke="#EC4899" stroke-width="2"/>
  <circle cx="24" cy="5" r="2" fill="#F43F5E"/>
  <rect x="16" y="32" width="16" height="8" rx="3" fill="#EC4899"/>
</svg>''',

    "briefing.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="24" cy="28" r="10" fill="#F59E0B"/>
  <line x1="24" y1="12" x2="24" y2="15" stroke="#F59E0B" stroke-width="2.5" stroke-linecap="round"/>
  <line x1="12" y1="28" x2="9" y2="28" stroke="#F59E0B" stroke-width="2.5" stroke-linecap="round"/>
  <line x1="36" y1="28" x2="39" y2="28" stroke="#F59E0B" stroke-width="2.5" stroke-linecap="round"/>
  <line x1="15.5" y1="19.5" x2="13.5" y2="17.5" stroke="#F59E0B" stroke-width="2.5" stroke-linecap="round"/>
  <line x1="32.5" y1="19.5" x2="34.5" y2="17.5" stroke="#F59E0B" stroke-width="2.5" stroke-linecap="round"/>
  <rect x="8" y="28" width="32" height="12" rx="3" fill="#FFFFFF" stroke="#E5E7EB" stroke-width="1"/>
  <line x1="13" y1="33" x2="35" y2="33" stroke="#D97706" stroke-width="2" stroke-linecap="round"/>
  <line x1="13" y1="37" x2="27" y2="37" stroke="#CBD5E1" stroke-width="1.5" stroke-linecap="round"/>
</svg>''',

    "system_health.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="8" y="10" width="32" height="28" rx="5" fill="#ECFEFF" stroke="#06B6D4" stroke-width="2"/>
  <polyline points="12,24 18,24 21,17 25,31 29,21 32,24 36,24" fill="none" stroke="#0891B2" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
</svg>''',

    "notifications.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <path d="M24 8C19 8 15 12 15 17V26L12 29V31H36V29L33 26V17C33 12 29 8 24 8Z" fill="#F59E0B"/>
  <circle cx="24" cy="35" r="3" fill="#D97706"/>
  <circle cx="34" cy="14" r="4" fill="#EF4444"/>
</svg>''',

    "home.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <polygon points="24,9 8,22 13,22 13,38 21,38 21,28 27,28 27,38 35,38 35,22 40,22" fill="#2563EB"/>
</svg>''',

    "chats.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <path d="M12 12H30C32.2 12 34 13.8 34 16V26C34 28.2 32.2 30 30 30H18L12 35V12Z" fill="#3B82F6"/>
  <path d="M36 18H38C39.1 18 40 18.9 40 20V34L35 30H24C22.9 30 22 29.1 22 28V26" stroke="#93C5FD" stroke-width="2" stroke-linecap="round" fill="none"/>
</svg>''',

    "frames.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="9" y="9" width="13" height="13" rx="3" fill="#64748B"/>
  <rect x="26" y="9" width="13" height="13" rx="3" fill="#94A3B8"/>
  <rect x="9" y="26" width="13" height="13" rx="3" fill="#94A3B8"/>
  <rect x="26" y="26" width="13" height="13" rx="3" fill="#64748B"/>
</svg>''',

    "boards.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="8" y="9" width="9" height="30" rx="3" fill="#8B5CF6"/>
  <rect x="19.5" y="9" width="9" height="22" rx="3" fill="#A78BFA"/>
  <rect x="31" y="9" width="9" height="16" rx="3" fill="#C4B5FD"/>
</svg>''',

    "web_studio.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="24" cy="24" r="16" fill="none" stroke="#0284C7" stroke-width="2.5"/>
  <ellipse cx="24" cy="24" rx="7" ry="16" fill="none" stroke="#0284C7" stroke-width="2"/>
  <line x1="8" y1="24" x2="40" y2="24" stroke="#0284C7" stroke-width="2"/>
</svg>''',

    "connections.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <circle cx="16" cy="16" r="6" fill="#10B981"/>
  <circle cx="32" cy="32" r="6" fill="#059669"/>
  <circle cx="32" cy="16" r="4" fill="#6EE7B7"/>
  <line x1="16" y1="16" x2="32" y2="32" stroke="#10B981" stroke-width="3"/>
  <line x1="16" y1="16" x2="32" y2="16" stroke="#A7F3D0" stroke-width="2"/>
</svg>''',

    "voice.svg": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
  <rect width="48" height="48" rx="10" fill="#FFFFFF"/>
  <rect x="19" y="10" width="10" height="18" rx="5" fill="#F59E0B"/>
  <path d="M13 22C13 28 17.5 32 24 32C30.5 32 35 28 35 22" stroke="#D97706" stroke-width="2.5" stroke-linecap="round" fill="none"/>
  <line x1="24" y1="32" x2="24" y2="38" stroke="#D97706" stroke-width="2.5" stroke-linecap="round"/>
</svg>''',
}


def main():
    target_dir = Path(__file__).resolve().parent.parent / "assets" / "icons" / "apps"
    target_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for name, content in ICONS.items():
        p = target_dir / name
        p.write_text(content.strip(), encoding="utf-8")
        count += 1
    print(f"Successfully generated {count} SVG icons in {target_dir}")


if __name__ == "__main__":
    main()
