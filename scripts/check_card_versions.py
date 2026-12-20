#!/usr/bin/env python3
"""Controllo versioni card/pannello (CI, solo stdlib).

Regola (incidente cache card 15/12/2026): manifest.json, la costante
VERSION/CARD_VERSION/FRONTEND_VERSION del backend (usata per registrare
la risorsa Lovelace/pannello con ``?v=``) e ogni versione scritta nei JS
frontend devono coincidere, altrimenti i telefoni servono la card
vecchia dalla cache. Il tag del pannello deve essere versionato
(``nome-panel-0-1-2``) perche' una classe gia' registrata nella sessione
frontend non si puo' sostituire; i tag card restano stabili (sono scritti
nelle dashboard) ma ogni ``customElements.define`` deve essere protetto
da ``customElements.get`` per non bloccare il resto del file se lo script
viene rieseguito nella stessa sessione.

Uso: python3 scripts/check_card_versions.py [radice-repo]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

VERSION_NAMES = ("VERSION", "CARD_VERSION", "FRONTEND_VERSION")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def main() -> int:
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else \
        Path(__file__).resolve().parent.parent
    errors: list[str] = []

    manifests = sorted(root.glob("custom_components/*/manifest.json"))
    if len(manifests) != 1:
        print(f"ERRORE: atteso 1 manifest, trovati {len(manifests)}")
        return 1
    comp = manifests[0].parent
    version = json.loads(manifests[0].read_text(encoding="utf-8"))["version"]
    if not SEMVER.match(version):
        errors.append(f"manifest: versione non semver: {version!r}")
    dashed = version.replace(".", "-")
    if not (root / f"RELEASE-{version}.md").is_file():
        errors.append(f"manca RELEASE-{version}.md")

    # --- Backend: costanti versione in const.py / __init__.py ---
    backend = ""
    for name in ("const.py", "__init__.py"):
        path = comp / name
        if path.is_file():
            backend += path.read_text(encoding="utf-8") + "\n"
    found_const = False
    for name in VERSION_NAMES:
        for m in re.finditer(
                rf'^{name}\s*=\s*(?:["\']([^"\']+)["\']|'
                rf'({"|".join(VERSION_NAMES)})\b)', backend, re.M):
            found_const = True
            if m.group(1) is not None and m.group(1) != version:
                errors.append(
                    f"backend {name}={m.group(1)} != manifest {version}")
    if not found_const:
        errors.append("backend: nessuna costante VERSION/CARD_VERSION/"
                      "FRONTEND_VERSION in const.py/__init__.py")
    for py in comp.glob("*.py"):
        text = py.read_text(encoding="utf-8")
        for m in re.finditer(r"\?v=(\d[\w.]*)", text):
            errors.append(f"{py.name}: ?v={m.group(1)} scritto a mano, "
                          "usare la costante versione")

    # --- Registrazione risorsa Lovelace / pannello con ?v=<costante> ---
    frontend_dir = comp / "frontend"
    js_files = sorted(frontend_dir.glob("*.js")) if frontend_dir.is_dir() \
        else []
    init_text = (comp / "__init__.py").read_text(encoding="utf-8") \
        if (comp / "__init__.py").is_file() else ""
    versioned = r"\?v=\{(?:" + "|".join(VERSION_NAMES) + r")\}"
    if re.search(r"^CARD_URLS?\s*=", backend, re.M):
        if not re.search(r"add_extra_js_url\([^)]*" + versioned, init_text):
            errors.append("__init__.py: card non registrata con "
                          "add_extra_js_url(...?v={VERSION})")
    if re.search(r"^PANEL_URL\s*=", backend, re.M):
        if not re.search(r'"module_url":\s*f"[^"]*' + versioned, init_text):
            errors.append("__init__.py: pannello senza "
                          "module_url ?v={VERSION}")

    # --- Ogni JS frontend e' registrato, ogni URL registrato esiste ---
    for js in js_files:
        if js.name not in backend:
            errors.append(f"frontend/{js.name}: non referenziato in "
                          "const.py/__init__.py (CARD_URL/PANEL_URL)")
    for url in re.findall(r'["\'](/[\w.-]+/([\w.-]+\.js))["\']', backend):
        if not (frontend_dir / url[1]).is_file():
            errors.append(f"backend: {url[0]} non esiste in frontend/")

    # --- Tag pannello versionato, backend e JS allineati ---
    panel_base = None
    m = re.search(r'^PANEL_ELEMENT\s*=\s*(.+)$', backend, re.M)
    if m:
        expr = m.group(1).strip()
        fstr = re.match(
            r'f["\']([\w-]+)-\{(' + "|".join(VERSION_NAMES) +
            r")\.replace\(['\"]\.['\"],\s*['\"]-['\"]\)\}[\"']", expr)
        if fstr:
            panel_base = fstr.group(1)
        else:
            errors.append(f"PANEL_ELEMENT non versionato: {expr} "
                          "(usare f\"nome-panel-{VERSION.replace('.', '-')}\")")

    # --- JS: versioni scritte, banner, tag pannello, define protetti ---
    for js in js_files:
        text = js.read_text(encoding="utf-8")
        for m in re.finditer(
                r'(?:const|let|var)\s+(?:' + "|".join(VERSION_NAMES) +
                r')\s*=\s*["\']([^"\']+)["\']', text):
            if m.group(1) != version:
                errors.append(f"{js.name}: VERSION JS {m.group(1)} "
                              f"!= manifest {version}")
        first = text.splitlines()[0] if text.splitlines() else ""
        m = re.search(r"\bv(\d+\.\d+\.\d+)\b", first)
        if m and m.group(1) != version:
            errors.append(f"{js.name}: banner v{m.group(1)} "
                          f"!= manifest {version}")
        for m in re.finditer(r'PANEL_TAG\s*=\s*["\']([^"\']+)["\']', text):
            if not m.group(1).endswith("-" + dashed):
                errors.append(f"{js.name}: PANEL_TAG {m.group(1)} "
                              f"non finisce con -{dashed}")
            if panel_base and m.group(1) != f"{panel_base}-{dashed}":
                errors.append(f"{js.name}: PANEL_TAG {m.group(1)} != "
                              f"{panel_base}-{dashed} (backend)")
        if "panel" in js.name and panel_base:
            expected = f"{panel_base}-{dashed}"
            if expected not in text:
                errors.append(f"{js.name}: tag pannello {expected} "
                              "non presente nel JS")
        for m in re.finditer(
                r'customElements\.define\(\s*("[^"]+"|\'[^\']+\'|'
                r'[A-Za-z_$][\w$]*)', text):
            arg = m.group(1)
            window = text[max(0, m.start() - 300):m.start()]
            if f"customElements.get({arg})" not in window:
                errors.append(f"{js.name}: define({arg}) senza guardia "
                              "customElements.get")

    if errors:
        print(f"Versioni card/pannello NON allineate (manifest {version}):")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(f"OK: versioni card/pannello allineate a {version} "
          f"({len(js_files)} JS frontend)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
