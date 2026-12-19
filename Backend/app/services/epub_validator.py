"""EPUB 3 structural, chapter completeness, metadata, image, and Kindle asset validator."""

from __future__ import annotations

import logging
import os
import posixpath
import shutil
import subprocess
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

from lxml import etree
from PIL import Image

logger = logging.getLogger(__name__)

XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, recover=False)
NS = {
    "ocf": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
    "xhtml": "http://www.w3.org/1999/xhtml",
}


class EpubValidator:
    """Validates EPUB 3 packaging, OPF/nav/spine, chapter completeness, images, and cover assets."""

    def validate(
        self,
        *,
        epub_path: str | Path,
        cover_path: str | Path | None = None,
        expected_chapters: int | None = None,
    ) -> dict[str, Any]:
        errors: list[str] = []
        warnings: list[str] = []
        checks: dict[str, Any] = {
            "zip_integrity": False,
            "mimetype_valid": False,
            "container_xml_valid": False,
            "opf_valid": False,
            "epub_version": None,
            "metadata_complete": False,
            "nav_present": False,
            "spine_count": 0,
            "chapter_files_found": 0,
            "expected_chapters": expected_chapters,
            "missing_manifest_files": [],
            "xhtml_parse_errors": [],
            "broken_image_refs": [],
            "corrupt_images": [],
            "cover_check": {"present": False, "valid": False},
        }

        epub_file = Path(epub_path)
        if not epub_file.exists():
            errors.append(f"EPUB file does not exist: {epub_file}")
            return {
                "passed": False,
                "epub_valid": False,
                "cover_valid": False,
                "errors": errors,
                "warnings": warnings,
                "checks": checks,
                "external_validator": self._run_external_validator(epub_file, run=False),
            }

        try:
            with zipfile.ZipFile(epub_file, "r") as zf:
                bad_member = zf.testzip()
                if bad_member is not None:
                    errors.append(f"Corrupt ZIP entry inside EPUB: {bad_member}")
                else:
                    checks["zip_integrity"] = True

                names = set(zf.namelist())
                namelist = zf.namelist()

                # 1. mimetype check
                if "mimetype" not in names:
                    errors.append("Missing required 'mimetype' entry in EPUB archive.")
                else:
                    mime_info = zf.getinfo("mimetype")
                    mime_bytes = zf.read("mimetype")
                    if namelist[0] != "mimetype":
                        warnings.append("'mimetype' should be the first entry in the EPUB ZIP archive.")
                    if mime_info.compress_type != zipfile.ZIP_STORED:
                        errors.append("'mimetype' entry must be stored uncompressed (ZIP_STORED).")
                    if mime_bytes != b"application/epub+zip":
                        errors.append(f"Invalid mimetype content: {mime_bytes!r}")
                    else:
                        checks["mimetype_valid"] = True

                # 2. META-INF/container.xml
                opf_rel_path: str | None = None
                if "META-INF/container.xml" not in names:
                    errors.append("Missing 'META-INF/container.xml'.")
                else:
                    try:
                        container_root = etree.fromstring(zf.read("META-INF/container.xml"), parser=XML_PARSER)
                        rootfiles = container_root.xpath("//ocf:rootfile/@full-path", namespaces=NS)
                        if not rootfiles:
                            rootfiles = container_root.xpath("//*[local-name()='rootfile']/@full-path")
                        if not rootfiles:
                            errors.append("No <rootfile full-path=...> declared in container.xml.")
                        else:
                            opf_rel_path = str(rootfiles[0])
                            if opf_rel_path not in names:
                                errors.append(f"Declared OPF file missing from archive: {opf_rel_path}")
                            else:
                                checks["container_xml_valid"] = True
                    except etree.XMLSyntaxError as exc:
                        errors.append(f"Invalid XML in META-INF/container.xml: {exc}")

                # 3. OPF Manifest, Metadata, Spine, and Nav
                if opf_rel_path and opf_rel_path in names:
                    opf_dir = posixpath.dirname(opf_rel_path)
                    try:
                        opf_root = etree.fromstring(zf.read(opf_rel_path), parser=XML_PARSER)
                        checks["opf_valid"] = True
                    except etree.XMLSyntaxError as exc:
                        opf_root = None
                        errors.append(f"Invalid OPF XML ({opf_rel_path}): {exc}")

                    if opf_root is not None:
                        version = opf_root.get("version")
                        checks["epub_version"] = version
                        if not version or not version.startswith("3"):
                            warnings.append(f"EPUB package version is '{version}'; expected EPUB 3.0+.")

                        titles = [t.text.strip() for t in opf_root.xpath(".//dc:title", namespaces=NS) if t.text and t.text.strip()]
                        langs = [l.text.strip() for l in opf_root.xpath(".//dc:language", namespaces=NS) if l.text and l.text.strip()]
                        ids = [i.text.strip() for i in opf_root.xpath(".//dc:identifier", namespaces=NS) if i.text and i.text.strip()]
                        if not titles:
                            errors.append("Missing required <dc:title> in OPF metadata.")
                        if not langs:
                            errors.append("Missing required <dc:language> in OPF metadata.")
                        if not ids:
                            errors.append("Missing required <dc:identifier> in OPF metadata.")
                        checks["metadata_complete"] = bool(titles and langs and ids)

                        manifest_by_id: dict[str, dict[str, str]] = {}
                        for item in opf_root.xpath(".//*[local-name()='manifest']/*[local-name()='item']"):
                            item_id = item.get("id") or ""
                            href = item.get("href") or ""
                            media_type = item.get("media-type") or ""
                            props = item.get("properties") or ""
                            full_href = posixpath.normpath(posixpath.join(opf_dir, href)) if opf_dir else posixpath.normpath(href)
                            manifest_by_id[item_id] = {
                                "href": full_href,
                                "media_type": media_type,
                                "properties": props,
                            }
                            if full_href not in names:
                                checks["missing_manifest_files"].append(full_href)
                                errors.append(f"Manifest item missing from EPUB archive: {full_href}")
                            if "nav" in props.split():
                                checks["nav_present"] = True

                        if not checks["nav_present"]:
                            errors.append("Missing EPUB 3 navigation document (properties='nav') in OPF manifest.")

                        spine_refs = opf_root.xpath(".//*[local-name()='spine']/*[local-name()='itemref']/@idref")
                        checks["spine_count"] = len(spine_refs)
                        if not spine_refs:
                            errors.append("EPUB spine is empty; no readable content items.")

                        chapter_files = [
                            info["href"]
                            for item_id, info in manifest_by_id.items()
                            if "chapter_" in info["href"] and info["href"] in names
                        ]
                        checks["chapter_files_found"] = len(chapter_files)
                        if expected_chapters is not None and len(chapter_files) < expected_chapters:
                            errors.append(
                                f"Missing chapters: expected {expected_chapters} chapters, found {len(chapter_files)} in EPUB."
                            )

                        # Validate XHTML parsing & internal image references for every spine/XHTML item
                        for item_id, info in manifest_by_id.items():
                            href = info["href"]
                            if info["media_type"] == "application/xhtml+xml" and href in names:
                                try:
                                    xhtml_doc = etree.fromstring(zf.read(href), parser=XML_PARSER)
                                    item_dir = posixpath.dirname(href)
                                    for img_src in xhtml_doc.xpath(".//*[local-name()='img']/@src"):
                                        resolved = posixpath.normpath(
                                            posixpath.join(item_dir, str(img_src))
                                        ) if item_dir else posixpath.normpath(str(img_src))
                                        if resolved not in names:
                                            checks["broken_image_refs"].append({"file": href, "src": str(img_src)})
                                            errors.append(f"Broken image reference '{img_src}' in {href}.")
                                except etree.XMLSyntaxError as exc:
                                    checks["xhtml_parse_errors"].append({"file": href, "error": str(exc)})
                                    errors.append(f"XHTML syntax error in {href}: {exc}")

                            # Verify image bytes are decodable
                            if info["media_type"].startswith("image/") and href in names:
                                try:
                                    with Image.open(BytesIO(zf.read(href))) as im:
                                        im.verify()
                                except Exception as exc:
                                    checks["corrupt_images"].append({"file": href, "error": str(exc)})
                                    errors.append(f"Corrupt embedded image {href}: {exc}")

        except zipfile.BadZipFile:
            errors.append("Generated EPUB is not a valid ZIP archive.")

        # 4. External Cover Asset Check
        cover_valid = True
        if cover_path:
            cpath = Path(cover_path)
            if not cpath.exists():
                cover_valid = False
                errors.append(f"Cover file path does not exist: {cpath}")
            else:
                try:
                    with Image.open(cpath) as cim:
                        cim.load()
                        w, h = cim.size
                        mode = cim.mode
                    size_bytes = cpath.stat().st_size
                    cover_valid = w >= 400 and h >= 600 and size_bytes <= 50 * 1024 * 1024
                    checks["cover_check"] = {
                        "present": True,
                        "valid": cover_valid,
                        "width": w,
                        "height": h,
                        "mode": mode,
                        "file_size_bytes": size_bytes,
                    }
                    if not cover_valid:
                        errors.append(f"Cover image fails KDP requirements (size={w}x{h}, bytes={size_bytes}).")
                    elif w < 1000 or h < 1600:
                        warnings.append(
                            f"Cover resolution {w}x{h} is below KDP recommended 1600x2560 (minimum 1000x1600)."
                        )
                    if mode not in {"RGB", "L"}:
                        warnings.append(f"Cover color mode is '{mode}'; KDP prefers RGB.")
                except Exception as exc:
                    cover_valid = False
                    errors.append(f"Invalid cover image file: {exc}")
        else:
            cover_valid = False
            warnings.append("No standalone cover image generated or attached yet.")

        epub_valid = len(errors) == 0
        external_result = self._run_external_validator(epub_file, run=epub_valid)
        if external_result.get("available") and not external_result.get("passed", True):
            errors.append(f"External validator ({external_result.get('tool')}) reported errors.")
            epub_valid = False

        passed = epub_valid and cover_valid
        return {
            "passed": passed,
            "epub_valid": epub_valid,
            "cover_valid": cover_valid,
            "errors": errors,
            "warnings": warnings,
            "checks": checks,
            "external_validator": external_result,
        }

    @staticmethod
    def _find_external_validator() -> tuple[str | None, list[str] | None]:
        kp_candidates = [
            shutil.which("KindlePreviewer"),
            shutil.which("kindlegen"),
            os.path.expandvars(r"%LOCALAPPDATA%\Amazon\Kindle Previewer 3\lib\fc\bin\kindlegen.exe"),
        ]
        for cand in kp_candidates:
            if cand and Path(cand).exists():
                return "kindlegen", [cand]

        epubcheck = shutil.which("epubcheck")
        if epubcheck:
            return "epubcheck", [epubcheck]

        return None, None

    def _run_external_validator(self, epub_file: Path, *, run: bool) -> dict[str, Any]:
        tool, cmd = self._find_external_validator()
        if not tool or not cmd:
            return {
                "available": False,
                "tool": None,
                "passed": None,
                "note": (
                    "Kindle Previewer / EPUBCheck CLI not found on host; "
                    "comprehensive internal OCF/OPF/XHTML/spine/asset validation executed."
                ),
            }
        if not run:
            return {
                "available": True,
                "tool": tool,
                "passed": False,
                "note": "Skipped external validator because internal EPUB validation failed.",
            }
        try:
            proc = subprocess.run(
                [*cmd, str(epub_file)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            # kindlegen returns 0 (ok), 1 (warnings), 2 (errors); epubcheck returns 0 on pass
            passed = proc.returncode == 0 or (tool == "kindlegen" and proc.returncode == 1)
            return {
                "available": True,
                "tool": tool,
                "returncode": proc.returncode,
                "passed": passed,
                "output_excerpt": (proc.stdout + "\n" + proc.stderr).strip()[:2000],
            }
        except Exception as exc:
            logger.warning("External validator %s execution error: %s", tool, exc)
            return {
                "available": True,
                "tool": tool,
                "passed": None,
                "error": str(exc),
            }
