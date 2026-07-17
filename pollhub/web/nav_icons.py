"""Icone SVG della bottom nav (sez. 7), una per voce di `routes._VOCI_NAV`.

In precedenza le icone erano singoli caratteri Unicode (⌂ ≣ ◐ ▦ ⎘): il
loro aspetto dipende dal font di sistema del dispositivo che le
visualizza, quindi possono rendere in modo diverso — o non renderizzare
affatto — a seconda di browser/OS. Queste sono SVG inline disegnate a
mano (stroke="currentColor", eredita il colore attivo/inattivo già
gestito da `_voci_nav`), stesso aspetto ovunque. viewBox 0 0 24 24,
stile a linee sottili coerente con l'estetica editoriale del resto
dell'app (nessun fill pieno tranne dove serve a comunicare il concetto,
es. la metà piena dell'icona "Partiti")."""

from __future__ import annotations

_STROKE = 'fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"'

ICONE_NAV: dict[str, str] = {
    "home": f'''<svg viewBox="0 0 24 24" width="21" height="21" {_STROKE}>
        <path d="M3.5 11.5 12 4l8.5 7.5"/>
        <path d="M5.5 10v9a1 1 0 0 0 1 1h11a1 1 0 0 0 1-1v-9"/>
        <path d="M9.5 20v-6.5h5V20"/>
    </svg>''',
    "sondaggi": f'''<svg viewBox="0 0 24 24" width="21" height="21" {_STROKE}>
        <line x1="5" y1="20" x2="5" y2="12"/>
        <line x1="12" y1="20" x2="12" y2="5.5"/>
        <line x1="19" y1="20" x2="19" y2="15"/>
    </svg>''',
    "partiti": '''<svg viewBox="0 0 24 24" width="21" height="21">
        <circle cx="12" cy="12" r="8.3" fill="none" stroke="currentColor" stroke-width="1.7"/>
        <path d="M12 3.7a8.3 8.3 0 0 1 0 16.6z" fill="currentColor"/>
    </svg>''',
    "istituti": f'''<svg viewBox="0 0 24 24" width="21" height="21" {_STROKE}>
        <rect x="3.6" y="3.6" width="6.8" height="6.8" rx="1.1"/>
        <rect x="13.6" y="3.6" width="6.8" height="6.8" rx="1.1"/>
        <rect x="3.6" y="13.6" width="6.8" height="6.8" rx="1.1"/>
        <rect x="13.6" y="13.6" width="6.8" height="6.8" rx="1.1"/>
    </svg>''',
    "simulatore": f'''<svg viewBox="0 0 24 24" width="21" height="21" {_STROKE}>
        <path d="M4.2 16a7.8 7.8 0 1 1 15.6 0"/>
        <path d="M12 16 15.8 9.8"/>
        <circle cx="12" cy="16" r="1" fill="currentColor" stroke="none"/>
    </svg>''',
}
