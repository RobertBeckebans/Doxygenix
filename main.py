#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
doxy_xml_inserter.py — fügt Doxygen-Kommentar-Stubs anhand von Doxygen-XML ins C++-Repo ein.

Voraussetzungen
- Doxygen wurde mit GENERATE_XML=YES ausgeführt (XML liegt im Ordner, z. B. build/xml).
- Die in <location ... file="..." line="..."> referenzierten Pfade zeigen auf beschreibbare Dateien im Repo.

Hauptfeatures
- Nutzt <memberdef kind="function">, inkl. <location file/line> (Deklaration) und bodyfile/bodystart/bodyend (Definition).
- Fügt Kommentare in Header (*.h, *.hpp, ...) und/oder Quellen (*.cpp, *.cc, *.cxx) ein (steuerbar mit --where).
- Idempotent: erkennt vorhandene Doxygen-Blöcke (/** ... */ oder ///) oberhalb der Zielzeile und überspringt diese.
- Nur-undokumentierte: standardmäßig werden nur Funktionen ohne briefdescription bearbeitet (abschaltbar).
- Batch-Einfügen pro Datei von unten nach oben (verhindert Verschiebungsfehler).
"""

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HEADER_EXTS = {'.h', '.hpp', '.hh', '.hxx'}
SOURCE_EXTS = {'.c', '.cc', '.cpp', '.cxx'}

# ----------------------------- Utilities -----------------------------

def is_header(path: Path) -> bool:
    return path.suffix.lower() in HEADER_EXTS

def is_source(path: Path) -> bool:
    return path.suffix.lower() in SOURCE_EXTS

def normpath(p: str) -> str:
    # Doxygen gibt oft absolute Pfade aus; normalize + resolve Links/.. ohne zu verlangen, dass sie existieren
    return os.path.normpath(p)

def read_file(path: Path) -> List[str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    return text.splitlines()

def write_file(path: Path, lines: List[str]) -> None:
    # Bewahre finalen Zeilenumbruch
    text = "\n".join(lines)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8")

def has_existing_doxygen(lines: List[str], decl_idx0: int) -> bool:
    """
    Prüft, ob direkt oberhalb der Deklarations-/Definitionszeile bereits ein Doxygen-Kommentar existiert.
    Akzeptiert ///-Kette oder /** ... */-Block.
    """
    i = decl_idx0 - 1
    # Skip blank lines
    while i >= 0 and lines[i].strip() == "":
        i -= 1
    if i < 0:
        return False

    # ///-Kette?
    j = i
    saw_triple = False
    while j >= 0 and lines[j].lstrip().startswith("///"):
        saw_triple = True
        j -= 1
    if saw_triple:
        return True

    # /** ... */-Block?
    j = i
    while j >= 0 and "/*" not in lines[j]:
        # wir scannen nur bis zum nächsten Blockstart; simple Heuristik reicht hier
        j -= 1
    if j >= 0 and lines[j].lstrip().startswith("/**"):
        return True

    return False

@dataclass
class FuncInfo:
    file: Path            # Ziel-Datei für Insert (Deklaration oder Definition)
    line: int             # 1-basiert
    name: str
    definition: str       # z. B. "ReturnType ns::Cls::foo"
    argsstring: str       # z. B. "(int x, std::string y) const"
    brief: str            # evtl. leer
    returns: Optional[str]
    params: List[Tuple[str, Optional[str]]]  # (name, type_spelling) falls verfügbar

def extract_text(node: ET.Element) -> str:
    """Extrahiert den reinen, whitespace-bereinigten Textinhalt (auch bei Nested-Tags)."""
    return "".join(node.itertext()).strip()

# ----------------------------- XML Parse -----------------------------

def parse_doxygen_xml(xml_dir: Path, prefer_decl: bool = True) -> List[FuncInfo]:
    """
    Lädt alle *.xml-Dateien und sammelt Function-Metadaten.
    prefer_decl=True: nutze <location file/line> (Deklaration), sonst bodyfile/bodystart.
    """
    out: List[FuncInfo] = []
    for xf in xml_dir.glob("*.xml"):
        try:
            tree = ET.parse(xf)
        except ET.ParseError:
            continue
        root = tree.getroot()

        for md in root.findall(".//memberdef[@kind='function']"):
            name = md.findtext("name") or ""
            definition = md.findtext("definition") or ""
            argsstring = md.findtext("argsstring") or ""
            brief_node = md.find("briefdescription")
            brief = extract_text(brief_node) if brief_node is not None else ""

            # returns (optional)
            rettype_node = md.find("type")
            returns = extract_text(rettype_node) if rettype_node is not None else None
            if returns and returns.lower() in ("void", "void *"):
                returns = None

            # params (names + types)
            params: List[Tuple[str, Optional[str]]] = []
            for p in md.findall("param"):
                pname = p.findtext("declname") or p.findtext("defname") or ""
                ptype_node = p.find("type")
                ptype = extract_text(ptype_node) if ptype_node is not None else None
                params.append((pname, ptype))

            loc = md.find("location")
            if loc is None:
                continue

            # Deklaration
            file_decl = loc.get("file")
            line_decl = loc.get("line")
            # Definition
            body_file = loc.get("bodyfile")
            body_start = loc.get("bodystart")
            body_end = loc.get("bodyend")

            target_file = None
            target_line = None

            if prefer_decl and file_decl and line_decl:
                target_file = normpath(file_decl)
                target_line = int(line_decl)
            elif body_file and body_start:
                target_file = normpath(body_file)
                target_line = int(body_start)
            elif file_decl and line_decl:
                # fallback: wenigstens die Deklaration
                target_file = normpath(file_decl)
                target_line = int(line_decl)
            else:
                continue

            out.append(FuncInfo(
                file=Path(target_file),
                line=target_line,
                name=name,
                definition=definition,
                argsstring=argsstring,
                brief=brief,
                returns=returns,
                params=params
            ))
    return out

# ----------------------------- Stub-Erzeugung -----------------------------

def make_doxygen_block(fn: FuncInfo) -> str:
    """
    Erzeugt einen kompakten Kommentarblock aus Signaturinfos.
    """
    signature = (fn.definition + (fn.argsstring or "")).strip()
    lines = ["/**"]
    # \brief
    if fn.brief:
        lines.append(f" * \\brief {fn.brief}")
    else:
        lines.append(f" * \\brief {signature}")
    # \param
    for pname, ptype in fn.params:
        pname = pname or "param"
        hint = f"[{ptype}]" if ptype else ""
        lines.append(f" * \\param {pname} {hint} Beschreibung noch ausfüllen.")
    # \return
    if fn.returns:
        lines.append(f" * \\return [{fn.returns}] Beschreibung noch ausfüllen.")
    lines.append(" */")
    return "\n".join(lines) + "\n"

# ----------------------------- Insertion Engine -----------------------------

def plan_insertions(funcs: List[FuncInfo],
                    repo_root: Path,
                    where: str,
                    only_undocumented: bool,
                    headers_include: str,
                    headers_exclude: str,
                    sources_include: str,
                    sources_exclude: str) -> Dict[Path, List[Tuple[int, str]]]:
    """
    Liefert pro Datei eine Liste von (insert_line_1basiert, block).
    """
    inc_hdr = re.compile(headers_include)
    exc_hdr = re.compile(headers_exclude)
    inc_src = re.compile(sources_include)
    exc_src = re.compile(sources_exclude)

    inserts: Dict[Path, List[Tuple[int, str]]] = {}
    for fn in funcs:
        # Only-undocumented?
        if only_undocumented and fn.brief:
            continue

        # Zielpfad relativ zum Repo, falls nötig
        fpath = Path(fn.file)
        if not fpath.is_absolute():
            fpath = (repo_root / fpath).resolve()

        # Filter: headers/sources/both
        if where == "headers" and not is_header(fpath):
            continue
        if where == "sources" and not is_source(fpath):
            continue
        if is_header(fpath):
            s = str(fpath)
            if not inc_hdr.search(s) or exc_hdr.search(s):
                continue
        elif is_source(fpath):
            s = str(fpath)
            if not inc_src.search(s) or exc_src.search(s):
                continue
        else:
            # unbekannte Endung
            continue

        # Existiert die Datei im Repo?
        if not fpath.exists():
            continue

        # Wir prüfen hier noch NICHT auf vorhandene Kommentare (machen wir file-weise).
        block = make_doxygen_block(fn)
        inserts.setdefault(fpath, []).append((fn.line, block))

    # sortiere jede Dateiliste absteigend nach Zeile (unten -> oben)
    for f, lst in inserts.items():
        lst.sort(key=lambda x: x[0], reverse=True)
    return inserts

def apply_insertions(inserts: Dict[Path, List[Tuple[int, str]]],
                     dry_run: bool,
                     backup: bool) -> int:
    """
    Wendet die geplanten Einfügungen je Datei an; prüft idempotent gegen vorhandene Kommentare.
    """
    total = 0
    for fpath, items in inserts.items():
        lines = read_file(fpath)
        orig_lines = list(lines)
        changed = False

        for (line_1b, block) in items:
            idx0 = line_1b - 1
            if idx0 < 0 or idx0 > len(lines):
                continue
            if has_existing_doxygen(lines, idx0):
                continue

            # Einfügeposition: direkt oberhalb, ggf. leere Zeilen überspringen
            insert_at = idx0
            while insert_at > 0 and lines[insert_at - 1].strip() == "":
                insert_at -= 1
            new_segment = block.rstrip("\n").splitlines()
            lines[insert_at:insert_at] = new_segment + [""]  # leere Zeile nach dem Block
            changed = True
            total += 1

        if changed:
            if backup and not dry_run:
                bak = fpath.with_suffix(fpath.suffix + ".bak")
                write_file(bak, orig_lines)
            if not dry_run:
                write_file(fpath, lines)
    return total

# ----------------------------- CLI -----------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Fügt Doxygen-Stubs anhand von Doxygen-XML in C++-Dateien ein.")
    #ap.add_argument("--xml-dir", required=True, help="Pfad zum Doxygen-XML-Ordner (z. B. build/xml).")
    ap.add_argument("--xml-dir", default="docs-undocumented/xml/", help="Pfad zum Doxygen-XML-Ordner (z. B. build/xml).")    
    ap.add_argument("--repo-root", default=".", help="Repository-Wurzel; wird für relative Pfade genutzt.")
    ap.add_argument("--where", choices=["headers","sources","both"], default="headers",
                    help="Ziel: nur Header, nur Quellen, oder beides (Standard: headers).")
    ap.add_argument("--only-undocumented", action="store_true", default=True,
                    help="Nur Funktionen ohne briefdescription (Standard: an).")
    ap.add_argument("--all", dest="only_undocumented", action="store_false",
                    help="Auch bereits dokumentierte Funktionen behandeln (nicht empfohlen).")
    ap.add_argument("--headers-include", default=r".*\.(h|hpp|hh|hxx)$",
                    help="Regex-Filter: Header einbeziehen.")
    ap.add_argument("--headers-exclude", default=r"$a",
                    help="Regex-Filter: Header ausschließen.")
    ap.add_argument("--sources-include", default=r".*\.(c|cc|cpp|cxx)$",
                    help="Regex-Filter: Quellen einbeziehen.")
    ap.add_argument("--sources-exclude", default=r"$a",
                    help="Regex-Filter: Quellen ausschließen.")
    ap.add_argument("--prefer-declaration", action="store_true", default=True,
                    help="Kommentar oberhalb der Deklaration einfügen (falls vorhanden).")
    ap.add_argument("--prefer-definition", dest="prefer_declaration", action="store_false",
                    help="Stattdessen oberhalb der Definition einfügen.")
    ap.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts schreiben.")
    ap.add_argument("--apply", action="store_true", help="Dateien tatsächlich überschreiben.")
    ap.add_argument("--backup", action="store_true", help="Vor dem Schreiben .bak-Datei anlegen.")
    args = ap.parse_args()

    # if not args.dry_run and not args.apply:
    #     print("Hinweis: Weder --dry-run noch --apply gesetzt. Starte im Dry-Run.")
    #     args.dry_run = True

    xml_dir = Path(args.xml_dir).resolve()
    repo_root = Path(args.repo_root).resolve()

    if not xml_dir.exists():
        print(f"[ERR] XML-Ordner nicht gefunden: {xml_dir}", file=sys.stderr)
        return 2

    funcs = parse_doxygen_xml(xml_dir, prefer_decl=args.prefer_declaration)
    if not funcs:
        print("[WARN] Keine Funktionen in XML gefunden.")
        return 0

    inserts = plan_insertions(
        funcs=funcs,
        repo_root=repo_root,
        where=args.where,
        only_undocumented=args.only_undocumented,
        headers_include=args.headers_include,
        headers_exclude=args.headers_exclude,
        sources_include=args.sources_include,
        sources_exclude=args.sources_exclude,
    )

    planned = sum(len(v) for v in inserts.values())
    print(f"Geplante Zieleinfügungen (vor Idempotenz-Check): {planned} in {len(inserts)} Dateien.")

    total = apply_insertions(inserts, dry_run=args.dry_run, backup=args.backup)

    print(f"Eingefügte Kommentarblöcke: {total} (idempotent).")
    if args.dry_run:
        print("Dry-Run abgeschlossen. Mit --apply anwenden.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
